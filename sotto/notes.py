"""Long recordings: hours of talking, transcribed and saved piece by piece as it goes.

Each finished stretch of audio is written to disk before it is transcribed and removed afterwards, so
neither a crash nor an unreachable server loses anything. Leftovers are transcribed at the next start.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import os
import math
import queue
import re
import shutil
import sqlite3
import threading
import time
import traceback
import wave
from collections import Counter
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from urllib.parse import quote as urlquote

import numpy as np
from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot

from . import audio, handoff, localstt, playing, project, sheet, shared, slides, sounds, text, writer
from .learn import Personal
from .client import Client, ServerError
from .config import DATA_DIR, Config
from .inbox import EVERY_S as INBOX_S
from .inbox import Inbox
from .speakers import Voices
from .store import Store, clock, label
from .system import StayAwake

RETRY_S = 20
HURRIED = 4.0      # words a second. People speak 2 to 3.5
LOW_MB, NO_MB = 200, 5  # this little room on the disk is worth a word, and this little is none
FULL = "The disk is full, so nothing can be recorded"
TURNS = 1000  # a piece can be cut into this many, where one speaker follows another: its number and those after it are kept free


class Take:
    """One run of audio being cut into pieces: a live recording, or a file."""

    def __init__(self, note: int):
        self.note, self.bytes = note, 0
        self.count = itertools.count()  # shared by the two takes of a capture
        self.who = ""  # you | call: whose sound this is, when the two are heard apart
        self.recorder: audio.Recorder | None = None
        self.file = False  # it was said some other time
        self.target: dict = {}  # the window in front when it started
        self.captured = False


def _who(path: Path | str) -> str:
    """Whose voice a piece of sound is, if that is known: it's at the end of its name. "call" can be several people."""
    end = re.search(r"-(you|call|s\d+)$", Path(path).stem)
    return end[1] if end else ""


def _until(path: Path) -> float:
    """When in the recording a piece ends."""
    return int(path.stem.split("-")[1]) / 1000 + (path.stat().st_size - 44) / (audio.RATE * 2)


def _clock(path: Path | str) -> int:
    """The time of day a piece began, in ms. 0 for files."""
    return next((int(x) for x in Path(path).stem.split("-")[2:3] if x.isdigit()), 0)


def _hash(content: bytes) -> str:
    return hashlib.blake2b(content, digest_size=16).hexdigest()


def _line(p: dict) -> str:
    return f"**{p['at']}** {p['said']}"


def stamp(started: float) -> str:
    d = datetime.fromtimestamp(started)
    return f"{d:%B} {d.day}, {d.year}, " + d.strftime("%I:%M %p").lstrip("0")


