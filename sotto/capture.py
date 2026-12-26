"""Capture: one key press turns what is playing or happening in a window into a transcript and notes.

It is a long recording (notes.py) with other ears and eyes: the computer's sound instead of only the microphone, and the pictures of one
window. This file decides which window, what kind of thing it is and what to take in, follows the window with the outline, and ends when the
window is closed. Nothing starts without a key press or a click, and nothing about the window is remembered for the next time."""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Property, QObject, QRect, QSocketNotifier, QStandardPaths, QTimer, Signal, Slot
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QFileDialog

from . import audio, locallm, playing
from .calls import OFFER_S, SHORT_S, CallWatch
from .notes import FULL, NO_MB, Notes
from .outline import Outline, real
from .pick import Picker, under
from .system import ours, screen_reader

UNDO_S = 5   # Escape throws it all away for this long
ASK_LATER_S = 6  # what is said as the notes end has to be read first
GONE_S = 4   # calls sometimes move to a new window: wait this long for it before stopping
ASK_FIRST = "The others aren't told. Ask them first: in many places the law requires it."

_DASH = r"\s+[-–—|]\s+"
_BROWSER = re.compile(r"(chrom|firefox|navigator|edge|brave|vivaldi|opera|safari|zen|librewolf|epiphany|arc$)", re.I)
_BROWSER_END = re.compile(_DASH + r"(Google Chrome|Chromium|Mozilla Firefox|Firefox|Microsoft\W* Edge|Brave|Vivaldi|Opera|Safari|Zen Browser|LibreWolf)\b.*$", re.I)
_CALL_APPS = {"zoom": "Zoom", "teams": "Teams", "webex": "Webex", "ciscocollab": "Webex", "slack": "Slack", "facetime": "FaceTime", "skype": "Skype", "discord": "Discord"}
_CALL_PAGES = [("Meet", r"(Google )?Meet(\s*$|\s*[-–—:]\s)|meet\.google\.com"), ("Teams", r".*\bMicrosoft Teams\b"), ("Zoom", r"(.*" + _DASH + r")?Zoom (Meeting|Webinar)\b|Zoom\s*$"),
               ("Webex", r"(Cisco )?Webex\b"), ("Jitsi", r"(.*" + _DASH + r")?Jitsi Meet\b"), ("Slack", r"Huddle\b")]
_VIDEO = re.compile(_DASH + r"(YouTube|Vimeo|Twitch|Panopto|Coursera|Udemy|Netflix)\b", re.I)


def _plain(title: str) -> str:
    """A window's title without the browser's name and the number of messages."""
    return _BROWSER_END.sub("", re.sub(r"^\(\d+\)\s*", "", title)).strip()


def call_app(app: str, title: str) -> str:
    """The name of the call service a window belongs to, or "". A video about Zoom isn't a call."""
    title = _plain(title)
    if _VIDEO.search(title):
        return ""
    if not _BROWSER.search(app):
        name = next((n for k, n in _CALL_APPS.items() if k in re.sub(r"[^a-z]", "", app.lower())), "")
        if name:
            return name
    return next((n for n, page in _CALL_PAGES if re.match(page, title, re.I)), "")


def kind_of(app: str, title: str) -> str:
    """meeting or lecture. Webinars are watched like lectures: nobody hears you there."""
    return "meeting" if call_app(app, title) and not re.search(r"\bwebinar\b", title, re.I) else "lecture"


def in_call(app: str, title: str) -> bool:
    """Is this the window of a call that is going on, rather than the app's home, chat or calendar?"""
    name, title = call_app(app, title), _plain(title)
    if name == "Zoom":
        return bool(re.search(r"\b(meeting|webinar)\b", title, re.I))
    if name == "Teams":
        return not re.match(r"(Chat|Calendar|Activity|Calls|Files|Teams|Apps|OneDrive|Microsoft Teams)\b", title, re.I)
    if name in ("Slack", "Discord"):
        return bool(re.search(r"\bhuddle\b", title, re.I))
    if name == "Meet":
        return bool(re.search(r"Meet\s*[-–—:]\s", title))
    return bool(name)


