"""Long recordings: hours of talking, transcribed and saved piece by piece as it goes.

Each finished stretch of audio is written to disk before it is transcribed and removed afterwards, so
neither a crash nor an unreachable server loses anything. Leftovers are transcribed at the next start.
"""
from __future__ import annotations

import queue
import re
import shutil
import threading
import time
import wave
from collections import Counter
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from . import audio, sounds, text, writer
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


def stamp(started: float) -> str:
    d = datetime.fromtimestamp(started)
    return f"{d:%B} {d.day}, {d.year}, " + d.strftime("%I:%M %p").lstrip("0")


class Notes(QObject):
    changed = Signal()       # started, stopped, paused, clock
    dataChanged = Signal()   # a recording or its text changed
    failed = Signal(str)
    bandsChanged = Signal()
    finished = Signal(int, str)  # a live recording is fully transcribed: its id and length
    written = Signal(int)        # its notes are ready
    _wrote = Signal(object, str, str, str)  # draft, title, notes, trouble
    _writing_changed = Signal()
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
        self._unfiled: set[int] = set()  # recordings whose file couldn't be written just now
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
        self._left: Counter = Counter()  # pieces still to transcribe, for each recording
        self._ended: dict[int, bool] = {}  # recordings that have stopped but still have pieces to transcribe, and whether they were live
        self._drafts: dict[int, writer.Draft] = {}  # notes being written
        self._asked: dict[int, int] = {}  # how many stretches of each were handed to the writer
        self._pages: queue.Queue = queue.Queue()
        self._wrote.connect(self._set_written)
        self._writing_changed.connect(self.dataChanged)
        threading.Thread(target=self._write_work, name="sotto-writer", daemon=True).start()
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
    def start(self, to: str = "", kind: str = "") -> None:
        """`to` is a Markdown file or a folder to write to while it runs, instead of the one in the settings."""
        if self._recorder:
            return
        try:
            source = audio.open_source(self.config["mic"], self.config["mic_command"])
            if self.config["computer_sound"] and audio.can_hear_computer():
                source = audio.WithComputerSound(source)
        except (OSError, RuntimeError):
            self.failed.emit("Can't open the microphone")
            return
        self.current = self.store.new_note(kind if kind in writer.KINDS else self.config["notes_kind"])
        if to or self.config["notes_folder"]:
            self.save_to(self.current, to or self.config["notes_folder"])
        self._take = take = Take(self.current)
        self._paused = False
        self._personal = self.store.personal()
        self._recorder = audio.Recorder(source, lambda pcm: self._segment(take, pcm), self._level.emit, self._micError.emit, lambda: self._paused)
        self._recorder.start()
        self._awake = StayAwake()
        self._tick.start()
        sounds.play("start", self.config["sound"])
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
        take = Take(self.store.new_note(self.config["notes_kind"]))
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
        self._ended[take.note] = False
        self._maybe_finished(take.note)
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
        self._ended[self.current] = True
        self._maybe_finished(self.current)
        sounds.play("stop", self.config["sound"])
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
            self._left[note] += 1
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
                    self._ended[int(d.name)] = False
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
            self._left[note] -= 1
        self._trouble = ""
        if path:
            self.store.add_part(note, n, start, raw, out)
            self._append(note)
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
        if note in self._ended:
            self._maybe_finished(note)
        elif self.config["notes_write"] and self.client.writer:
            self._feed(note)

    def _maybe_finished(self, note: int) -> None:
        if self._left[note] or note not in self._ended:
            return
        live, info = self._ended.pop(note), next((n for n in self.store.notes() if n["id"] == note), None)
        if info and info["parts"]:
            if live:
                self.finished.emit(note, info["length"])
            if self.config["notes_write"] and self.client.writer:
                self._feed(note, last=True)

    # --- the Markdown file ---------------------------------------------------------------------------------
    def save_to(self, note: int, to: str) -> str:
        """Write a recording to a Markdown file from here on, starting with what there is. Returns the file."""
        info, path = self.store.note(note), Path(to).expanduser()
        if to.endswith(("/", "\\")) or path.is_dir() or not path.suffix:
            d = datetime.fromtimestamp(info["started"])
            name = f"{d:%Y-%m-%d %H.%M} {writer.KINDS[info['kind']][0]}"
            path = next(p for n in range(1, 1000) if not (p := path / (f"{name} {n}.md" if n > 1 else f"{name}.md")).exists())
        self.store.set_note(note, file=str(path.absolute()), filed=-1)
        self._append(note)
        return str(path.absolute())

    def _append(self, note: int) -> None:
        """Add the newest text to the end of its file. What is already in there is never touched: someone may be typing in it."""
        info = self.store.note(note)
        if not info or not info["file"]:
            return
        path = Path(info["file"])
        top = f"# {writer.KINDS[info['kind']][0]}, {stamp(info['started'])}"
        try:
            new = "" if path.exists() and info["filed"] >= 0 else f"{top}\n\n## Transcript\n\n"
            if new:
                info["filed"] = -1  # a new file, or the old one was moved away: write all of it
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists() and (before := path.read_text(encoding="utf-8", errors="replace")):
                    new = "" if top in before.splitlines() else "\n" * (2 - min(2, len(before) - len(before.rstrip("\n")))) + new
            parts = [p for p in self.store.parts(note) if p["n"] > info["filed"]]
            with open(path, "a", encoding="utf-8", newline="\n") as f:
                f.write(new + "".join(f"**{p['at']}** {p['text']}\n\n" for p in parts))
            self.store.set_note(note, filed=parts[-1]["n"] if parts else info["filed"])
        except OSError as e:
            if note not in self._unfiled:  # say it once; the next part tries again with everything that's missing
                self.failed.emit(f"Can't write to {path.name}: {e.strerror}. The recording is safe in Sotto")
            self._unfiled.add(note)
        else:
            self._unfiled.discard(note)

    def _typed(self, info: dict) -> tuple[str, int, int]:
        """What the user typed into the file above the transcript, and where that is: (text, from, to)."""
        body = Path(info["file"]).read_text(encoding="utf-8")
        top = re.search(rf"(?m)^# .*{re.escape(stamp(info['started']))}[ \t]*$", body)
        end = body.find("\n## Transcript", top.end()) if top else -1
        return (body[top.end():end].strip(), top.end(), end) if end >= 0 else ("", len(body), len(body))

    def _own(self, note: int) -> str:
        info = self.store.note(note)
        try:
            typed = self._typed(info)[0] if info and info["file"] else ""
        except (OSError, UnicodeDecodeError):
            return ""
        return typed.replace(f"## Notes\n\n{info['written']}", "").strip() if info["written"] else typed

    def _insert(self, note: int, old: str, new: str) -> None:
        """Put the finished notes above the transcript, in place of an earlier version if that is still as we wrote it."""
        info = self.store.note(note)
        if not info["file"]:
            return
        self._append(note)
        path = Path(info["file"])
        try:
            body, block = path.read_text(encoding="utf-8"), f"## Notes\n\n{new}\n"
            if old and f"## Notes\n\n{old}\n" in body:
                body = body.replace(f"## Notes\n\n{old}\n", block, 1)
            else:
                _, _, at = self._typed(info)
                body = body[:at].rstrip("\n") + f"\n\n{block}" + (body[at:] or "\n")
            tmp = path.with_name(f".{path.name}.sotto")
            tmp.write_text(body, encoding="utf-8", newline="\n")
            shutil.copymode(path, tmp)
            tmp.replace(path)
        except (OSError, UnicodeDecodeError) as e:
            self.failed.emit(f"Couldn't add the notes to {path.name}. They're in Sotto. {getattr(e, 'strerror', '') or ''}".strip())

    # --- writing notes -------------------------------------------------------------------------------------
    canWrite = Property(bool, lambda s: bool(s.client.writer), notify=changed)
    writing = Property(list, lambda s: list(s._asked), notify=_writing_changed)

    @Slot(int)
    def write(self, note: int) -> None:
        """Write the notes of a finished recording, or write them again."""
        if not self.client.writer:
            self.failed.emit("Writing notes needs a larger model. Add one on the Models page")
        elif note not in self._asked and not (self._recorder and note == self.current):
            self._feed(note, last=True)

    def _feed(self, note: int, last: bool = False) -> None:
        """Hand every finished stretch to the writer. With `last`, the rest too."""
        ready = writer.stretches(self.store.parts(note))
        if not last:
            ready = [s for s in ready if writer.full(s)]
        if not last and len(ready) <= self._asked.get(note, 0) or not ready:
            return
        info = self.store.note(note)
        draft = self._drafts.setdefault(note, writer.Draft(note, info["kind"], self.config["notes_style"]))
        self._asked[note] = len(ready)
        self._pages.put((draft, ready, self._own(note), last))
        self._writing_changed.emit()

    def _write_work(self) -> None:
        while not self._closing.is_set():
            draft, ready, own, last = self._pages.get()
            if draft is None:
                return
            try:
                for stretch in ready[draft.done:]:
                    if draft.dropped or self._closing.is_set():
                        break
                    notes, tasks = draft.messages(stretch, own)
                    draft.add(self.client.ask(notes, 2500), self.client.ask(tasks, 600), " ".join(p["text"] for p in stretch))
                else:
                    if last and not draft.dropped:
                        title, body = draft.finish(self.client.ask(draft.top_messages(), 400)) if draft.sections else ("", "")
                        self._wrote.emit(draft, title, body, "" if body else "There was nothing to write notes about")
            except ServerError as e:  # while it's still recording, the next stretch tries again
                if last and not draft.dropped:
                    self._wrote.emit(draft, "", "", str(e))

    def _set_written(self, draft: writer.Draft, title: str, body: str, trouble: str) -> None:
        note = draft.note
        self._drafts.pop(note, None)
        self._asked.pop(note, None)
        info = self.store.note(note)
        if trouble:
            self.failed.emit(f"No notes this time. {trouble}")
        elif info and not draft.dropped:
            self.store.set_note(note, written=body, **({} if info["title"] or not title else {"title": title}))
            self._insert(note, info["written"], body)
            self.written.emit(note)
        self._writing_changed.emit()

    # --- managing recordings -------------------------------------------------------------------------------
    @Slot(int)
    def delete(self, note: int) -> None:
        if note == self.current and self._recorder:
            self.stop()
        for take in [t for t in self._files if t.note == note]:
            self._files.remove(take)
            take.recorder.stop()
        if note in self._drafts:
            self._drafts.pop(note).dropped = True
            self._asked.pop(note, None)
        self._ended.pop(note, None)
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
        if info["written"]:
            body = f"## Notes\n\n{info['written']}\n\n## Transcript\n\n{body}"
        return f"# {info['name']}\n\n{info['when']}, {info['length']}\n\n{body}\n"

    def shutdown(self) -> None:
        self.stop()
        self._closing.set()
        self._pages.put((None, [], "", False))