class Notes(QObject):
    deleted = Signal()       # a recording and all of its text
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
    _full = Signal(object)  # a piece of this take didn't fit on the disk
    _fileEnd = Signal(object)
    _arrived = Signal(list)

    def __init__(self, config: Config, store: Store, client: Client, folder: Path | None = None):
        super().__init__()
        self.config, self.store, self.client = config, store, client
        self.folder = folder or DATA_DIR / "recordings"
        self.current = 0
        self._recorder: audio.Recorder | None = None
        self._awake: StayAwake | None = None
        self._take: Take | None = None
        self._voice: Take | None = None  # the microphone during a capture
        self._mine: list[float] = []     # how loud it is
        self._files: list[Take] = []
        self._paused = False
        self._waiting = 0   # pieces recorded but not transcribed yet
        self._trouble = ""  # why transcription is held up
        self._unfiled: set[int] = set()  # recordings whose file couldn't be written just now
        self._personal = store.personal()
        self._jobs: queue.Queue = queue.Queue()
        self._pieces: queue.Queue = queue.Queue()  # as they were recorded, perhaps with several speakers in them
        self._voices: dict[int, Voices | None] = {}  # those of each recording; None: too late to tell them apart
        self._closing = threading.Event()
        self._count = threading.Lock()
        self._tick = QTimer(self, interval=1000)
        self._tick.timeout.connect(self._second)
        self._part.connect(self._save)
        self._micError.connect(self._mic_failed)
        self._full.connect(self._disk_full, Qt.ConnectionType.QueuedConnection)  # not in the middle of stop()
        self._fileEnd.connect(self._file_done)
        self._level.connect(self._set_bands)
        self._bands = [0.0] * audio.BANDS
        self._said_to: dict[int, dict] = {}  # the window each recording was started in
        self._left: Counter = Counter()  # pieces still to transcribe, for each recording
        self._missing: dict[int, float] = {}  # when the first piece began that didn't fit on the disk
        self.cut_short: dict[int, str] = {}  # what to say about a recording that ended by itself
        self._ended: dict[int, bool] = {}  # recordings that have stopped but still have pieces to transcribe, and whether they were live
        self._drafts: dict[int, writer.Draft] = {}  # notes being written
        self._asked: dict[int, int] = {}  # how many stretches of each were handed to the writer
        self._pages: queue.Queue = queue.Queue()
        self._wrote.connect(self._set_written)
        self._writing_changed.connect(self.dataChanged)
        self.trim = lambda picture: picture  # takes off what lies on top of a window, where that is in its picture
        self.desktop = None          # set by the app: finds windows and takes their picture
        self._window: dict = {}      # the window whose slides are being kept
        self._watcher = shared.Watcher()
        self._slide = 0              # the last slide's number
        self._newest: dict[tuple[int, int], int] = {}  # how often each slide was replaced by a fuller version
        self._filed_slides: dict[tuple[int, int], str] = {}  # the text of those that are in its file, by recording and slide
        self._redrawn: set[tuple[int, int]] = set()  # those with the same layout as the one before and much drawn differently, such as a chart
        self._hurried: set[int] = set()  # recordings of something that plays faster than it was spoken
        self._unshown: dict[tuple[int, int], float] = {}  # those that aren't yet, and since when: more bullets may still be coming
        self._terms: dict[int, dict[str, int]] = {}  # names and words on the slides, to spell them right in the transcript
        self._mended: dict[int, list[tuple[str, str]]] = {}  # paragraphs that were put right after they went into the file
        self._shown: dict[int, dict[int, dict]] = {}  # what was on the screen, for the writer
        self._seen.connect(self._set_seen)
        self._look = QTimer(self, interval=int(slides.EVERY_S * 1000))
        self._look.timeout.connect(self._watch)
        self.inbox = Inbox(store)
        self._arrivals = QTimer(self, interval=INBOX_S * 1000)
        self._arrivals.timeout.connect(self._look_in)
        self._looking = False
        self._arrived.connect(self._take_in)
        self._arrivals.start()
        threading.Thread(target=self._write_work, name="sotto-writer", daemon=True).start()
        threading.Thread(target=self._work, name="sotto-notes", daemon=True).start()
        threading.Thread(target=self._cut_work, name="sotto-speakers", daemon=True).start()
        self._recover()

    bands = Property(list, lambda s: s._bands, notify=bandsChanged)
    active = Property(bool, lambda s: s._recorder is not None, notify=changed)
    paused = Property(bool, lambda s: s._paused, notify=changed)
    elapsed = Property(str, lambda s: clock(s._recorder.seconds if s._recorder else 0), notify=changed)
    currentId = Property(int, lambda s: s.current, notify=changed)
    waiting = Property(int, lambda s: s._waiting, notify=changed)
    trouble = Property(str, lambda s: s._trouble, notify=changed)

    def _both_levels(self, bands: list) -> None:
        self._level.emit([max(b) for b in zip(bands, self._mine)] if self._mine and self._voice else bands)

    def _set_bands(self, bands: list) -> None:
        self._bands = bands
        self.bandsChanged.emit()

    @Slot()
    def toggle(self) -> None:
        self.stop() if self._recorder else self.start()

    @Slot()
    def start(self, to: str = "", kind: str = "", captured=None, voice=None) -> None:
        """`to` is a Markdown file or a folder to write to while it runs, instead of the one in the settings. For a capture, `captured` is the
        sound of the computer, and `voice` the microphone."""
        if self._recorder:
            return
        if self.room() < NO_MB:
            self.failed.emit(FULL)
            return
        try:
            source = captured or audio.open_source(self.config["mic"], self.config["mic_command"])
            if self.config["computer_sound"] and playing.available() and not captured:
                source = playing.WithMicrophone(source)
        except (OSError, RuntimeError):
            self.failed.emit("Can't open the microphone")
            return
        self.current = self.store.new_note(kind if kind in writer.KINDS else self.config["notes_kind"])
        if to or self.config["notes_folder"] and not captured:
            self.save_to(self.current, to or self.config["notes_folder"])
        self._watcher, self._slide = shared.Watcher(), 0
        self._terms[self.current] = {}
        self._take = take = Take(self.current)
        take.target = not captured and self.desktop and self.desktop.focused() or {}
        if take.target.get("class", "").lower() == "sotto" and take.target.get("title") == "LibreWispr":  # started from our own window
            take.target = {}
        self._said_to[self.current] = take.target
        self._paused = False
        self._personal = self.store.personal()
        self._recorder = take.recorder = audio.Recorder(source, lambda pcm: self._segment(take, pcm), self._both_levels, self._micError.emit, lambda: self._paused)
        self._recorder.start()
        if voice:
            self._voice = mine = Take(self.current)
            mine.count, take.captured, mine.captured = take.count, True, True
            mine.recorder = audio.Recorder(voice, lambda pcm: self._segment(mine, pcm), lambda bands: setattr(self, "_mine", bands), lambda why: None, lambda: self._paused)
            mine.recorder.start()
        self._awake = StayAwake()
        self._tick.start()
        sounds.play("start", self.config["sound"])
        self.changed.emit()
        self.dataChanged.emit()
        if not captured and (low := self.low()):
            self.failed.emit(low)

    def room(self) -> int:
        """MB left for the sound."""
        return shutil.disk_usage(self.folder.parent).free // 1_000_000

    def low(self) -> str:
        return f"Only {free} MB are left on the disk. When it's full, the recording ends" if (free := self.room()) < LOW_MB else ""

    def _look_in(self) -> None:
        """The watched folder: one file at a time, and nothing while the last one is still being read."""
        if self.config["inbox"] and not self._files and not self._looking:
            self._looking = True  # in a thread, because a network drive can take its time to answer
            threading.Thread(target=lambda: self._arrived.emit(self.inbox.look(self.config["inbox"])), daemon=True).start()

    def _take_in(self, there: list) -> None:
        self._looking = False
        if path := self.inbox.take(there):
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
        take.file = True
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
        self._set_seconds(take.note, take.recorder.seconds)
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
        if self._voice:
            mine, self._voice, self._mine = self._voice, None, []
            if len(end := mine.recorder.stop()) > audio.RATE // 2:
                self._segment(mine, end)
        if len(tail) > audio.RATE // 2:
            self._segment(self._take, tail)
        self._awake.release()
        self._look.stop()
        self._window = {}
        self._show_slides()
        self._set_seconds(self.current, rec.seconds)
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

    def _disk_full(self, take: Take) -> None:
        """The recording ends here, with everything that did fit."""
        if take in self._files:
            self._file_done(take)
        elif self._recorder and take.note == self.current:
            self.stop()
        at = self._missing.pop(take.note, None)
        if at is not None:  # said once, though the two takes of a capture both end with a piece that doesn't fit
            self._set_seconds(take.note, at)
            self.cut_short[take.note] = f"The disk is full, so the recording stopped at {clock(at)}. Everything until then is safe" if at else "The disk is full, so nothing was recorded"
            self.failed.emit(self.cut_short[take.note])

    def _set_seconds(self, note: int, seconds: float) -> None:
        with suppress(sqlite3.OperationalError):  # the disk is full: _recover finds out how long it was
            self.store.set_note(note, seconds=seconds)

    def _second(self) -> None:
        if self._recorder:
            if int(self._recorder.seconds) % 15 == 0:
                self._set_seconds(self.current, self._recorder.seconds)
            self.changed.emit()

    # --- pieces of audio ----------------------------------------------------------------------------------
    def _segment(self, take: Take, pcm: bytes) -> None:
        """Called from the recording thread, and once more at the end."""
        note, start = take.note, take.bytes / (audio.RATE * 2)
        take.bytes += len(pcm)
        if take.captured and (not playing.spoken(pcm) or take.who == "you" and self._is_echo(take, start, len(pcm) / (audio.RATE * 2))):
            return
        n = next(take.count) * TURNS
        d = self.folder / str(note)
        said = "" if take.file else f"-{int((time.time() - len(pcm) / (audio.RATE * 2)) * 1000)}"  # the time of day it began
        try:
            d.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = self._put(d / f"{n:08}-{int(start * 1000)}{said}{'-' if take.who else ''}{take.who}.wav", pcm)
        except OSError:
            self._missing[note] = min(start, self._missing.get(note, start))
            self._full.emit(take)
        else:
            self._add(note, n, start, path)

    @staticmethod
    def _put(path: Path, pcm: bytes) -> Path:
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_bytes(audio.wav_bytes(pcm))
        except OSError:
            tmp.unlink(missing_ok=True)
            raise
        return tmp.replace(path)

    def _is_echo(self, voice: Take, start: float, seconds: float) -> bool:
        """Without headphones, the microphone hears the call as well. That would be in the transcript twice."""
        a, b = int(start * 50), int((start + seconds) * 50)
        return playing.echo(np.array(voice.recorder.loud[a:b]), np.array(self._take.recorder.loud[a:b]))

    def _add(self, note: int, n: int, start: float, path: Path, whole: bool = True) -> None:
        with self._count:
            self._waiting += 1
            self._left[note] += 1
        self._pieces.put((note, n, start, path, whole))

    def _cut_work(self) -> None:
        """Cuts pieces where the speaker changes, so that each paragraph has one. Runs ahead of the transcription: the sound is needed only once,
        and a speech server that is away doesn't hold it up."""
        while not self._closing.is_set():
            *job, whole = self._pieces.get()
            note, n, start, path = job
            jobs, who = [job], _who(path)
            try:
                tells = self.config["notes_speakers"] and localstt.installed("speakers")
                if whole and (who or tells):
                    if note not in self._voices:
                        self._voices[note] = Voices(self.client.ear if tells else None)
                    if voices := self._voices[note]:
                        with wave.open(str(path)) as f:
                            pcm = f.readframes(f.getnframes())
                        turns, said, jobs = voices.split(pcm, who), _clock(path), []
                        for k, (a, b, one) in reversed([*enumerate(turns)]):  # the first one last: it can have the name of the whole, which has to be there until the others are
                            ms = a * 1000 // (audio.RATE * 2)
                            name = "-".join(map(str, [f"{n + k:08}", int(start * 1000) + ms, *([said + ms] if said else []), one]))
                            jobs.insert(0, (note, n + k, start + ms / 1000, self._put(path.with_name(f"{name}.wav"), pcm[a:b])))
                        if path not in (j[3] for j in jobs):
                            path.unlink()
            except Exception as e:  # deleted meanwhile, or it can't be done: then without speakers. Whatever it is, this thread has to go on, or nothing after it becomes text
                for j in jobs:
                    j is not job and j[3].unlink(missing_ok=True)
                jobs = [job]
                if not isinstance(e, (OSError, EOFError, wave.Error)) and not self._closing.is_set():
                    self._voices[note] = None
                    self.failed.emit("Speakers can't be told apart right now. The text goes on without them")
            with self._count:
                self._waiting += len(jobs) - 1
                self._left[note] += len(jobs) - 1
            for j in jobs:
                self._jobs.put(j)
            if self._voices.get(note) and self._pieces.empty() and not self._recorder and not self._files:
                self.client.ear.stop()

    def _recover(self) -> None:
        """Transcribe pieces left behind by a crash, or by quitting while the server was away."""
        self._personal = self.store.personal()
        for d in sorted(self.folder.glob("*")) if self.folder.exists() else []:
            if not d.name.isdigit() or not self.store.has_note(int(d.name)):
                continue
            done = {r["n"] for r in self.store._all("SELECT n FROM parts WHERE note=?", int(d.name))}
            if done or any(_who(f).startswith("s") for f in d.glob("*.wav")):  # what the voices before sounded like is forgotten, so the rest stays without names
                self._voices[int(d.name)] = None
            for n in {f.name[:5] for f in d.glob("?????000-*.wav")}:
                whole, *cut = sorted(d.glob(f"{n}???-*.wav"), key=lambda f: (f.name[5:8] != "000", -f.stat().st_size))
                if cut and _until(whole) > min(int(f.stem.split("-")[1]) for f in cut) / 1000 + 0.1:  # it stopped while cutting this one: start over with the whole
                    for f in cut:
                        f.unlink()
            end = 0.0
            for f in sorted(d.glob("*.wav")):
                n, ms = (f.stem.split("-") + [""])[:2]
                if not (n.isdigit() and ms.isdigit()):
                    continue
                end = max(end, _until(f))
                if int(n) not in done:
                    # An earlier LibreWispr numbered its pieces one by one, with five digits. So the numbers that cutting one would need belong to others.
                    self._add(int(d.name), int(n), int(ms) / 1000, f, whole=_who(f) in ("", "call") and len(n) == 8)
                    self._ended[int(d.name)] = False
            known = self.store._all("SELECT seconds FROM notes WHERE id=?", int(d.name))[0]["seconds"]
            if end > known:
                self.store.set_note(int(d.name), seconds=end)

    def _listen(self, note: int, pcm: bytes) -> str:
        """The words in a piece. Lectures are often watched at a higher speed, and a speech model makes twice as many mistakes at 2x. Drawn out
        again, it hears most of that. Nobody speaks that fast by themselves, so the number of words gives it away."""
        seconds, hurried = len(pcm) / 2 / audio.RATE, note in self._hurried
        raw = self.client.transcribe(audio.slower(pcm) if hurried else pcm)
        if seconds < 4 or self.config["stt_source"] != "builtin":
            return raw
        pace = len(raw.split()) / seconds
        if not hurried and pace > HURRIED:
            self._hurried.add(note)  # from now on at once
            return self.client.transcribe(audio.slower(pcm)) or raw
        if hurried and pace < 0.7 * HURRIED:
            self._hurried.discard(note)
        return raw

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
                    raw = self._listen(note, pcm)
                    if note not in where:
                        to = self._said_to.get(note, {})
                        kind = text.categorize(to.get("class", ""), to.get("title", "")) if to else "other"
                        names = kind == "prompts" and self.config["project_names"]
                        where[note] = kind, self.config["styles"].get(kind, "formal"), project.of_terminal(to.get("pid", 0)) if names else None
                    kind, style, names = where[note]
                    names = names or shared.spelled(self._terms.get(note, {}))
                    out = self.client.clean(raw, kind, style, self._knowing(note), before.get(note, ""), names)[0] if raw else ""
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
                except Exception:  # nothing we know of. The sound stays on disk for the next start, and the pieces after it still become text
                    traceback.print_exc()
                    self._part.emit(note, n, start, "", "", "")
                    break

    def _save(self, note: int, n: int, start: float, raw: str, out: str, path: str) -> None:
        alone = path and not self.store.speakers(note)
        try:
            if path:
                self.store.add_part(note, n, start, raw, out, _clock(path) / 1000, _who(path))
        except sqlite3.Error as e:  # the disk is full, or the database is damaged. The sound is safe, so there's time
            self._trouble = "The disk is full" if "full" in str(e) else "The text can't be saved. It may help to quit LibreWispr and open it again"
            self.changed.emit()
            return self._closing.is_set() or QTimer.singleShot(int(RETRY_S * 1000), lambda: self._save(note, n, start, raw, out, path))
        with self._count:
            self._waiting -= 1
            self._left[note] -= 1
        self._trouble = ""
        if path:
            with suppress(sqlite3.Error):  # what matters is saved
                if alone and self.store.speakers(note):  # a second voice: now the lines before it need a name as well
                    self._refile(note, [({**p, "said": p["text"]}, p) for p in self.store.parts(note) if p["who"]])
                self._append(note)
                if out and self.config["learn"] and not (self.store.note(note) or {"private": 1})["private"]:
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
        parts = self.store.parts(note)
        if any(p["voice"] == "you" for p in parts):  # two streams were written down piece by piece: put them in the order in which they were said
            self._refile(note, list(zip(sorted(parts, key=lambda p: p["n"]), parts)), whole=True)
        live, info = self._ended.pop(note), next((n for n in self.store.notes() if n["id"] == note), None)
        if live and info:
            self.finished.emit(note, info["length"] if info["parts"] else "")
        if info and info["parts"]:
            if self.config["notes_write"] and self.client.writer:
                self._feed(note, last=True)

    # --- slides --------------------------------------------------------------------------------------------
    watching = Property(str, lambda s: s._window.get("title", ""), notify=changed)
    canWatch = Property(bool, lambda s: getattr(s.desktop, "sees_windows", False) and bool(s.client.writer), notify=changed)

    @property
    def window(self) -> dict:
        """The window that is being looked at right now. Wherever it is set, capture.py puts an outline around it."""
        return self._window

    def _knowing(self, note: int) -> Personal:
        """The user's own words, and those on the slides so far."""
        seen = self._terms.get(note)
        return Personal([*self._personal.terms, *shared.terms(seen, self._personal)], self._personal.confusions) if seen else self._personal

    def _learn_slide(self, note: int, start: float, words: str) -> None:
        """A slide has been read: spell its names right, also in what was said since it appeared."""
        for w in shared.names(words):
            self._terms.setdefault(note, {})[w] = self._terms.get(note, {}).get(w, 0) + 1
        knowing = self._knowing(note)
        for p in self.store.parts(note):
            if p["start"] >= start - 60 and (better := knowing.fix(p["text"])[0]) != p["text"]:
                self.store.set_part(note, p["n"], better)
                self._mended.setdefault(note, []).append((p["text"], better))

    @Slot(result=list)
    def windows(self) -> list:
        """The windows to choose from: the one whose slides should be kept."""
        found = self.desktop.windows() if hasattr(self.desktop, "windows") else []
        return [{"value": w["id"], "label": w["title"][:70] or w["app"]} for w in found]

    @Slot(float)
    def watchWindow(self, window: float) -> None:
        """Keep the slides shown in this window until the recording ends. 0 stops."""
        self.watch(next((w for w in self.desktop.windows() if w["id"] == int(window)), {}) if window else {})

    def watch(self, what: dict) -> None:
        """The same for a window as in desktop.windows(), or a part of the screen: {"area": …, "rect": (left, top, width, height)}."""
        self._window = what
        self._watcher.start_over()
        self._watcher.blurred = "jitsi meet" in what.get("title", "").lower()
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
        self.changed.emit()  # first the outline goes to where the window is now, or away
        area = self._window.get("area")
        place = {} if area or not self._window else self.desktop.place(self._window["id"]) or {}
        if not self._window or not area and not place.get("shown") and not place.get("elsewhere"):
            return  # put away. Some systems still hand out pictures of it then. On another workspace, it goes on: this window was chosen
        picture = self.desktop.area(*self._window["rect"]) if area else self.desktop.picture(self._window["id"])
        if picture is None:  # minimised, or closed: capture.py deals with that
            return
        what, picture = self._watcher.look(self.trim(picture))
        self._show_slides(later=True)
        if not what:
            return
        note = self.current
        if what == "more" and any(s["n"] == self._slide for s in self.store.slides(note)):  # the same slide with another bullet
            n, start = self._slide, next((s["start"] for s in self.store.slides(note) if s["n"] == self._slide), self._recorder.seconds)
        else:
            self._slide += 1
            n, start = self._slide, max(0.0, self._recorder.seconds - slides.SETTLED * slides.EVERY_S)
        if what == "new" and self._watcher.redrawn:
            self._redrawn.add((note, n))
        folder = self.folder / str(note) / "slides"
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = folder / f"{n:04}.jpg"
        path.write_bytes(slides.jpeg(picture))
        self.store.set_slide(note, n, start, str(path))
        self._unshown[note, n] = time.monotonic()
        self._newest[note, n] = version = self._newest.get((note, n), 0) + 1
        self._pages.put(("slide", note, (n, start, version), path.read_bytes()))
        self.dataChanged.emit()

    def _set_seen(self, note: int, n: int, words: str | None) -> None:
        slide = next((s for s in self.store.slides(note) if s["n"] == n), None)
        if not slide:
            return
        same, fuller = self._known_slide(note, slide, words) if words else (None, False)
        if words == "" or same:  # only faces, or an app's own window; or a slide that is there already
            if fuller:  # then its picture is the better one for that
                Path(slide["picture"]).replace(same["picture"])
                self.store.set_slide(note, same["n"], same["start"], same["picture"], words)
                self._unshown[note, same["n"]] = time.monotonic()
                self._shown.setdefault(note, {})[same["n"]] = {"start": same["start"], "text": words}
            self.store.drop_slide(note, n)
            Path(slide["picture"]).unlink(missing_ok=True)
            self._unshown.pop((note, n), None)
            self._shown.get(note, {}).pop(n, None)
        elif words:
            self.store.set_slide(note, n, slide["start"], slide["picture"], words)
            self._learn_slide(note, slide["start"], words)
        elif (note, n) in self._unshown:  # nobody could look at it, so there's nothing to wait for
            self._unshown[note, n] = -math.inf  # not 0: a computer that has just started counts from there
        self._show_slides(later=bool(self._recorder))
        self.dataChanged.emit()

    def _known_slide(self, note: int, slide: dict, words: str) -> tuple[dict | None, bool]:
        """An earlier slide that says the same, and whether this one says more. The picture alone can't always tell: a talk is shown large, then
        small beside its speaker."""
        if (note, slide["n"]) in self._redrawn:
            return None, False
        earlier = [s for s in self.store.slides(note) if s["n"] < slide["n"] and s["text"]]
        for s in reversed(earlier):
            if slides.says_nothing_new(words, s["text"]):
                return s, False
        if earlier and len(words) < 2 * len(earlier[-1]["text"]) and slides.says_nothing_new(earlier[-1]["text"], words):
            return earlier[-1], True
        return None, False

    def _show_slides(self, later: bool = False) -> None:
        """Add slides to the file once they've been described. With `later`, leave out one that may still get more bullets."""
        for note, s in [(note, s) for note in {note for note, _ in self._unshown} for s in self.store.slides(note)]:
            info, one = self.store.note(note), (note, s["n"])
            if one not in self._unshown or later and one == (self.current, self._slide) and time.monotonic() - self._unshown[one] < 20 or not s["text"] and self._describing(one):
                continue
            del self._unshown[one]
            if not info["file"]:
                continue
            path = Path(info["file"])
            try:
                folder = path.with_name(f"{path.stem} slides")
                folder.mkdir(exist_ok=True)
                name = sheet.picture(s)
                shutil.copyfile(s["picture"], folder / name)
                before, self._filed_slides[one] = self._filed_slides.get(one), s["text"]
                lines = s["text"].splitlines()
                if before is not None:  # it is in there already, and the picture is now the fuller one: add only the new lines
                    lines = [line for line in lines if line.strip() and line.strip() not in before]
                quote = "".join(f"> {line}\n" if line.strip() else ">\n" for line in lines)
                with open(path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(("" if before is not None else f"**{s['at']}** ![Slide]({urlquote(folder.name)}/{name})\n\n") + (quote + "\n" if quote else ""))
            except OSError:
                pass  # it is kept in LibreWispr, and the text's own warning has been given

    def _describing(self, one: tuple[int, int]) -> bool:
        return self.client.writer != "" and time.monotonic() - self._unshown.get(one, -math.inf) < 180

    # --- the Markdown file ---------------------------------------------------------------------------------
    def save_to(self, note: int, to: str) -> str:
        """Write a recording to a Markdown file from here on, starting with what there is. Returns the file."""
        info, path = self.store.note(note), Path(to).expanduser()
        if to.endswith(("/", "\\")) or path.is_dir() or not path.suffix:
            d = datetime.fromtimestamp(info["started"])
            name = f"{d:%Y-%m-%d %H.%M} {writer.KINDS[info['kind']][0]}"
            path = next(p for n in range(1, 1000) if not (p := path / (f"{name} {n}.md" if n > 1 else f"{name}.md")).exists())
        self.store.set_note(note, file=str(path.absolute()), filed=-1, before="")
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
                had = path.read_bytes() if path.exists() else None
                if before := (had or b"").decode("utf-8", "replace"):
                    new = "" if top in before.splitlines() else "\n" * (2 - min(2, len(before) - len(before.rstrip("\n")))) + new
                if new:
                    self.store.set_note(note, before="new" if had is None else f"{len(had)} {_hash(had)}")
            parts = [p for p in self.store.parts(note) if p["n"] > info["filed"]]
            with open(path, "a", encoding="utf-8", newline="\n") as f:
                f.write(new + "".join(f"{_line(p)}\n\n" for p in parts))
            self.store.set_note(note, filed=max((p["n"] for p in parts), default=info["filed"]))
        except OSError as e:
            if note not in self._unfiled:  # say it once; the next part tries again with everything that's missing
                self.failed.emit(f"Can't write to {path.name}: {e.strerror}. The recording is safe in LibreWispr")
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
        return typed.replace(self._block(info, info["written"]).strip(), "").strip() if info["written"] else typed

    def _block(self, info: dict, written: str) -> str:
        """The notes as they stand in the file: with the slides that have been put next to it."""
        folder = Path(info["file"]).with_name(f"{Path(info['file']).stem} slides")
        shown = [s for s in self.store.slides(info["id"]) if (folder / sheet.picture(s)).exists()]
        return f"## Notes\n\n{sheet.with_pictures(written, shown, folder.name, info['started'])}\n"

    def _insert(self, note: int, old: str, new: str) -> None:
        """Put the finished notes above the transcript, in place of an earlier version if that is still as we wrote it."""
        info = self.store.note(note)
        if not info["file"]:
            return
        self._append(note)
        path = Path(info["file"])
        try:
            body, block, before = path.read_text(encoding="utf-8"), self._block(info, new), self._block(info, old)
            for was, now in self._mended.pop(note, []):  # words that a slide showed how to spell
                body = body.replace(was, now, 1)
            if old and before in body:
                body = body.replace(before, block, 1)
            else:
                _, _, at = self._typed(info)
                body = body[:at].rstrip("\n") + f"\n\n{block}" + (body[at:] or "\n")
            self._replace(path, body)
        except (OSError, UnicodeDecodeError) as e:
            self.failed.emit(f"Couldn't add the notes to {path.name}. They're in LibreWispr. {getattr(e, 'strerror', '') or ''}".strip())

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
        if info:
            self._refile(note, [(was, now) for was, now in zip(before, self.store.parts(note)) if was["who"] != now["who"]], info["written"])
        self.dataChanged.emit()

    def _refile(self, note: int, lines: list[tuple[dict, dict]], written: str = "", whole: bool = False) -> None:
        """Paragraphs have another name now, or another place: put that in the file as well, and leave everything else as it is. How they were, in the
        order of the file, and how they are. `whole`: only if none of them was edited there."""
        info = self.store.note(note)
        if not info or not info["file"] or not lines and written == info["written"]:
            return
        path = Path(info["file"])
        try:
            body, at = path.read_text(encoding="utf-8"), 0
            if written:
                body = body.replace(self._block(info, written), self._block(info, info["written"]), 1)
            for was, now in lines:
                old, new = (_line(p if whole else {**p, "said": p["said"][:len(p["said"]) - len(p["text"]) + 30]}) for p in (was, now))  # they may have corrected the text
                if (found := body.find(old, at)) >= 0 or not whole and (found := body.find(old)) >= 0:
                    body, at = body[:found] + new + body[found + len(old):], found + len(new)
                elif whole:
                    return
            self._replace(path, body)
        except (OSError, UnicodeDecodeError) as e:
            self.failed.emit(f"Couldn't change {path.name}. {getattr(e, 'strerror', '') or ''}".strip())

    def unfile(self, info: dict) -> None:
        """A recording was thrown away right after it began. Its file goes too if the recording made it, and one that was there before gets back exactly what it had.
        Neither if somebody has typed something meanwhile. Pictures are never in there this early."""
        path, size = Path(info["file"]), int(info["before"].split()[0]) if info["before"][:1].isdigit() else 0
        try:
            had = path.read_bytes()
            if not info["before"] or not re.fullmatch(rf"\s*# .*{re.escape(stamp(info['started']))}\s+## Transcript\s*", had[size:].decode("utf-8", "replace")):
                return
            if info["before"] == "new":
                path.unlink()
            elif info["before"] == f"{size} {_hash(had[:size])}":
                os.truncate(path, size)
        except OSError:
            pass

    def set_voices(self, both: bool, call: bool) -> None:
        """Whether the user's voice and the rest are told apart in the transcript of the capture that is running."""
        if self._voice:
            self._voice.who, self._take.who = "you" if both else "", "call" if both and call else ""

    @property
    def seconds(self) -> float:
        return self._recorder.seconds if self._recorder else 0.0

    def set_kind(self, note: int, kind: str) -> None:
        self.store.set_note(note, kind=kind)
        if note in self._drafts:
            self._drafts[note].kind = kind  # what is written from here on
        self.dataChanged.emit()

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
        parts = self.store.parts(note, names=False)
        if not last and any(p["voice"] == "you" for p in parts):  # two streams: what the other one has to say in between may still come
            parts = [p for p in parts if p["start"] < parts[-1]["start"] - audio.Recorder.MAX_SEGMENT_S]
        ready = writer.stretches(parts)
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
                    draft.write(self.client.ask, stretch, own, here)
                else:
                    if last and not draft.dropped:
                        if ask := draft.merge_messages():
                            try:
                                draft.merge(self.client.ask(ask, 400 + 40 * (len(draft.decided) + len(draft.todo) + len(draft.open))))
                            except ServerError:
                                pass  # the lists stay as they were found, which is only less tidy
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
            try:
                self.store.set_note(note, written=body, **({} if info["title"] or not title else {"title": title}))
                self.store.suggest_names(note, {f"s{k.split()[1]}": v for k, v in draft.suggestions().items()})
                self._insert(note, info["written"], self.store.note(note)["written"])
                self.written.emit(note)
            except sqlite3.OperationalError:
                self.failed.emit("No notes this time. The disk is full")
        self._writing_changed.emit()

    def belongs_in(self, note: int, front: dict | None) -> bool:
        """Should its text be typed into the window in front? Only if it was started there, and is something said to it rather than a lecture."""
        to, info = self._said_to.get(note, {}), self.store.note(note)
        return bool(self.config["paste_long"] and front and to.get("window") and to["window"] == front.get("window")
                    and info and not info["private"] and info["seconds"] <= 1800 and not info["file"] and not self.store.slides(note))

    # --- managing recordings -------------------------------------------------------------------------------
    @Slot(int)
    def delete(self, note: int) -> None:
        self._unshown = {one: since for one, since in self._unshown.items() if one[0] != note}  # nothing more goes into its file
        if note == self.current and self._recorder:
            self.stop()
        for take in [t for t in self._files if t.note == note]:
            self._files.remove(take)
            take.recorder.stop()
        if note in self._drafts:
            self._drafts.pop(note).dropped = True
            self._asked.pop(note, None)
        self._ended.pop(note, None)
        self._terms.pop(note, None)
        self._mended.pop(note, None)
        self._voices.pop(note, None)
        self.store.delete_note(note)
        self.forget_audio([note])
        self.deleted.emit()
        self.dataChanged.emit()

    def unfinished(self) -> set[int]:
        """Recordings whose text or notes are still growing. Asked from another thread."""
        return {*([self.current] if self._recorder else []), *list(self._ended), *(t.note for t in list(self._files)), *list(self._drafts)}

    def left(self, note: int) -> int:
        """How many pieces of it are still to be transcribed."""
        return self._left[note]

    def export(self, note: int, path: Path) -> None:
        """A copy as Markdown with its slides, or as plain text."""
        if path.suffix == ".txt":
            path.write_text(self.as_text(note), encoding="utf-8")
            return
        shown, folder = self.store.slides(note), path.with_name(f"{path.stem} slides")
        path.write_text(self.as_text(note, markdown=True, folder=folder.name if shown else ""), encoding="utf-8")
        if shown:
            folder.mkdir(exist_ok=True)
            for s in shown:
                shutil.copyfile(s["picture"], folder / sheet.picture(s))

    def forget_audio(self, notes: list[int]) -> None:
        for n in notes:
            shutil.rmtree(self.folder / str(int(n)), ignore_errors=True)

    def hand_over(self, note: int) -> str:
        """The recording as a file for an agent, see take_back. Returns what to tell the agent, or "" if there is nothing to give, or it's private."""
        info = next((n for n in self.store.notes() if n["id"] == note), None)
        if not info or info["private"] or not info["parts"]:
            return ""
        return handoff.message(handoff.write(self.folder / str(note), info, self.as_text(note, markdown=True)), info)

    def take_back(self) -> None:
        """Recordings that are private now: the files that agents got of them go."""
        for r in self.store._all("SELECT id FROM notes WHERE private"):
            for f in (self.folder / str(r["id"])).glob("*.md"):
                f.unlink(missing_ok=True)

    def as_text(self, note: int, markdown: bool = False, folder: str = "") -> str:
        info = next((n for n in self.store.notes() if n["id"] == note), None)
        parts = self.store.parts(note)
        if markdown:
            shown = [{**s, "text": "Slide:\n\n" + "\n".join(f"> {line}" for line in s["text"].splitlines())} for s in self.store.slides(note) if s["text"]]
            parts = sorted([*shown, *parts], key=lambda p: p["start"])
        if not markdown or not info:
            return "\n\n".join(p["said"] for p in parts) if any(p["who"] for p in parts) else text.join(p["text"] for p in parts)
        body = "\n\n".join(_line({"said": p["text"], **p}) for p in parts)
        if info["written"]:
            written = sheet.with_pictures(info["written"], self.store.slides(note), folder, info["started"]) if folder else info["written"]
            body = f"## Notes\n\n{written}\n\n## Transcript\n\n{body}"
        return f"# {info['name']}\n\n{info['when']}, {info['length']}\n\n{body}\n"

    def shutdown(self) -> None:
        self.stop()
        self._closing.set()
        self._pages.put((None, [], "", False))