def label(app: str, title: str, area: str = "") -> str:
    """What to call a window in a short sentence."""
    if area:
        return "This screen" if area == "screen" else "Selection"
    if name := call_app(app, title):
        return name
    title = _VIDEO.sub("", _plain(title)) or app
    return title if len(title) <= 34 else title[:33].rstrip(" -–—,.:") + "…"


def file_name(app: str, title: str, kind: str, when: datetime, area: str = "") -> str:
    name = call_app(app, title)
    title = title or area
    name = f"{name} {'call' if kind == 'meeting' else 'lecture'}" if name else _VIDEO.sub("", _plain(title))
    name = re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]+', " ", name)
    name = " ".join(name.split())[:60].strip(" .") or kind.capitalize()
    return f"{when:%Y-%m-%d %H.%M} {name}.md"


def pick(front: int, windows: list[dict]) -> dict | None:
    """The window that is meant: the one in front. With a call app's home window in front, the call itself. None: better ask."""
    one = next((w for w in windows if w["id"] == front), None)
    if not one:
        return windows[0] if len(windows) == 1 else None
    if call_app(one["app"], one["title"]) and not in_call(one["app"], one["title"]):
        calls = [w for w in windows if w["app"] == one["app"] and in_call(w["app"], w["title"])]
        return calls[0] if calls else one
    return one


def successor(old: dict, windows: list[dict]) -> dict | None:
    """Where a call went when its window closed, as when it goes full screen. Never just any window of the same app: that one wasn't chosen."""
    return next((w for w in windows if w["app"] == old["app"] and (w["title"] == old["title"] or in_call(old["app"], old["title"]) and in_call(w["app"], w["title"]))), None)


def documents() -> str:
    return str(ours(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or Path.home()), "LibreWispr", "Sotto"))


