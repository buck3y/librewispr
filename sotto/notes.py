"""Long recordings: hours of talking, transcribed and saved piece by piece as it goes.

Each finished stretch of audio is written to disk before it is transcribed and removed afterwards, so
neither a crash nor an unreachable server loses anything. Leftovers are transcribed at the next start.
"""
from __future__ import annotations

import queue
import shutil
import threading
import time
import wave
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from . import audio, sounds, text
from .client import Client, ServerError
from .config import DATA_DIR, Config
from .store import Store, clock
from .system import StayAwake

RETRY_S = 20


class Take:
    """One run of audio being cut into pieces: a live recording, or a file."""

    def __init__(self, note: int):
        self.note, self.n, self.bytes = note, 0, 0
        self.recorder: audio.Recorder | None = None


class Notes(QObject):
    changed = Signal()       # started, stopped, paused, clock
    dataChanged = Signal()   # a recording or its text changed
    failed = Signal(str)
    bandsChanged = Signal()
    finished = Signal(int, str)  # a live recording is fully transcribed: its id and length
    _level = Signal(list)
    _part = Signal(int, int, float, str, str, str)
    _micError = Signal(str)
    _fileEnd = Signal(object)

    def __init__(self, config: Config, store: Store, client: Client, folder: Path | None = None):
        super().__init__()
        self.config, self.store, self.client = config, store, client
        self.folder = folder or DATA_DIR / "recordings"
        self.current = 0
        self._recorder: audio.Recorder | None = None
        self._awake: StayAwake | None = None
        self._take: Take | None = None
        self._files: list[Take] = []
        self._paused = False
        self._waiting = 0   # pieces recorded but not transcribed yet
        self._trouble = ""  # why transcription is held up
        self._personal = store.personal()
        self._jobs: queue.Queue = queue.Queue()
        self._closing = threading.Event()
        self._count = threading.Lock()
        self._tick = QTimer(self, interval=1000)
        self._tick.timeout.connect(self._second)
        self._part.connect(self._save)
        self._micError.connect(self._mic_failed)
        self._fileEnd.connect(self._file_done)
        self._level.connect(self._set_bands)
        self._bands = [0.0] * audio.BANDS
        self._ending = 0  # a recording that has stopped but still has pieces to transcribe
        threading.Thread(target=self._work, name="sotto-notes", daemon=True).start()
        self._recover()

    bands = Property(list, lambda s: s._bands, notify=bandsChanged)
    active = Property(bool, lambda s: s._recorder is not None, notify=changed)
    paused = Property(bool, lambda s: s._paused, notify=changed)
    elapsed = Property(str, lambda s: clock(s._recorder.seconds if s._recorder else 0), notify=changed)
    currentId = Property(int, lambda s: s.current, notify=changed)
    waiting = Property(int, lambda s: s._waiting, notify=changed)
    trouble = Property(str, lambda s: s._trouble, notify=changed)

    def _set_bands(self, bands: list) -> None:
        self._bands = bands
        self.bandsChanged.emit()

    @Slot()
    def toggle(self) -> None:
        self.stop() if self._recorder else self.start()

    @Slot()
    def start(self) -> None:
        if self._recorder:
            return
        try:
            source = audio.open_source(self.config["mic"], self.config["mic_command"])
            if self.config["computer_sound"] and audio.can_hear_computer():
                source = audio.WithComputerSound(source)
        except (OSError, RuntimeError):
            self.failed.emit("Can't open the microphone")
            return
        self.current = self.store.new_note()
        self._take = take = Take(self.current)
        self._paused = False
        self._personal = self.store.personal()
        self._recorder = audio.Recorder(source, lambda pcm: self._segment(take, pcm), self._level.emit, self._micError.emit, lambda: self._paused)
        self._recorder.start()
        self._awake = StayAwake()
        self._tick.start()
        if self.config["sounds"]:
            sounds.play("start")
        self.changed.emit()
        self.dataChanged.emit()

    @Slot(str, result=int)
    def importFile(self, path: str) -> int:
        """Turn an audio or video file into a recording. Returns its id, or 0."""
        try:
            source = audio.FileSource(path)
        except RuntimeError as e:
            self.failed.emit(str(e))
            return 0
        take = Take(self.store.new_note())
        self.store.set_note(take.note, title=Path(path).stem[:80])
        self._personal = self.store.personal()
        take.recorder = audio.Recorder(source, lambda pcm: self._segment(take, pcm), lambda _: None, lambda _: self._fileEnd.emit(take))
        self._files.append(take)
        take.recorder.start()
        self.changed.emit()
        self.dataChanged.emit()
        return take.note

    def _file_done(self, take: Take) -> None:
        if take not in self._files:
            return
        self._files.remove(take)
        tail = take.recorder.stop()
        if len(tail) > audio.RATE // 2:
            self._segment(take, tail)
        self.store.set_note(take.note, seconds=take.recorder.seconds)
        self.changed.emit()
        self.dataChanged.emit()

    @Slot()
    def pause(self) -> None:
        if self._recorder:
            self._paused = not self._paused
            self._set_bands([0.0] * audio.BANDS)
            self.changed.emit()

    @Slot()
    def stop(self) -> None:
        if not self._recorder:
            return
        rec, self._recorder = self._recorder, None
        self._tick.stop()
        tail = rec.stop()
        if len(tail) > audio.RATE // 2:
            self._segment(self._take, tail)
        self._awake.release()
        self.store.set_note(self.current, seconds=rec.seconds)
        self._ending = self.current
        if self.config["sounds"]:
            sounds.play("stop")
        self.changed.emit()
        self.dataChanged.emit()

    def _mic_failed(self, message: str) -> None:
        if self._recorder:
            self.stop()  # keeps what was said so far
            self.failed.emit(f"{message}. The recording so far is saved")

    def _second(self) -> None:
        if self._recorder:
            if int(self._recorder.seconds) % 15 == 0:
                self.store.set_note(self.current, seconds=self._recorder.seconds)
            self.changed.emit()

    # --- pieces of audio ----------------------------------------------------------------------------------
    def _segment(self, take: Take, pcm: bytes) -> None:
        """Called from the recording thread, and once more at the end."""
        note, n, start = take.note, take.n, take.bytes / (audio.RATE * 2)
        take.n += 1
        take.bytes += len(pcm)
        d = self.folder / str(note)
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = d / f"{n:05}-{int(start * 1000)}.wav"
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(audio.wav_bytes(pcm))
        tmp.replace(path)
        self._add(note, n, start, path)

    def _add(self, note: int, n: int, start: float, path: Path) -> None:
        with self._count:
            self._waiting += 1
        self._jobs.put((note, n, start, path))

    def _recover(self) -> None:
        """Transcribe pieces left behind by a crash, or by quitting while the server was away."""
        self._personal = self.store.personal()
        for d in sorted(self.folder.glob("*")) if self.folder.exists() else []:
            if not d.name.isdigit() or not self.store.has_note(int(d.name)):
                continue
            done = {r["n"] for r in self.store._all("SELECT n FROM parts WHERE note=?", int(d.name))}
            end = 0.0
            for f in sorted(d.glob("*.wav")):
                n, _, ms = f.stem.partition("-")
                if not (n.isdigit() and ms.isdigit()):
                    continue
                end = max(end, int(ms) / 1000 + (f.stat().st_size - 44) / (audio.RATE * 2))
                if int(n) not in done:
                    self._add(int(d.name), int(n), int(ms) / 1000, f)
            known = self.store._all("SELECT seconds FROM notes WHERE id=?", int(d.name))[0]["seconds"]
            if end > known:
                self.store.set_note(int(d.name), seconds=end)

    def _work(self) -> None:
        before: dict[int, str] = {}
        while not self._closing.is_set():
            note, n, start, path = self._jobs.get()
            while not self._closing.is_set():
                try:
                    with wave.open(str(path)) as f:
                        pcm = f.readframes(f.getnframes())
                    self.client.check(warm=True)
                    raw = self.client.transcribe(pcm)
                    out = self.client.clean(raw, "other", "formal", self._personal, before.get(note, ""))[0] if raw else ""
                    before[note] = (before.get(note, "") + " " + out)[-400:]
                    self._part.emit(note, n, start, raw, out, str(path))
                    break
                except ServerError as e:
                    self._trouble = str(e)
                    self.changed.emit()
                    self._closing.wait(RETRY_S)  # the audio is safe on disk; keep trying
                except (OSError, EOFError, wave.Error):  # deleted meanwhile, or unreadable
                    self._part.emit(note, n, start, "", "", "")
                    break

    def _save(self, note: int, n: int, start: float, raw: str, out: str, path: str) -> None:
        with self._count:
            self._waiting -= 1
        self._trouble = ""
        if path:
            self.store.add_part(note, n, start, raw, out)
            if out and self.config["learn"]:
                self.store.learn_use(out)
                self._personal = self.store.personal()
            if not self.config["keep_audio"]:
                Path(path).unlink(missing_ok=True)
                try:
                    Path(path).parent.rmdir()  # only succeeds once empty
                except OSError:
                    pass
        self.changed.emit()
        self.dataChanged.emit()
        self._maybe_finished()

    def _maybe_finished(self) -> None:
        if self._ending and not self._waiting and not self._recorder:
            note, self._ending = self._ending, 0
            info = next((n for n in self.store.notes() if n["id"] == note), None)
            if info and info["parts"]:
                self.finished.emit(note, info["length"])

    # --- managing recordings -------------------------------------------------------------------------------
    @Slot(int)
    def delete(self, note: int) -> None:
        if note == self.current and self._recorder:
            self.stop()
        for take in [t for t in self._files if t.note == note]:
            self._files.remove(take)
            take.recorder.stop()
        self.store.delete_note(note)
        self.forget_audio([note])
        self.dataChanged.emit()

    def forget_audio(self, notes: list[int]) -> None:
        for n in notes:
            shutil.rmtree(self.folder / str(int(n)), ignore_errors=True)

    def as_text(self, note: int, markdown: bool = False) -> str:
        info = next((n for n in self.store.notes() if n["id"] == note), None)
        parts = self.store.parts(note)
        if not markdown or not info:
            return text.join(p["text"] for p in parts)
        body = "\n\n".join(f"**{p['at']}** {p['text']}" for p in parts)
        return f"# {info['name']}\n\n{info['when']}, {info['length']}\n\n{body}\n"

    def shutdown(self) -> None:
        self.stop()
        self._closing.set()
