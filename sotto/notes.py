"""Long recordings: hours of talking, transcribed and saved piece by piece as it goes.

Each finished stretch of audio is written to disk before it is transcribed and removed afterwards, so
neither a crash nor an unreachable server loses anything. Leftovers are transcribed at the next start.
"""
from __future__ import annotations

import json
import queue
import re
import shutil
import threading
import time
import wave
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import quote as urlquote

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from . import audio, localstt, project, slides, sounds, text, writer
from .client import Client, ServerError
from .config import DATA_DIR, Config
from .inbox import EVERY_S as INBOX_S
from .inbox import Inbox
from .speakers import Voices
from .store import Store, clock, label
from .system import StayAwake

RETRY_S = 20
TURNS = 1000  # a piece can be cut into this many, where one speaker follows another: its number and those after it are kept free


class Take:
    """One run of audio being cut into pieces: a live recording, or a file."""

    def __init__(self, note: int):
        self.note, self.n, self.bytes = note, 0, 0
        self.recorder: audio.Recorder | None = None
        self.target: dict = {}  # the window in front when it started


def _who(path: Path | str) -> str:
    """Whose voice a piece of sound is, if that is known: it's at the end of its name. "call" can be several people."""
    end = re.search(r"-(you|call|s\d+)$", Path(path).stem)
    return end[1] if end else ""


def _clock(path: Path | str) -> int:
    """The time of day a piece began, in ms. 0 for files."""
    return next((int(x) for x in Path(path).stem.split("-")[2:3] if x.isdigit()), 0)


def _line(p: dict) -> str:
    return f"**{p['at']}** {p['said']}"


def stamp(started: float) -> str:
    d = datetime.fromtimestamp(started)
    return f"{d:%B} {d.day}, {d.year}, " + d.strftime("%I:%M %p").lstrip("0")


