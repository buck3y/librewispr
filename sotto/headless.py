"""Sotto without a window: `sotto-engine`, for people who live in the terminal. Nothing is ever drawn on the screen. The mark in their coding agents shows
what's going on, and when an agent needs them while they are somewhere else, their system's own notification says so.

`sotto` (the CLI) starts and stops it. It ends by itself when no agent is open and nobody has used it for a while, unless it was started with --stay."""
from __future__ import annotations

import sys
import time

from . import project
from .config import CACHE_DIR
from .core import Core
from .system import LINUX

REST_S = 30 * 60


class Headless(Core):
    def __init__(self, qt, stay: bool = False):
        super().__init__(qt)
        from .notify import Notifier
        self.stay, self._last = stay, time.monotonic()
        self.notifier = Notifier(self)
        self.notifier.shown.connect(self._told)
        self.cards.strict = True
        self.engine.buttons_shown = False
        self.engine.unready.connect(lambda: self.engine.tell("There is no speech model yet. Run: sotto setup"))
        self.engine.tryAgain.connect(self.door.try_and_paste)
        self.notes.written.connect(lambda note: self.engine.tell("Your notes are ready"))
        self.cards.changed.connect(self._news)
        self._announced: dict[tuple, object] = {}  # what a notification is up for
        for used in (self.door.used, self.engine.changed, self.notes.changed):
            used.connect(self._used)
        self._minute.timeout.connect(self._rest)
        self.attach(self)
        self.engine.delivered.connect(self.dataChanged)
        self.notes.dataChanged.connect(self.dataChanged)
        self.configChanged.connect(self.notes.changed)
        self.configChanged.connect(self.capture.apply_config)
        self.capture.changed.connect(self._capturing)
        self._captures = 0
        self.prune()
        self.open()

    def _capturing(self) -> None:
        """Nothing on the screen shows that a window is being taken down, so this says when it begins and when it ends."""
        now, before = self.capture.note, self._captures
        if now != before:
            self._captures = now
            if now:
                self.notifier.show("capture", self.capture.said, "\n".join(filter(None, [self.capture.others, "Escape in the next 5 seconds throws it away. To end it: sotto capture --stop"])), True)
            else:
                self.notifier.close("capture")

    def _used(self) -> None:
        self._last = time.monotonic()

    def _rest(self) -> None:
        busy = self.engine.recorder or self.engine.pending or self.notes.active or self.notes.waiting or self.cards.waiting()
        if not self.stay and not busy and time.monotonic() - self._last > REST_S and not project.live():
            self.qt.quit()

    # --- agents that need the user ----------------------------------------------------------------------------------
    def _news(self) -> None:
        now = {(id(c), len(c.answers)): c for c in self.cards.all()}  # an agent can ask several things at once, and the next question is a new one
        for gone in [k for k in self._announced if k not in now]:
            del self._announced[gone]
            self.notifier.close(gone)
        for key, card in now.items():
            if key not in self._announced:
                self._announced[key] = card
                self._announce(key, card)

    def _announce(self, key: tuple, card) -> None:
        window = self.engine.desktop.focused() or {}
        if card.terminal and window.get("terminal") and project.agent_in_front(window.get("pid", 0), card.terminal):  # they are looking at it
            card.told = not card.hides
            return
        self.notifier.show(key, *self.cards.in_words(card))

    def _told(self, key: tuple, whole: bool) -> None:
        """A notification is up. Only one that shows all of a command can stand in for the agent's own prompt."""
        if card := self._announced.get(key):
            card.told = whole


def run(stay: bool = False) -> int:
    from sotto_cli import wire

    from .system import one_at_a_time
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    lock = one_at_a_time()
    if not lock.tryLock(0) or wire.tell("", here=True):  # one microphone, one key, one history: whoever is there already does it
        return 0
    import os

    from PySide6.QtGui import QGuiApplication
    if LINUX and os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"  # as in app.py: Wayland keeps the clipboard from programs without a window
        from .system import menu_entry_for_permissions
        menu_entry_for_permissions()
    qt = QGuiApplication(sys.argv[:1])
    qt.setApplicationName("sotto")
    qt.setDesktopFileName("sotto")
    qt.setQuitOnLastWindowClosed(False)
    return Headless(qt, stay).run()
