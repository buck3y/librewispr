"""Other sounds are off while somebody dictates, if they want that. The speakers are muted as a whole and not each program, because GNU/Linux remembers for a program that
it was muted: if LibreWispr ended in between, a browser could stay silent for days. The speakers it muted are written down, so that the next start can undo it."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from . import playing
from .config import CACHE_DIR
from .debug import log
from .system import LINUX, MAC

AGAIN_S, TRIES = 3, 20  # speakers that have gone, such as a headset that is switching over, may come back


class _System:
    """What the sound system can do. Asked in the thread below, because it may take a while."""

    @staticmethod
    def _part():
        if LINUX:
            from .playing import linux as part
        elif MAC:
            from .desktop import macos as part
        else:
            from .playing import windows as part
        return part

    def speakers(self) -> str:
        """Those in use, or "" if there's nothing to mute: they are muted already, can't be, or nobody plays anything."""
        return self._part().speakers()

    def mute(self, speakers: str, on: bool) -> None:
        """OSError if they aren't there."""
        self._part().mute(speakers, on)

    def in_call(self) -> bool:
        return playing.mic_in_use()


class Hush:
    def __init__(self, system=None, note: Path | None = None):
        self._system, self._note = system or _System(), note or CACHE_DIR / "muted"
        self._change = threading.Condition()
        self._who: dict[object, float] = {}  # who wants silence, and from when on
        self._then: list[Callable[[], None]] = []
        self._asked = self._closing = False
        self._left = TRIES
        self._thread: threading.Thread | None = None
        self._muted = ""
        with suppress(OSError, UnicodeDecodeError):
            self._muted = self._note.read_text(encoding="utf-8").strip()
        if self._muted:  # it ended in the middle of a dictation
            self._begin()

    def _begin(self) -> None:
        if not self._thread:
            self._thread = threading.Thread(target=self._run, name="sotto-hush", daemon=True)
            self._thread.start()

    def begin(self, who, after: float = 0.0) -> None:
        with self._change:
            self._who[who] = time.monotonic() + after
            self._begin()
            self._change.notify()

    def wanted_by(self, who) -> bool:
        return who in self._who

    def end(self, who, then: Callable[[], None] = lambda: None) -> None:
        """`then` is done once the speakers are on again: a sound, for example."""
        with self._change:
            self._who.pop(who, None)
            self._then.append(then)
            self._begin()
            self._change.notify()

    def close(self) -> None:
        with self._change:
            self._who.clear()
            self._closing = True
            self._change.notify()
        if self._thread:
            self._thread.join(2)

    def _run(self) -> None:
        while True:
            with self._change:
                now, since = time.monotonic(), min(self._who.values(), default=None)
                off = since is not None and since <= now
                self._asked = self._asked and off
                if off == bool(self._muted) or self._asked:  # all is as it should be
                    then, self._then = self._then, []
                    if not then and self._closing:
                        return
                    if not then:
                        self._change.wait(None if since is None or off else since - now)
                else:
                    then = [self._off if off else self._on]
            for do in then:
                do()

    def _off(self) -> None:
        self._asked, self._left = True, TRIES  # once for each time is enough
        with suppress(OSError):
            if not (speakers := self._system.speakers()) or self._system.in_call():
                return
            self._note.parent.mkdir(parents=True, exist_ok=True)
            self._note.write_text(speakers, encoding="utf-8")  # first, or nobody would know
            self._muted = speakers
            self._system.mute(speakers, True)
            log("other sounds: off")

    def _on(self) -> None:
        try:
            self._system.mute(self._muted, False)
            log("other sounds: on again")
        except OSError:  # they aren't there
            self._left -= 1
            with self._change:
                if self._closing:  # the next start tries it again
                    self._muted = ""
                    return
                if self._left:
                    self._change.wait(AGAIN_S)
                    return
        self._muted = ""
        with suppress(OSError):
            self._note.unlink()