class Notes(QObject):
    changed = Signal()       # started, stopped, paused, clock
    dataChanged = Signal()   # a recording or its text changed
    failed = Signal(str)
    bandsChanged = Signal()
    stopped = Signal()
    finished = Signal(int, str)  # a live recording is fully transcribed: its id and length ("" if nobody spoke)
    written = Signal(int)        # its notes are ready
    _wrote = Signal(object, str, str, str)  # draft, title, notes, trouble
    _writing_changed = Signal()
    _seen = Signal(int, int, object)  # recording, slide, what is on it (None: nobody could look)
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
        self._mixed: queue.Queue = queue.Queue()  # pieces that may have several speakers in them
        self._voices: dict[int, Voices | None] = {}  # those of each recording; None: too late to tell them apart
        self._closing = threading.Event()
        self._count = threading.Lock()
        self._tick = QTimer(self, interval=1000)
        self._tick.timeout.connect(self._second)
        self._part.connect(self._save)
        self._micError.connect(self._mic_failed)
        self._fileEnd.connect(self._file_done)
        self._level.connect(self._set_bands)
        self._bands = [0.0] * audio.BANDS
        self._said_to: dict[int, dict] = {}  # the window each recording was started in
        self._left: Counter = Counter()  # pieces still to transcribe, for each recording
        self._ended: dict[int, bool] = {}  # recordings that have stopped but still have pieces to transcribe, and whether they were live
        self._drafts: dict[int, writer.Draft] = {}  # notes being written
        self._asked: dict[int, int] = {}  # how many stretches of each were handed to the writer
        self._pages: queue.Queue = queue.Queue()
        self._wrote.connect(self._set_written)
        self._writing_changed.connect(self.dataChanged)
        self.desktop = None          # set by the app: finds windows and takes their picture
        self._window: dict = {}      # the window whose slides are being kept
        self._watcher = slides.Watcher()
        self._slide = 0              # the last slide's number
        self._newest: dict[tuple[int, int], int] = {}  # how often each slide was replaced by a fuller version
        self._filed_slides: dict[int, str] = {}  # the text of those that are
        self._unshown: dict[int, float] = {}  # slides not in the file yet, and since when: more bullets may still be coming
        self._shown: dict[int, dict[int, dict]] = {}  # what was on the screen, for the writer; only its thread uses this
        self._seen.connect(self._set_seen)
        self._look = QTimer(self, interval=int(slides.EVERY_S * 1000))
        self._look.timeout.connect(self._watch)
        self.inbox = Inbox(store)
        self._arrivals = QTimer(self, interval=INBOX_S * 1000)
        self._arrivals.timeout.connect(self._look_in)
        self._arrivals.start()
        threading.Thread(target=self._write_work, name="sotto-writer", daemon=True).start()
        threading.Thread(target=self._work, name="sotto-notes", daemon=True).start()
        threading.Thread(target=self._tell_work, name="sotto-speakers", daemon=True).start()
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
        self._watcher, self._slide, self._unshown, self._filed_slides = slides.Watcher(), 0, {}, {}
        self._take = take = Take(self.current)
        take.target = self.desktop and self.desktop.focused() or {}
        if take.target.get("class", "").lower() == "sotto" and take.target.get("title") == "Sotto":  # started from our own window
            take.target = {}
        self._said_to[self.current] = take.target
        self._paused = False
        self._personal = self.store.personal()
        self._recorder = audio.Recorder(source, lambda pcm: self._segment(take, pcm), self._level.emit, self._micError.emit, lambda: self._paused)
        self._recorder.start()
        self._awake = StayAwake()
        self._tick.start()
        sounds.play("start", self.config["sound"])
        self.changed.emit()
        self.dataChanged.emit()

    def _look_in(self) -> None:
        """The watched folder: one file at a time, and nothing while the last one is still being read."""
        if self.config["inbox"] and not self._files and (path := self.inbox.look(self.config["inbox"])):
            self.importFile(path)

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
        self._look.stop()
        self._window = {}
        self._show_slides()
        self.store.set_note(self.current, seconds=rec.seconds)
        self._ended[self.current] = True
        self.stopped.emit()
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
        note, n, start = take.note, take.n * TURNS, take.bytes / (audio.RATE * 2)
        take.n += 1
        take.bytes += len(pcm)
        d = self.folder / str(note)
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        said = "" if take in self._files else f"-{int((time.time() - len(pcm) / (audio.RATE * 2)) * 1000)}"  # the time of day it began
        self._add(note, n, start, self._put(d / f"{n:08}-{int(start * 1000)}{said}.wav", pcm))

    @staticmethod
    def _put(path: Path, pcm: bytes) -> Path:
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(audio.wav_bytes(pcm))
        return tmp.replace(path)

    def _add(self, note: int, n: int, start: float, path: Path) -> None:
        with self._count:
            self._waiting += 1
            self._left[note] += 1
        mixed = self.config["notes_speakers"] and _who(path) in ("", "call") and localstt.installed("speakers")
        (self._mixed if mixed else self._jobs).put((note, n, start, path))

    def _tell_work(self) -> None:
        """Cuts pieces where the speaker changes, so that each paragraph has one. Runs ahead of the transcription: the sound is needed only once,
        and a speech server that is away doesn't hold it up."""
        while not self._closing.is_set():
            note, n, start, path = job = self._mixed.get()
            jobs = [job]
            try:
                if note not in self._voices:
                    self._voices[note] = Voices(self.client.ear)
                if voices := self._voices[note]:
                    with wave.open(str(path)) as f:
                        pcm = f.readframes(f.getnframes())
                    turns, said = voices.split(pcm, _who(path)), _clock(path)
                    jobs = []
                    for k, (a, b, who) in enumerate(turns):
                        ms = a * 1000 // (audio.RATE * 2)
                        name = "-".join(map(str, [f"{n + k:08}", int(start * 1000) + ms, *([said + ms] if said else []), who]))
                        jobs.append((note, n + k, start + ms / 1000, self._put(path.with_name(f"{name}.wav"), pcm[a:b])))
                    path.unlink()
            except (OSError, EOFError, wave.Error, localstt.SpeechError) as e:  # deleted meanwhile, or it can't be done here: then without speakers
                for j in jobs:
                    j is not job and j[3].unlink(missing_ok=True)
                jobs = [job]
                if isinstance(e, localstt.SpeechError) and not self._closing.is_set():
                    self._voices[note] = None
                    self.failed.emit("Speakers can't be told apart right now. The text goes on without them")
            with self._count:
                self._waiting += len(jobs) - 1
                self._left[note] += len(jobs) - 1
            for j in jobs:
                self._jobs.put(j)
            if self._mixed.empty() and not self._recorder and not self._files:
                self.client.ear.stop()

    def _recover(self) -> None:
        """Transcribe pieces left behind by a crash, or by quitting while the server was away."""
        self._personal = self.store.personal()
        for d in sorted(self.folder.glob("*")) if self.folder.exists() else []:
            if not d.name.isdigit() or not self.store.has_note(int(d.name)):
                continue
            done = {r["n"] for r in self.store._all("SELECT n FROM parts WHERE note=?", int(d.name))}
            if done or any(_who(f) for f in d.glob("*.wav")):  # what the voices before sounded like is forgotten, so the rest stays without names
                self._voices[int(d.name)] = None
            end = 0.0
            for f in sorted(d.glob("*.wav")):
                n, ms = (f.stem.split("-") + [""])[:2]
                if not (n.isdigit() and ms.isdigit()) or not f.exists():
                    continue
                if _who(f) in ("", "call") and int(n) % TURNS == 0:  # it stopped while cutting this one: start over with the whole
                    for half in d.glob(f"{int(n) // TURNS:05}???-*-s*.wav"):
                        half.unlink()
                end = max(end, int(ms) / 1000 + (f.stat().st_size - 44) / (audio.RATE * 2))
                if int(n) not in done:
                    self._add(int(d.name), int(n), int(ms) / 1000, f)
                    self._ended[int(d.name)] = False
            known = self.store._all("SELECT seconds FROM notes WHERE id=?", int(d.name))[0]["seconds"]
            if end > known:
                self.store.set_note(int(d.name), seconds=end)

    def _work(self) -> None:
        before: dict[int, str] = {}
        where: dict[int, tuple] = {}  # the kind of app a recording is meant for, and the project open in it
        while not self._closing.is_set():
            note, n, start, path = self._jobs.get()
            while not self._closing.is_set():
                try:
                    with wave.open(str(path)) as f:
                        pcm = f.readframes(f.getnframes())
                    self.client.check(warm=True)
                    raw = self.client.transcribe(pcm)
                    if note not in where:
                        to = self._said_to.get(note, {})
                        kind = text.categorize(to.get("class", ""), to.get("title", "")) if to else "other"
                        names = kind == "prompts" and self.config["project_names"]
                        where[note] = kind, self.config["styles"].get(kind, "formal"), project.of_terminal(to.get("pid", 0)) if names else None
                    kind, style, names = where[note]
                    out = self.client.clean(raw, kind, style, self._personal, before.get(note, ""), names)[0] if raw else ""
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
            alone = not self.store.speakers(note)
            self.store.add_part(note, n, start, raw, out, _clock(path) / 1000, _who(path))
            if alone and self.store.speakers(note):  # a second voice: now the lines before it need a name as well
                self._relabel(note, [{**p, "who": "", "said": p["text"]} for p in self.store.parts(note)])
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
        self._voices.pop(note, None)
        live, info = self._ended.pop(note), next((n for n in self.store.notes() if n["id"] == note), None)
        if live and info:
            self.finished.emit(note, info["length"] if info["parts"] else "")
        if info and info["parts"]:
            if self.config["notes_write"] and self.client.writer:
                self._feed(note, last=True)

    # --- slides --------------------------------------------------------------------------------------------
    watching = Property(str, lambda s: s._window.get("title", ""), notify=changed)
    canWatch = Property(bool, lambda s: hasattr(s.desktop, "picture") and bool(s.client.writer), notify=changed)

    @Slot(result=list)
    def windows(self) -> list:
        """The windows to choose from: the one whose slides should be kept."""
        found = self.desktop.windows() if hasattr(self.desktop, "windows") else []
        return [{"value": w["id"], "label": w["title"][:70] or w["app"]} for w in found]

    @Slot(float)
    def watchWindow(self, window: float) -> None:
        """Keep the slides shown in this window until the recording ends. 0 stops."""
        self._window = next((w for w in self.desktop.windows() if w["id"] == int(window)), {}) if window else {}
        self._watcher = slides.Watcher()
        self._look.start() if self._window else self._look.stop()
        self.changed.emit()

    def watch_named(self, name: str) -> str:
        """The same, by a part of the window's title or app. Returns its title."""
        name = name.lower()
        found = next((w for w in (self.desktop.windows() if hasattr(self.desktop, "windows") else []) if name in f"{w['title']} {w['app']}".lower()), None)
        if found:
            self.watchWindow(found["id"])
        return self.watching if found else ""

    def _watch(self) -> None:
        if not self._recorder or self._paused:
            return
        picture = self.desktop.picture(self._window["id"])
        if picture is None:  # closed, or a call that went full screen in a window of its own
            here = self.desktop.windows()
            if not any(w["id"] == self._window["id"] for w in here):
                self._window = next((w for w in here if w["app"] == self._window["app"]), self._window)
            return
        what = self._watcher.look(slides.small(picture))
        self._show_slides(later=True)
        if not what:
            return
        note = self.current
        if what == "more" and any(s["n"] == self._slide for s in self.store.slides(note)):  # the same slide with another bullet
            n, start = self._slide, next((s["start"] for s in self.store.slides(note) if s["n"] == self._slide), self._recorder.seconds)
        else:
            self._slide += 1
            n, start = self._slide, max(0.0, self._recorder.seconds - slides.SETTLED * slides.EVERY_S)
        folder = self.folder / str(note) / "slides"
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = folder / f"{n:04}.jpg"
        path.write_bytes(slides.jpeg(picture))
        self.store.set_slide(note, n, start, str(path))
        self._unshown[n] = time.monotonic()
        self._newest[note, n] = version = self._newest.get((note, n), 0) + 1
        self._pages.put(("slide", note, (n, start, version), path.read_bytes()))
        self.dataChanged.emit()

    def _set_seen(self, note: int, n: int, words: str | None) -> None:
        slide = next((s for s in self.store.slides(note) if s["n"] == n), None)
        if not slide:
            return
        if words == "":  # only faces, or an app's own window
            self.store.drop_slide(note, n)
            Path(slide["picture"]).unlink(missing_ok=True)
            self._unshown.pop(n, None)
        elif words:
            self.store.set_slide(note, n, slide["start"], slide["picture"], words)
        self._show_slides(later=bool(self._recorder))
        self.dataChanged.emit()

    def _show_slides(self, later: bool = False) -> None:
        """Add slides to the file once they've been described. With `later`, leave out one that may still get more bullets."""
        info = self.store.note(self.current)
        for s in self.store.slides(self.current) if self._unshown and info else []:
            if s["n"] not in self._unshown or later and (s["n"] == self._slide and time.monotonic() - self._unshown[s["n"]] < 20) or not s["text"] and self._describing(s["n"]):
                continue
            del self._unshown[s["n"]]
            if not info["file"]:
                continue
            path = Path(info["file"])
            try:
                folder = path.with_name(f"{path.stem} slides")
                folder.mkdir(exist_ok=True)
                name = f"{s['at'].replace(':', '.')}.jpg"
                shutil.copyfile(s["picture"], folder / name)
                before, self._filed_slides[s["n"]] = self._filed_slides.get(s["n"]), s["text"]
                lines = s["text"].splitlines()
                if before is not None:  # it is in there already, and the picture is now the fuller one: add only the new lines
                    lines = [line for line in lines if line.strip() and line.strip() not in before]
                quote = "".join(f"> {line}\n" if line.strip() else ">\n" for line in lines)
                with open(path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(("" if before is not None else f"**{s['at']}** ![Slide]({urlquote(folder.name)}/{name})\n\n") + (quote + "\n" if quote else ""))
            except OSError:
                pass  # it is kept in Sotto, and the text's own warning has been given

    def _describing(self, n: int) -> bool:
        return self.client.writer != "" and time.monotonic() - self._unshown.get(n, 0) < 180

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
                f.write(new + "".join(f"{_line(p)}\n\n" for p in parts))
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
            self._replace(path, body)
        except (OSError, UnicodeDecodeError) as e:
            self.failed.emit(f"Couldn't add the notes to {path.name}. They're in Sotto. {getattr(e, 'strerror', '') or ''}".strip())

    @staticmethod
    def _replace(path: Path, body: str) -> None:
        tmp = path.with_name(f".{path.name}.sotto")
        tmp.write_text(body, encoding="utf-8", newline="\n")
        shutil.copymode(path, tmp)
        tmp.replace(path)

    # --- who said it ---------------------------------------------------------------------------------------
    @Slot(int, str, str)
    def nameSpeaker(self, note: int, who: str, name: str) -> None:
        """Give a voice a name, in this recording only. It changes everywhere: here, in the notes and in the file."""
        before, info = self.store.parts(note), self.store.note(note)
        self.store.name_speaker(note, who, name)
        self._relabel(note, before, info["written"] if info else "")
        self.dataChanged.emit()

    def _relabel(self, note: int, before: list[dict], written: str = "") -> None:
        """Somebody got a name, or a second voice turned up: put that in the file as well. Only the names in our own lines are touched."""
        after, info = {p["n"]: p for p in self.store.parts(note)}, self.store.note(note)
        changed = [(p, after[p["n"]]) for p in before if p["n"] in after and after[p["n"]]["who"] != p["who"]]
        if not info or not info["file"] or not changed and written in ("", info["written"]):
            return
        path = Path(info["file"])
        try:
            body, at = path.read_text(encoding="utf-8"), 0
            if written:
                body = body.replace(written, info["written"], 1)
            for was, now in changed:
                old, new = (_line({**p, "said": p["said"][:len(p["said"]) - len(p["text"]) + 30]}) for p in (was, now))
                if (found := body.find(old, at)) >= 0:
                    body, at = body[:found] + new + body[found + len(old):], found + len(new)
            self._replace(path, body)
        except (OSError, UnicodeDecodeError) as e:
            self.failed.emit(f"Couldn't change the names in {path.name}. {getattr(e, 'strerror', '') or ''}".strip())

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
        ready = writer.stretches(self.store.parts(note, names=False))
        if not last:
            ready = [s for s in ready if writer.full(s)]
        if not last and len(ready) <= self._asked.get(note, 0) or not ready:
            return
        info = self.store.note(note)
        draft = self._drafts.setdefault(note, writer.Draft(note, info["kind"], self.config["notes_style"]))
        draft.names = {label(k): v for k, v in json.loads(info["names"]).items()}
        self._asked[note] = len(ready)
        self._pages.put((draft, ready, (self._own(note), [s for s in self.store.slides(note) if s["text"]]), last))
        self._writing_changed.emit()

    def _write_work(self) -> None:
        while not self._closing.is_set():
            draft, ready, own, last = self._pages.get()
            if draft is None:
                return
            if draft == "slide":
                note, (n, start, version) = ready, own
                if version < self._newest.get((note, n), 0):
                    continue  # a fuller version of it is already waiting
                words = self.client.look(last, slides.PROMPT)
                words = words if words is None else slides.tidy(words)
                if words:
                    self._shown.setdefault(note, {})[n] = {"start": start, "text": words}
                self._seen.emit(note, n, words)
                continue
            shown = {**{s["n"]: s for s in own[1]}, **self._shown.get(draft.note, {})}.values()
            own = own[0]
            try:
                for i, stretch in list(enumerate(ready))[draft.done:]:
                    if draft.dropped or self._closing.is_set():
                        break
                    end = ready[i + 1][0]["start"] if i + 1 < len(ready) else 1e9
                    here = [s for s in shown if (stretch[0]["start"] if i else 0) <= s["start"] < end]
                    notes, tasks, *names = draft.messages(stretch, own, here)
                    said = " ".join(p["text"] for p in [*stretch, *here])
                    draft.add(self.client.ask(notes, 2500), self.client.ask(tasks, 600), said)
                    for ask in names:
                        draft.add_names(self.client.ask(ask, 100), said)
                else:
                    if last and not draft.dropped:
                        if ask := draft.merge_messages():
                            draft.merge(self.client.ask(ask, 900))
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
            self.store.set_note(note, written=body, maybe=json.dumps({f"s{k.split()[1]}": v for k, v in draft.suggestions().items()}), **({} if info["title"] or not title else {"title": title}))
            self._insert(note, info["written"], self.store.note(note)["written"])
            self.written.emit(note)
        self._writing_changed.emit()

    def belongs_in(self, note: int, front: dict | None) -> bool:
        """Should its text be typed into the window in front? Only if it was started there, and is something said to it rather than a lecture."""
        to, info = self._said_to.get(note, {}), self.store.note(note)
        return bool(self.config["paste_long"] and front and to.get("window") and to["window"] == front.get("window")
                    and info and info["seconds"] <= 1800 and not info["file"] and not self.store.slides(note))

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
        self._voices.pop(note, None)
        self.store.delete_note(note)
        self.forget_audio([note])
        self.dataChanged.emit()

    def forget_audio(self, notes: list[int]) -> None:
        for n in notes:
            shutil.rmtree(self.folder / str(int(n)), ignore_errors=True)

    def as_text(self, note: int, markdown: bool = False) -> str:
        info = next((n for n in self.store.notes() if n["id"] == note), None)
        parts = self.store.parts(note)
        if markdown:
            shown = [{**s, "text": "Slide:\n\n" + "\n".join(f"> {line}" for line in s["text"].splitlines())} for s in self.store.slides(note) if s["text"]]
            parts = sorted([*shown, *parts], key=lambda p: p["start"])
        if not markdown or not info:
            return "\n\n".join(p["said"] for p in parts) if any(p["who"] for p in parts) else text.join(p["text"] for p in parts)
        body = "\n\n".join(_line({"said": p["text"], **p}) for p in parts)
        if info["written"]:
            body = f"## Notes\n\n{info['written']}\n\n## Transcript\n\n{body}"
        return f"# {info['name']}\n\n{info['when']}, {info['length']}\n\n{body}\n"

    def shutdown(self) -> None:
        self.stop()
        self._closing.set()
        self._pages.put((None, [], "", False))