class Capture(QObject):
    changed = Signal()
    opened = Signal()     # the card should be shown
    closed = Signal()     # and hidden
    needModel = Signal()  # download the model that writes notes
    picking_starts = Signal()     # our own window should make way
    picking_ended = Signal(bool)  # True: something was picked
    _calling = Signal(dict)

    def __init__(self, notes: Notes, engine):
        super().__init__()
        self.notes, self.engine, self.config, self.desktop = notes, engine, notes.config, engine.desktop
        self.sees = getattr(self.desktop, "sees_windows", False)
        self.note = 0          # the recording this is, while it runs
        self.last = 0          # and the one before
        self._open = False     # the card is on the screen
        self._windows: list[dict] = []
        self._window: dict = {}
        self._kind, self._folder, self._to = "lecture", "", ""
        self._screen = self._sound = self._voice = True
        self._permission = ""
        self._ears: playing.Mixed | None = None  # the computer's sound
        self._mouth: playing.Mixed | None = None  # the microphone, kept apart: then the transcript can say who is who
        self._everything = False  # the sound of the whole computer, by choice
        self._before = 0          # the window in front when pick mode began
        self._said_voice: bool | None = None  # the microphone switch in pick mode, once touched
        self._said_all: bool | None = None    # and the one for all sound
        self.picker = Picker(self.desktop, lambda w: self._name(w))
        self.picker.chosen.connect(self._picked)
        self.picker.left.connect(self._left)
        self.picker.changed.connect(self.changed)
        self._heard: tuple | None = None  # what is being heard: the window of that app, and whether everything is
        self._gone = 0.0
        self.outline = Outline(self.desktop, self.change)
        self._look = QTimer(self, interval=getattr(self.desktop, "glance", 1000))
        self._look.timeout.connect(self._follow)
        self._moves = self._notifier = None  # X11 says when the window moves
        self._still = 0
        self._undo = QTimer(self, interval=UNDO_S * 1000, singleShot=True)
        self._undo.timeout.connect(lambda: engine.keys.capture_escape(False))
        self._ask_again = QTimer(self, interval=1000)
        self._ask_again.timeout.connect(self._check_permission)
        self._calls = QTimer(self, interval=5000)
        self._calls.timeout.connect(self._look_for_call)
        self._asked: set[int] = set()
        self._over = CallWatch(notes, engine, in_call, self)
        self._began = 0.0
        self.configure = self.config.update  # the app has one that also tells the window
        self._dictated = 0.0
        self._calling.connect(self._offer_call)
        notes.trim = self._without_us
        self.ours = lambda: []  # where the pill and the card are, set by the app
        notes.changed.connect(self._follow)
        notes.stopped.connect(self._ended)
        engine.takeNotes.connect(lambda choose: self.choose() if choose else self.toggle())
        engine.escaped.connect(self._escape)
        self.apply_config()

    # --- what the interface sees ---------------------------------------------------------------------------
    running = Property(bool, lambda s: s.note > 0, notify=changed)
    isOpen = Property(bool, lambda s: s._open, notify=changed)
    canSee = Property(bool, lambda s: s.sees, constant=True)
    canHear = Property(bool, lambda s: playing.available(), constant=True)
    windows = Property(list, lambda s: [{"value": w["id"], "label": label("", "", w["area"]) if w.get("area") else w["title"][:80] or w["app"]} for w in s._windows], notify=changed)
    window = Property(float, lambda s: float(s._window.get("id", 0)), notify=changed)
    kind = Property(str, lambda s: s._kind, notify=changed)
    screen = Property(bool, lambda s: s._screen and s.sees, notify=changed)
    sound = Property(bool, lambda s: s._sound, notify=changed)
    everything = Property(bool, lambda s: s._all(), notify=changed)
    choosesSound = Property(bool, lambda s: s._sound and playing.available() and bool(s._window) and s._window.get("area") != "screen", notify=changed)
    app = Property(str, lambda s: s._app(), notify=changed)
    voice = Property(bool, lambda s: s._voice, notify=changed)
    permission = Property(str, lambda s: s._permission, notify=changed)
    ready = Property(bool, lambda s: bool(s._screen and s.sees or s._sound or s._voice) and bool(s._window or not s.sees) and not s._permission, notify=changed)
    askFirst = Property(str, lambda s: ASK_FIRST if s._kind == "meeting" and "meeting" not in s.config["capture_known"] else "", notify=changed)
    title = Property(str, lambda s: label(s._window.get("app", ""), s._window.get("title", ""), s._window.get("area", "")) if s._window else "", notify=changed)

    def _all(self) -> bool:
        """Whether everything this computer plays is taken in: by choice, for the whole screen, and where no window can be chosen."""
        return self._everything or not self._window or self._window.get("area") == "screen"

    def _app(self) -> str:
        w = self._window
        return (call_app(w["app"], w["title"]) or w["app"].replace("-", " ").capitalize() or "this app") if w else ""

    def _hears(self) -> str:
        """Which sound it is, in words."""
        if not playing.available():
            return "Needs PulseAudio's parecord"
        if self._all():
            return "Everything this computer plays"
        if self._ears and self._ears.playing and not self._ears.playing.alone:
            return "Everything this computer plays, until the app itself is heard"
        return f"Only {self._app()}"
    hears = Property(str, _hears, notify=changed)

    def _folders(self) -> list:
        own, folder = documents(), self._folder
        home = str(Path.home())

        def short(f: str) -> str:
            f = f.replace(home, "~", 1) if f.startswith(home) else f
            return f if len(f) < 46 else "…" + f[-44:]
        return [{"value": f, "label": short(f)} for f in dict.fromkeys((own, folder)) if f] + \
            [{"value": "", "label": "Only in LibreWispr"}, {"value": "?", "label": "Another folder…"}]
    folders = Property(list, _folders, notify=changed)
    folder = Property(str, lambda s: s._folder, notify=changed)
    offersModel = Property(bool, lambda s: s.config["notes_write"] and not s.notes.client.writer and locallm.available(), notify=changed)
    model = Property(str, lambda s: locallm.recommended_for_notes(), constant=True)
    modelSize = Property(str, lambda s: f"{locallm.NOTES_MODELS[locallm.recommended_for_notes()]['mb'] / 1000:.1f} GB", constant=True)

    @Slot(str, "QVariant")
    def set(self, what: str, value) -> None:
        """A choice on the card."""
        if what == "window":
            self._window = next((w for w in self._windows if w["id"] == int(value)), {})
            self._guess()
        elif what == "kind":
            self._kind = str(value)
            self._recall()
        elif what == "folder":
            if value == "?":
                value = QFileDialog.getExistingDirectory(None, "Choose where to write your notes", self._folder or str(Path.home())) or self._folder
            self._folder, self._to = str(value), ""
        elif what in ("screen", "sound", "voice", "everything"):
            setattr(self, f"_{what}", bool(value))
        self.changed.emit()

    def _guess(self) -> None:
        if self._window and not self.note:
            self._kind = kind_of(self._window["app"], self._window["title"])
            self._recall()

    def _recall(self) -> None:
        """The switches as they were the last time for this kind."""
        if not self.note:
            c = self.config["capture"].get(self._kind, {})
            self._screen, self._sound, self._voice = c.get("screen", True), c.get("sound", True) and playing.available(), c.get("voice", self._kind == "meeting")
            self._everything = c.get("everything", False)

    @Slot(result=str)
    def sentence(self) -> str:
        """To paste into the chat of a call."""
        c = self.notes.client
        here = self.config["stt_source"] == "builtin" and c.writer in ("", "builtin") and (not self.config["cleanup"] or self.config["llm_source"] == "builtin")
        return "Is it all right with everyone if I take notes with an app that writes down what we say?" + (" It runs on my own computer, and no sound is kept." if here and not self.config["keep_audio"] else "")

    # --- picking --------------------------------------------------------------------------------------------
    picking = Property(bool, lambda s: s.picker.is_open, notify=changed)
    area = Property(str, lambda s: s.picker.mode, notify=changed)

    def _would_hear(self) -> bool:
        """The microphone switch in pick mode: on for calls, until it is touched."""
        if self._said_voice is not None:
            return self._said_voice
        kind = self._kind_of(self.picker.hot)
        return self.config["capture"].get(kind, {}).get("voice", kind == "meeting")
    pickVoice = Property(bool, _would_hear, notify=changed)

    def _would_hear_all(self) -> bool:
        """The switch for all sound in pick mode: as it was the last time for this kind, until it is touched."""
        return self._said_all if self._said_all is not None else self.config["capture"].get(self._kind_of(self.picker.hot), {}).get("everything", False)
    pickAll = Property(bool, lambda s: s._would_hear_all() or s.picker.mode == "screen", notify=changed)

    def _kind_of(self, w: dict) -> str:
        """For a part of the screen: a call, if one can be seen there."""
        if w.get("area") == "screen":
            w = next((x for x in self.picker.windows if in_call(x["app"], x["title"]) and under(x["rect"][0] + x["rect"][2] / 2, x["rect"][1] + x["rect"][3] / 2, [w])), {})
        elif w.get("area"):
            w = self._below(w)
        return kind_of(w["app"], w["title"]) if w else "lecture"

    def _below(self, area: dict) -> dict:
        """The window under the middle of a selection: its app is the one to listen to."""
        x, y, wide, high = area["rect"]
        return under(x + wide / 2, y + high / 2, self.picker.windows) or {}

    def _name(self, w: dict) -> str:
        """For the label in pick mode: the window's own name, which tells two of one app apart."""
        title = _plain(w.get("title", "")) or w.get("app", "")
        return "This screen" if w.get("area") else title if len(title) <= 60 else title[:59].rstrip() + "…"

    @Slot()
    def choose(self, among: list[int] | None = None) -> None:
        """Pick mode. Where windows can't be seen, or for somebody who has the screen read to them, the card with its list."""
        if self.note:
            return self.notes.stop()
        if self.notes.active or self._open:
            return self.toggle()
        if self.picker.is_open:
            return self.picker.leave()
        if not self.sees or screen_reader() or playing.permission():
            self.begin(among=among or [-1])
            return
        self._said_voice = self._said_all = None
        self.picking_starts.emit()
        QTimer.singleShot(60, lambda: self._pick(among))  # time for a menu or our own window to go away

    def _pick(self, among: list[int] | None) -> None:
        windows = [{**w, "rect": p["rect"]} for w in self.desktop.windows() if (not among or w["id"] in among) and (p := self.desktop.place(w["id"])) and p["shown"]]
        self._before = (self.desktop.focused() or {}).get("window", 0)
        self.engine.keys.capture_escape(True)
        self.picker.open(windows)
        self.changed.emit()

    def _left(self) -> None:
        self.engine.keys.capture_escape(False)
        self.picking_ended.emit(False)
        self._give_back(self._before)

    def _give_back(self, pid: int) -> None:
        """macOS leaves the keyboard with LibreWispr after it had it."""
        if pid and hasattr(self.desktop, "back_to"):
            QTimer.singleShot(50, lambda: self.desktop.back_to(pid))

    def _picked(self, w: dict) -> None:
        self.engine.keys.capture_escape(False)
        kind = self._kind_of(w)
        voice, everything = self._would_hear(), self._would_hear_all()
        if w.get("area"):
            below = self._below(w) if w["area"] == "selection" else {}
            w = {"id": 0, "app": below.get("app", ""), "title": below.get("title", ""), "pid": below.get("pid", 0), "sound": below.get("id", 0), **w}
        self.picking_ended.emit(True)
        self.begin(target=w, kind=kind, voice=voice, everything=everything)
        if not self._open:
            self._give_back(w.get("pid", 0) or self._before)

    @Slot(str)
    def setArea(self, mode: str) -> None:
        self.picker.choose_mode(mode)

    @Slot(bool)
    def setPickVoice(self, on: bool) -> None:
        self._said_voice = on
        self.changed.emit()

    @Slot(bool)
    def setPickAll(self, on: bool) -> None:
        self._said_all = on
        self.changed.emit()

    # --- starting ------------------------------------------------------------------------------------------
    @Slot()
    def toggle(self) -> None:
        """The move, the pill's button, the tray: start with the window in front, or end it."""
        if self.note:
            self.notes.stop()
        elif self.notes.active:
            self.engine.tell(f"Already recording. {self.engine.hotkeyLabel} + Space stops it")
        elif self._open:
            self.close()
        elif self.picker.is_open:
            self.picker.leave()
        elif self.sees and not pick(self.desktop.front(), self.desktop.windows()) and not playing.permission():
            self.choose()  # the desktop or LibreWispr itself is in front
        else:
            self.begin()

    def begin(self, window: int = 0, kind: str = "", to: str = "", among: list[int] | None = None, clear: bool = False, target: dict | None = None, voice: bool | None = None, everything: bool | None = None) -> str:
        """Start at once, or show the card when there is something to ask. `clear`: which window is meant is beyond doubt. Returns what happened."""
        self._windows = self.desktop.windows() if self.sees else []
        if among and among != [-1]:
            self._windows = [w for w in self._windows if w["id"] in among]
        front = 0 if among else window or (self.desktop.front() if self.sees else 0)
        self._window, self._to = target or pick(front, self._windows) or {}, to
        if self._window.get("area"):
            self._windows = [self._window, *self._windows]
        self._kind = kind or (kind_of(self._window["app"], self._window["title"]) if self._window else self.config["notes_kind"] if self.config["notes_kind"] == "meeting" else "lecture")
        self._folder = documents() if self.config["capture_folder"] == "auto" else self.config["capture_folder"]
        self._recall()
        if voice is not None:
            self._voice = voice
        if everything is not None:
            self._everything = everything
        self._permission = playing.permission()
        self.changed.emit()
        if not self.ready or self._kind not in self.config["capture_known"] and not clear:
            self._show_card()
            return "Choose on the card that just opened"
        first = self.askFirst
        return self.go() + (f"\n{first}" if first else "")

    def _show_card(self) -> None:
        self._open = True
        if self._permission:
            self._ask_again.start()
        self.changed.emit()
        self.opened.emit()

    @Slot()
    def change(self) -> None:
        """The same card during a capture."""
        if self.note:
            self._windows = [*([self._window] if self._window.get("area") else []), *(self.desktop.windows() if self.sees else [])]
            self._show_card()

    @Slot()
    def close(self) -> None:
        self._open = False
        self._ask_again.stop()
        self.changed.emit()
        self.closed.emit()

    @Slot()
    def allow(self) -> None:
        playing.ask_permission()

    def _check_permission(self) -> None:
        if (now := playing.permission()) != self._permission:
            self._permission = now
            self.changed.emit()

    def _remember(self) -> None:
        now = {"screen": self._screen, "sound": self._sound or not playing.available(), "voice": self._voice, "everything": self._everything}
        self.config.update({"capture": {**self.config["capture"], self._kind: now}, "capture_folder": "auto" if self._folder == documents() else self._folder,
                            "capture_known": sorted({*self.config["capture_known"], self._kind})})

    def _hear(self, computer: bool = True, voice: bool = True) -> None:
        """Point the ears at what is chosen."""
        if computer:
            w, one = self._window, bool(self._window) and not self._all()
            self._heard = w.get("id"), self._all()
            self._ears.hear_computer((playing.Playing(w.get("pid", 0), w.get("app", ""), w.get("sound", w.get("id", 0))) if one else playing.Playing()) if self._sound else None)
        if voice:
            self._mouth.hear_mic(audio.Later(lambda: audio.open_source(self.config["mic"], self.config["mic_command"])) if self._voice else None)

    @Slot(result=str)
    def go(self) -> str:
        """Start with what is on the card, or change the capture that is running to it."""
        if not self.ready:
            return ""
        self.close()
        if self.note:
            return self._switch()
        if self.notes.room() < NO_MB:  # before anything listens
            self.engine.tell(FULL)
            return FULL
        self._remember()
        to = self._to or (self._new_file() if self._folder else "")
        self._ears, self._mouth = playing.Mixed(), playing.Mixed(lambda why: self.notes.failed.emit(f"{why}. The rest goes on"), self._dictating)
        self._hear()
        self.notes.start(to, self._kind, self._ears, self._mouth)
        if not self.notes.active:
            self._ears.stop()
            self._mouth.stop()
            return "It couldn't start"
        self.notes.set_voices(self._sound and self._voice, self._kind == "meeting")
        self.note, self._gone, self._began = self.notes.current, 0.0, time.monotonic()
        self._watch_call()
        if self._screen and self.sees:
            self.notes.watch(self._window)
        self.engine.keys.capture_escape(True)
        self._undo.start()
        self._look.start()
        self._follow()
        self.changed.emit()
        w = self._window
        known = "this screen" if w.get("area") == "screen" else "the selection" if w.get("area") else w and call_app(w["app"], w["title"])
        said = f"Taking notes of {known or f'“{self.title}”'}" if w else "Taking notes. Wayland only lets LibreWispr hear, not see"
        if self.offersModel:
            self.engine.offer(said, "Download", self.needModel.emit, f"To write notes, LibreWispr needs a model once: {self.modelSize}.")
        else:
            self.engine.tell(said, " ".join(["Esc in the next 5 seconds throws it away.", *filter(None, [self.notes.low()])]))
        info = self.notes.store.note(self.note)
        return said + (f", into {info['file']}" if info["file"] else "")

    def _new_file(self) -> str:
        w = self._window
        path = Path(self._folder) / file_name(w.get("app", ""), w.get("title", ""), self._kind, datetime.now(), w.get("area", "").capitalize())
        return str(next(p for n in range(1, 1000) if not (p := path.with_name(f"{path.stem} {n}.md") if n > 1 else path).exists()))

    def _switch(self) -> str:
        """The card was changed while it runs."""
        now, was = self._window, self.notes.window or {}
        self._remember()
        if self._screen and self.sees and now.get("id") != was.get("id"):
            self.notes.watch(now)
        elif not self._screen:
            self.notes.watchWindow(0)
        self._hear(computer=bool(self._ears.playing) != self._sound or self._heard != (now.get("id"), self._all()), voice=bool(self._mouth.mic) != self._voice)
        self.notes.set_kind(self.note, self._kind)
        self.notes.set_voices(self._sound and self._voice, self._kind == "meeting")
        self._gone = 0.0
        self._watch_call()
        self._follow()
        self.changed.emit()
        return "Changed"

    def _watch_call(self) -> None:
        w = self._window
        if self.sees and w and not w.get("area") and in_call(w["app"], w["title"]):
            self._over.begin(lambda: self._window.get("id", 0))
        else:
            self._over.stop()

    def _dictating(self) -> bool:
        """What is dictated during a call isn't said to the others, so it isn't in the notes either. The last syllable comes a moment after the key."""
        now = time.monotonic()
        if self.engine.recorder:
            self._dictated = now
        return now - self._dictated < 0.4

    def _escape(self) -> None:
        """Escape leaves pick mode. In the first seconds of a capture, it's as if it had never been started."""
        if self.picker.is_open:
            QTimer.singleShot(40, self.picker.escape)
            return
        if not self.note or not self._undo.isActive():
            return
        note, info = self.note, self.notes.store.note(self.note)
        self.notes.delete(note)
        if info and info["file"]:
            self.notes.unfile(info)
        self.engine.tell("Thrown away. Nothing was kept")

    def _ended(self) -> None:
        if self.note:
            self.last, self.note = self.note, 0
            if self._over.running and time.monotonic() - self._began >= SHORT_S and not self.config["offer_calls"] and not self.config["calls_asked"]:
                QTimer.singleShot(ASK_LATER_S * 1000, self._ask_for_every_call)
            self._over.stop()
            self._ears = self._mouth = None
            self._window = {}
            self._undo.stop()
            self.engine.keys.capture_escape(False)
            self.close() if self._open else self.changed.emit()
        self._follow()

    # --- following the window --------------------------------------------------------------------------------
    def _follow(self) -> None:
        """Keep the outline around the window that is being looked at, and only then."""
        looked_at = self.notes.window
        window = looked_at or (self._window if self.note else {})
        if not window or not self.sees or not self.notes.active:
            self._look.stop()
            self._watch_moves(0)
            return self.outline.hide()
        if not self._look.isActive():
            self._look.start(self.desktop.glance)
        place = {"rect": window["rect"], "shown": True} if window.get("area") else self.desktop.place(window["id"])
        if place is None:
            self.outline.hide()
            return self._closed(window)
        self._gone = 0.0
        self._watch_moves(0 if window.get("area") else window["id"])
        if looked_at and place["shown"]:
            paused, before = self.notes.paused, self.outline.frame
            p = self._ears and self._ears.playing
            all_ = p and not p.alone and self.note and self.notes.seconds > 8  # by then it's known whether the app can be heard by itself
            self.outline.show(place["rect"], f"{'Paused' if paused else 'LibreWispr is taking notes'}  {self.notes.elapsed}{'  all sound' if all_ else ''}", paused)
            if not self._moves:  # look often while it is being moved, and rarely when it isn't
                self._still = 0 if before != self.outline.frame else self._still + 1
                pace = 16 if self._still < 40 else self.desktop.glance
                if self._look.interval() != pace:
                    self._look.setInterval(pace)
            elif self.sender() is self._look and not self.desktop.composited():
                self.outline.lift()
        else:
            self.outline.hide()

    def _without_us(self, picture: QImage) -> QImage:
        """Pictures of a window don't have the outline in them. Pictures of the screen do, and those of windows on a desktop without a
        compositor: there, our own windows are painted over with what is beside them."""
        w = self.notes.window
        if not w.get("area") and self.desktop.composited():
            return picture
        place = {"rect": w["rect"]} if w.get("area") else self.desktop.place(w["id"])
        if not place:
            return picture
        x, y, wide, high = place["rect"]
        if not w.get("area"):  # the picture is only the inside of a window, below its title bar
            x, y = x + (wide - picture.width()) // 2, y + high - picture.height() - (wide - picture.width()) // 2
        k = picture.width() / wide if w.get("area") else 1
        out = QImage(picture)
        p = QPainter(out)
        for r in [*(real(o) for o in self.outline.windows if o.isVisible()), *self.ours()]:
            r = QRect(round((r.x() - x) * k), round((r.y() - y) * k), round(r.width() * k), round(r.height() * k)) & out.rect()
            if r.isEmpty():
                continue
            if r.width() >= r.height():  # each column goes on from the pixel above or below
                line = r.y() - 1 if r.y() > 0 else min(r.bottom() + 1, out.height() - 1)
                p.drawImage(r, picture, QRect(r.x(), line, r.width(), 1))
            else:
                line = r.right() + 1 if r.right() + 1 < out.width() else r.x() - 1
                p.drawImage(r, picture, QRect(max(0, line), r.y(), 1, r.height()))
        p.end()
        return out

    def _watch_moves(self, window: int) -> None:
        if self._moves and self._moves[0] == window or not window and not self._moves:
            return
        if self._moves:
            self._notifier.setEnabled(False)
            self._notifier.deleteLater()
            self._moves[1].close()
            self._moves = self._notifier = None
        if window and hasattr(self.desktop, "moves"):
            moves = self.desktop.moves(window)
            self._moves, self._notifier = (window, moves), QSocketNotifier(moves.fileno(), QSocketNotifier.Type.Read, self)
            self._notifier.activated.connect(self._moved)

    def _moved(self, *_) -> None:
        if self._moves:
            self._moves[1].read()
            self._follow()

    def _closed(self, window: dict) -> None:
        self._watch_moves(0)
        self._look.setInterval(500)
        if after := successor(window, self.desktop.windows()):
            if self.notes.window:
                self.notes.watchWindow(after["id"])
            if self.note:
                self._window = after
                self._hear(voice=False)
            self._gone = 0.0
            return
        self._gone = self._gone or time.monotonic()
        if not self.note:
            self.notes.watchWindow(0)  # an ordinary recording goes on without the slides
        elif time.monotonic() - self._gone >= GONE_S:
            self.notes.stop()
            self.engine.tell("The window was closed, so the notes end here")

    # --- a call has started ------------------------------------------------------------------------------------
    def apply_config(self) -> None:
        on = self.config["offer_calls"] and self.sees
        self._calls.start() if on else self._calls.stop()

    def _look_for_call(self) -> None:
        calls = {w["id"]: w for w in self.desktop.windows() if in_call(w["app"], w["title"])}
        self._asked &= set(calls)
        if (new := [w for i, w in calls.items() if i not in self._asked]) and not self.notes.active and not self._open and not self.engine.recorder:
            threading.Thread(target=lambda: self._calling.emit(new[0]) if playing.mic_in_use() else None, daemon=True).start()

    def _offer_call(self, window: dict) -> None:
        if window["id"] not in self._asked and not self.notes.active and not self.engine.recorder:
            self._asked.add(window["id"])  # once for each call
            self.engine.offer("Take notes of this call?", "Take notes", lambda: self.begin(window["id"]), "The others aren't told. Ask them first.", OFFER_S)

    def _ask_for_every_call(self) -> None:
        """Once, after the first call with notes. Nobody would look for it in Settings."""
        if self.engine.recorder or self.notes.active or self._open:
            return
        self.configure({"calls_asked": True})
        self.engine.offer("Offer this for every call?", "Yes", self._offer_every_call, "LibreWispr then looks at the titles of your windows for a call. It never starts by itself.", OFFER_S)

    def _offer_every_call(self) -> None:
        self.configure({"offer_calls": True})
        self.apply_config()

    def shutdown(self) -> None:
        self._calls.stop()
        self._over.stop()
        self._look.stop()
        self._watch_moves(0)
        self.picker.leave()
        self.outline.close()
