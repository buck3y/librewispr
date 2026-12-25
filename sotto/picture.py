"""A screenshot that was just taken goes along with what you say to a coding agent: first the picture, then the words.

Someone takes a screenshot, turns to the agent and says what is wrong in it. The words go in through the clipboard, where the picture is waiting. So
the picture is pasted first, with the keys that the agent itself has for it, and the words follow once it has been fetched.

Nothing else may ever get it by accident. So this only happens in a terminal in which an agent that takes pictures is in front, for a picture that was
copied in the last three minutes, once, and not if it has been pasted by hand. In a shell, the same keys would do something else. Whoever wrote the
words sees the picture above them, and nothing is sent. Afterwards it's back on the clipboard. `config["picture_first"]` switches it off."""
from __future__ import annotations

import hashlib
import threading
import time

from PySide6.QtCore import QMimeData, QTimer
from PySide6.QtGui import QGuiApplication

from . import project, route

FRESH_S = 180        # how old a picture may be when somebody begins to talk
FIND_S = 0.6         # how long looking for the agent may take
FETCH_S = 1.2        # how long the agent may take to come for the picture. It starts a program for that
AFTER_MS = 40        # and how long after that before the words follow

TAKES = {"claude", "codex", "gemini", "grok", "opencode", "pi"}  # agents that take a picture from the clipboard with Ctrl+V
_AROUND = {"tmux: client", "herdr"}  # what these show runs elsewhere


def agent(pid: int) -> str:
    """The agent that takes pictures and is in front in this terminal, or "". It may take a moment, so not for the main thread."""
    kinds = set()
    for programs in project.in_front(pid):
        around = next(((n.partition(":")[0], p) for p, n in programs.items() if n in _AROUND), None)
        kinds.add(route.in_front(*around) if around else next((kind for n in programs.values() if (kind := route.kind_of(n)) in route.KINDS), ""))
    return kind if len(kinds) == 1 and (kind := kinds.pop()) in TAKES else ""  # with a shell beside it, it isn't sure which one is in front


def kind_of(data: QMimeData | None) -> str:
    """In which form there is a picture, if that is all there is: text from a spreadsheet comes with a picture of itself."""
    if data is None or data.hasText() or data.hasUrls():
        return ""
    return next((f for f in data.formats() if f.startswith("image/") and "svg" not in f), "")


class Handed(QMimeData):
    """The picture, put on the clipboard once more by us, so that we know when somebody has fetched it."""

    def __init__(self, saved: QMimeData, passing: str):
        super().__init__()
        self.asked = self.served = 0.0
        self.serial = 0
        for f in saved.formats():
            self.setData(f, saved.data(f))
        self.setData(passing, b"secret")

    def formats(self):
        self.asked = time.monotonic()
        return super().formats()

    def retrieveData(self, mime, type_):
        if mime.startswith("image/"):
            self.served = time.monotonic()
        return super().retrieveData(mime, type_)


class Picture:
    """Knows whether there is a new picture on the clipboard, and hands it over. Belongs to the engine."""

    def __init__(self, engine):
        self.engine = engine
        self._at = 0.0        # when something was last copied that hasn't been pasted since
        self._gone = b""      # the last picture that was pasted, as a fingerprint
        self._by_hand = None  # what was on the clipboard when somebody pasted it
        QGuiApplication.clipboard().dataChanged.connect(self.copied)

    @property
    def possible(self) -> bool:
        return hasattr(self.engine.desktop, "paste_picture")

    def copied(self) -> None:
        if self.possible and self.engine.config["picture_first"] and not QGuiApplication.clipboard().ownsClipboard():
            self._at = time.monotonic()
            self.engine.keys.watch_paste = True  # only now is it of interest whether somebody pastes

    def pasted(self) -> None:
        """By hand, so it's where it was meant to go. Clipboard managers may offer the same picture again later, so remember which one it was."""
        if self._at:
            self._by_hand = self.engine.look_at_clipboard()
        self._forget()

    def _forget(self) -> None:
        self._at = 0.0
        self.engine.keys.watch_paste = False

    def waiting(self) -> bool:
        """Could there be a new picture for what was said just now?"""
        if self._at and self.engine.began - self._at > FRESH_S:
            self._forget()
        return bool(self._at and self.engine.config["picture_first"])

    def _known(self, mark: bytes) -> bool:
        if (by_hand := self._by_hand) and not by_hand.is_alive():
            self._by_hand = None
            if kind := kind_of(data := by_hand.data()):
                self._gone = self._mark(data, kind)
        return mark == self._gone

    @staticmethod
    def _mark(data: QMimeData, kind: str) -> bytes:
        return hashlib.blake2b(bytes(data.data(kind)), digest_size=16).digest()

    def first(self, saved: QMimeData | None, target: dict, then) -> None:
        """Paste the picture, if there is one and the agent in front takes it. Either way, then(whether it did)."""
        if not (kind := kind_of(saved)) or not target.get("terminal") or not target.get("pid"):
            return then(False)
        if self._known(mark := self._mark(saved, kind)):
            self._forget()
            return then(False)
        found: list[str] = []
        threading.Thread(target=lambda: found.append(_quietly(target["pid"])), name="sotto-picture", daemon=True).start()
        since = time.monotonic()

        def look() -> None:
            if not found and time.monotonic() - since < FIND_S:
                return QTimer.singleShot(4, look)
            if not found or not found[0]:  # it stays new, for when an agent is in front
                return then(False)
            self._gone = mark
            self._forget()
            return self._hand_over(saved, target, then)
        look()

    def _hand_over(self, saved: QMimeData, target: dict, then) -> None:
        e, board, since = self.engine, QGuiApplication.clipboard(), time.monotonic()
        mine = e.own(Handed(saved, e.PASSING))
        board.setMimeData(mine)

        def settle() -> None:
            if not e.settled(mine, since):
                return QTimer.singleShot(10, settle)
            e.keys.ignore_for(0.25)
            e.desktop.paste_picture(target)
            pressed = time.monotonic()

            def fetched() -> None:
                if mine.served > pressed:
                    return QTimer.singleShot(AFTER_MS, lambda: then(True))
                if time.monotonic() - pressed > FETCH_S:
                    return then(False)
                return QTimer.singleShot(5, fetched)
            return fetched()
        settle()


def _quietly(pid: int) -> str:
    try:
        return agent(pid)
    except Exception:  # only ever a bonus: the words must arrive
        return ""
