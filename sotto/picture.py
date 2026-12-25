"""A screenshot that was just taken goes along with what you say to a coding agent: first the picture, then the words.

Someone takes a screenshot, turns to the agent and says what is wrong in it. The words go in through the clipboard, where the picture is waiting. So
the picture is pasted first, with the keys that the agent itself has for it, and the words follow once it has been fetched.

Nothing else may ever get it by accident. So this only happens in a terminal in which an agent that takes pictures is in front, for a picture that was
copied in the last three minutes, once, and not if it has been pasted by hand. In a shell, the same keys would do something else. Whoever wrote the
words sees the picture above them, and nothing is sent. Afterwards it's back on the clipboard. Only for those who switch it on, with `config["picture_along"]`.
For everybody else the picture stays on the clipboard, and they paste it where they want it."""
from __future__ import annotations

import hashlib
import re
import threading
import time

from PySide6.QtCore import QMimeData, QTimer
from PySide6.QtGui import QGuiApplication, QImage

from . import route
from .system import LINUX, MAC, WINDOWS

FRESH_S = 180        # how old a picture may be when somebody begins to talk
FIND_S = 0.6         # how long looking for the agent may take
FETCH_S = 5.0        # how long the agent may take to come for the picture. The first time can be slow, and words that overtake the keys for it got lost in Claude Code
AFTER_MS = 40        # and how long after that before the words follow
SLOW_S = 0.8         # if it took longer than this, it's busy, and gets more time for the rest as well

TAKES = {"claude", "grok"} if WINDOWS else {"claude", "codex", "gemini", "grok", "opencode", "pi"}  # agents that take a picture from the clipboard with the keys in paste_picture
_SPACE = {"claude", "opencode"}  # those that put a space after it themselves. Pi, for one, writes the name of a file and nothing after it
_AROUND = {"tmux: client", "tmux", "herdr"}  # what these show runs elsewhere
_BUSY = re.compile(r"(?:^|\u2014 )[\u2733\u2800-\u28ff] ")  # Claude Code begins its title with a star, or with dots that move. Apple's Terminal puts the folder and a dash before it


def agent(desktop, target: dict) -> str:
    """The agent that takes pictures and is in front in this window, or "". It may take a moment, so not for the main thread."""
    kinds = set()
    for programs in desktop.in_front(target):
        around = next(((n.partition(":")[0], p) for p, n in programs.items() if n in _AROUND), None)
        kinds.add(route.in_front(*around) if around else next((kind for n in programs.values() if (kind := route.kind_of(n)) in route.KINDS), ""))
    if len(kinds) > 1 and "claude" in kinds and _BUSY.search(target.get("title", "")):
        return "claude"
    return kind if len(kinds) == 1 and (kind := kinds.pop()) in TAKES else ""  # with a shell beside it, it isn't sure which one is in front


def kind_of(data: QMimeData | None) -> str:
    """In which form there is a picture, if that is all there is: text from a spreadsheet comes with a picture of itself."""
    if data is None or data.hasText() or data.hasUrls():
        return ""
    return next((f for f in data.formats() if f.startswith("image/") and "svg" not in f), "") if LINUX else IMAGE if data.hasImage() else ""


IMAGE = "application/x-qt-image"  # Qt's own name for a picture in whatever form the system has


class Handed(QMimeData):
    """The picture, put on the clipboard once more by us, so that we know when somebody has fetched it."""

    def __init__(self, saved: QMimeData, passing: str):
        super().__init__()
        self.asked = self.served = 0.0
        self.serial = 0
        for f in saved.formats():
            if f != IMAGE:
                self.setData(f, saved.data(f))
        if not LINUX:
            self.setImageData(saved.imageData())
        self.setData(passing, b"secret")

    def formats(self):
        self.asked = time.monotonic()
        return super().formats()

    def retrieveData(self, mime, type_):
        if mime.startswith("image/") or mime == IMAGE:
            self.served = time.monotonic()
        return super().retrieveData(mime, type_)


