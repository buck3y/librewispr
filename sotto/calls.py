"""When a call is over, its notes end, also in a browser, where the window stays and shows something else. Otherwise whatever is opened next would be recorded, too.

Neither sign is enough by itself. Somebody who looks at another tab changes the title of the window, and somebody who is muted may give back the microphone. So both have to be
gone for a while, and even then the notes only pause at first, and somebody who is still in the call can go on with one click."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from . import playing

LOOK_S = 2     # how often to look
OVER_S = 20    # no call in the title, and no microphone in use, for this long
ENDS_S = 15    # so long there is to say that it goes on
OFFER_S = 30   # and to answer a question that nothing hangs on
SHORT_S = 60   # notes of less than this were a try, and no reason to ask whether to offer them for every call


class CallWatch(QObject):
    _told = Signal(int, bool)

    def __init__(self, notes, engine, in_call: Callable[[str, str], bool], parent=None):
        super().__init__(parent)
        self.notes, self.engine, self.desktop, self.in_call = notes, engine, engine.desktop, in_call
        self._number = 0        # counts the calls, so that an answer about the last one is no answer about this one
        self._window: Callable[[], int] = lambda: 0
        self._clear()
        self._look = QTimer(self, interval=LOOK_S * 1000)
        self._look.timeout.connect(self.look)
        self._ends = QTimer(self, singleShot=True)
        self._ends.timeout.connect(self._end)
        self._told.connect(self._heard)

    def _clear(self) -> None:
        self._there = True      # does the title look like a call?
        self._used = False      # did anybody use a microphone in it? If not, that nobody does says nothing
        self._since = 0.0       # when both signs were gone
        self._asked = False     # and it was said, so not once more until the call is back
        self._paused = False    # by us
        self._asking: threading.Thread | None = None

    def begin(self, window: Callable[[], int]) -> None:
        """`window`: the number of the one with the call, which can change."""
        self._number += 1
        self._clear()
        self._window = window
        self._look.start()

    def stop(self) -> None:
        self._number += 1
        self._look.stop()
        self._ends.stop()

    @property
    def running(self) -> bool:
        return self._look.isActive()

    def look(self) -> None:
        here = next((w for w in self.desktop.windows() if w["id"] == self._window()), None)
        if here is None:  # it's gone, and the notes end with it anyway
            return
        self._there = self.in_call(here["app"], here["title"])
        if self._there:
            self._back()
            if self._used:
                return
        if self._asking and self._asking.is_alive():  # a sound system that hangs
            return
        number = self._number
        self._asking = threading.Thread(target=lambda: self._told.emit(number, playing.mic_in_use()), name="sotto-call", daemon=True)
        self._asking.start()

    def _heard(self, number: int, used: bool) -> None:
        if number != self._number:
            return
        if self._there:
            self._used = self._used or used
            return
        if used:
            return self._back()
        self._since = self._since or time.monotonic()
        if time.monotonic() - self._since >= OVER_S and not self._asked and not self.engine.recorder:  # not into the middle of a dictation
            self._seems_over()
        return None

    def _back(self) -> None:
        """The call goes on. If it seemed to be over, that was wrong."""
        self._since, self._asked = 0.0, False
        if self._ends.isActive():
            self.go_on()

    def _seems_over(self) -> None:
        self._asked = True
        if not self._used:  # somebody only listened, or the microphone can't be seen: then nothing is certain
            self.engine.offer("Is the call over?", "End the notes", self.notes.stop, "Otherwise they go on until you end them.", OFFER_S)
            return
        if not self.notes.paused:
            self._paused = True
            self.notes.pause()
        self._ends.start(ENDS_S * 1000)
        self.engine.offer("The call seems to be over", "Keep going", self.go_on, f"The notes are paused, and end in {ENDS_S} seconds.", ENDS_S)

    def go_on(self) -> None:
        self._ends.stop()
        if self._paused and self.notes.paused:
            self.notes.pause()
        self._paused = False

    def _end(self) -> None:
        if self._paused and not self.notes.paused:  # somebody has gone on with them by hand
            self._paused = False
            return
        self.notes.stop()
        self.engine.tell("The call is over, so the notes end here")