class Picture:
    """Knows whether there is a new picture on the clipboard, and hands it over. Belongs to the engine."""

    def __init__(self, engine):
        self.engine = engine
        self._at = 0.0        # when something was last copied that hasn't been pasted since
        self._gone = b""      # the last picture that was pasted, as a fingerprint
        self.took = 0.0       # how long the last one took to be fetched
        self._by_hand = None  # what was on the clipboard when somebody pasted it
        self._serial = 0
        if MAC and self.possible:  # there, Qt only notices once its own window is in front
            self._look = QTimer(engine, interval=1000)
            self._look.timeout.connect(self._changed)
            self._look.start()
            self.ours()
        else:
            QGuiApplication.clipboard().dataChanged.connect(self.copied)

    @property
    def possible(self) -> bool:
        return hasattr(self.engine.desktop, "paste_picture")

    def ours(self) -> None:
        """What the user had copied was put back, so it isn't new."""
        self._serial = self.engine.desktop.clipboard_serial() if MAC and self.possible else 0

    def _changed(self) -> None:
        if not self.engine.working and not self.engine.holding and self.engine.desktop.clipboard_serial() != self._serial:
            self.ours()
            self.copied()

    def copied(self) -> None:
        if self.possible and self.engine.config["picture_along"] and (MAC or not QGuiApplication.clipboard().ownsClipboard()):
            self._at = time.monotonic()
            self.engine.keys.watch_paste = True  # only now is it of interest whether somebody pastes

    def pasted(self) -> None:
        """By hand, so it's where it was meant to go. Clipboard managers may offer the same picture again later, so remember which one it was."""
        if self._at and LINUX:
            self._by_hand = self.engine.look_at_clipboard()
        elif self._at:
            QTimer.singleShot(1500, self._remember)  # not now: whoever pastes needs the clipboard for itself
        self._forget()

    def _remember(self) -> None:
        """Which picture was pasted by hand, unless something else has been copied since."""
        if not self._at and (kind := kind_of(data := QGuiApplication.clipboard().mimeData())):
            self._gone = self._mark(data, kind)

    def _forget(self) -> None:
        self._at = 0.0
        self.engine.keys.watch_paste = False

    def waiting(self) -> bool:
        """Could there be a new picture for what was said just now?"""
        if self._at and (self.engine.began - self._at > FRESH_S or not self.engine.config["picture_along"]):
            self._forget()
        return bool(self._at)

    def _known(self, mark: bytes) -> bool:
        if (by_hand := self._by_hand) and not by_hand.is_alive():
            self._by_hand = None
            if kind := kind_of(data := by_hand.data()):
                self._gone = self._mark(data, kind)
        return bool(mark) and mark == self._gone

    @staticmethod
    def _mark(data: QMimeData, kind: str) -> bytes:
        if kind != IMAGE:
            return hashlib.blake2b(bytes(data.data(kind)), digest_size=16).digest()
        found = data.imageData()
        if not isinstance(found, QImage) or found.isNull():  # another program has the clipboard just now
            return b""
        image = found.convertToFormat(QImage.Format.Format_RGB32)  # it has to stay in a variable: its bits are only there for as long as it is
        return hashlib.blake2b(bytes(image.constBits()), digest_size=16).digest()

    def first(self, saved: QMimeData | None, target: dict, words: str, then) -> None:
        """Paste the picture, if there is one and the agent in front takes it. Either way, then(whether it did, the words as they have to follow)."""
        if not (kind := kind_of(saved)):
            return then(False, words)
        if self._known(mark := self._mark(saved, kind)):
            self._forget()
            return then(False, words)
        found: list[str] = []
        threading.Thread(target=lambda: found.append(_quietly(self.engine.desktop, target)), name="sotto-picture", daemon=True).start()
        since = time.monotonic()

        def look() -> None:
            if not found and time.monotonic() - since < FIND_S:
                return QTimer.singleShot(4, look)
            if not found or not found[0]:  # it stays new, for when an agent is in front
                return then(False, words)
            self._gone = mark
            self._forget()
            return self._hand_over(saved, target, words, "" if found[0] in _SPACE else " ", then)
        look()

    def _hand_over(self, saved: QMimeData, target: dict, words: str, gap: str, then) -> None:
        e, since = self.engine, time.monotonic()
        mine = e.own(Handed(saved, e.PASSING))

        def settle() -> None:
            if e.settling(mine, since) or e.in_the_way(target) and time.monotonic() - since < 1.5:
                return QTimer.singleShot(10, settle)
            if not e.in_front(target):  # the words will say so
                return then(False, words)
            e.keys.ignore_for(0.25)
            e.desktop.paste_picture(target, words.startswith(" "))  # the space that keeps it apart from what was said before
            pressed = time.monotonic()

            def fetched() -> None:
                if mine.served > pressed:
                    self.took = mine.served - pressed
                    return QTimer.singleShot(AFTER_MS if self.took < SLOW_S else 600, lambda: then(True, gap + words.lstrip(" ")))
                if time.monotonic() - pressed > FETCH_S:
                    return then(False, words.lstrip(" "))
                return QTimer.singleShot(5, fetched)
            return fetched()
        settle()


def _quietly(desktop, target: dict) -> str:
    try:
        return agent(desktop, target)
    except Exception:  # only ever a bonus: the words must arrive
        return ""
