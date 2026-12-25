"""You dictate "ask kira", take the last word away and type "kyra". That is how people put a word right, in whatever app they are in, and it is the
moment to offer it for the dictionary.

No app is asked what stands in it: terminals and many others couldn't say. Instead this follows the keys on a copy of the text that was just dictated.
It only begins with a key that goes back or takes something away, right after a dictation, and it ends with the first key that means anything else, with
a click, with Enter, or after a moment without a key. What was typed is compared with what was dictated, and then forgotten. Nothing is kept unless the user
says yes. `config["notice_fixes"]` switches it off."""
from __future__ import annotations

import re
import time
from collections import Counter
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Slot

from . import learn

EDITS = {"back", "word_back", "delete", "left", "right", "word_left", "word_right", "end"}
SETTLED_MS = 1600   # without a key: the word is finished
FOLLOWS_S = 600     # after a dictation, for this long
READ_S = 3.5        # an offer that was there for this long has been seen
MOST = 2000         # letters of earlier dictations in the same place that can still be reached


class Copy:
    """The text that was dictated, and the cursor in it."""

    def __init__(self, text: str):
        self.before = self.text = text
        self.at = len(text)

    def press(self, key: str) -> bool:
        """False once it can't be followed any more: before our own words stands something that isn't known."""
        t, at = self.text, self.at
        if key == "back" or key == "word_back":
            to = at - 1 if key == "back" else self._word(-1)
            if at == 0:
                return False
            self.text, self.at = t[:to] + t[at:], to
        elif key == "delete":
            self.text = t[:at] + t[at + 1:]
        elif key in ("left", "word_left"):
            if at == 0:
                return False
            self.at = at - 1 if key == "left" else self._word(-1)
        elif key in ("right", "word_right"):
            self.at = min(len(t), at + 1) if key == "right" else self._word(1)
        elif key == "end":
            self.at = len(t)
        else:
            self.text, self.at = t[:at] + key + t[at:], at + len(key)
        return True

    def _word(self, way: int) -> int:
        if way < 0:
            return len(re.sub(r"\S+\s*$", "", self.text[:self.at]))
        return self.at + len(re.match(r"\s*\S*", self.text[self.at:])[0])

    def fixes(self) -> list[tuple[str, str]]:
        """[(what was heard, what it should be)]: only words that sound alike, and only if the new one is something to remember."""
        out = []
        for heard, typed in learn.corrections(self.before, self.text):
            if len(re.findall(r"[^\W\d_]", typed)) < 2 or heard == typed:
                continue
            name = typed[:1].isupper() and bool(re.search(rf"[\w,;:]\s+{re.escape(typed)}\b", self.text))  # in the middle of a sentence: John, not Jon
            if not name and all(learn.everydayness(w.lower()) > 0.3 and w in (w.lower(), w.capitalize()) for w in typed.split()):
                continue  # "their" for "there", or "reports" for "report"
            out.append((heard, typed))
        return out


class Retouch(QObject):
    """Between the keys and the dictionary."""

    def __init__(self, engine, store, parent=None):
        super().__init__(parent)
        self.engine, self.store = engine, store
        self.copy: Copy | None = None
        self.begun = False           # something was taken away already
        self._asked: Counter = Counter()  # how often a word was offered. Whoever says nothing twice doesn't want it
        self._waiting: tuple[str, str] | None = None  # to be offered as soon as nobody is talking
        self._since = 0.0            # when that offer came up. 0: it isn't there
        self._shown = 0.0            # and for how long it could be read so far
        engine.changed.connect(self._show)
        self._soon = QTimer(self, singleShot=True, interval=SETTLED_MS)
        self._soon.timeout.connect(self.look)
        self._enough = QTimer(self, singleShot=True, interval=FOLLOWS_S * 1000)
        self._enough.timeout.connect(self.stop)
        engine.typed.connect(self.dictated)
        engine.stroke.connect(self.stroke)
        engine.lookedAway.connect(self.done)

    @Slot(str, bool)
    def dictated(self, text: str, goes_on: bool) -> None:
        """Our own words have just been typed. `goes_on`: right after the ones before."""
        if not self.engine.config["notice_fixes"] or not self.engine.config["learn"]:
            return self.stop()
        earlier = self.copy.text if self.copy and goes_on and self.copy.at == len(self.copy.text) else ""
        self.copy, self.begun = Copy((earlier + text)[-MOST:]), False
        self._soon.stop()
        self._enough.start()
        self.engine.keys.follow(True)

    @Slot(str)
    def stroke(self, key: str) -> None:
        if not self.copy:
            return
        if not key or not self.begun and key not in EDITS or not self.copy.press(key):
            return self.done()  # somebody goes on writing, or does something else
        self.begun = True
        self._soon.start()
        if self.copy.text and self.copy.at == len(self.copy.text):
            self.engine.still_there(self.copy.text)  # so the next dictation begins with a space

    @Slot()
    def done(self) -> None:
        self.look()
        self.stop()

    def stop(self) -> None:
        self.copy, self.begun = None, False
        self._soon.stop()
        self._enough.stop()
        self.engine.keys.follow(False)

    @Slot()
    def look(self) -> None:
        """The hands are still. Is there a word that was put right?"""
        self._soon.stop()
        if not self.copy or not self.begun or self.copy.text == self.copy.before:
            return
        copy = self.copy
        known = {t.word for t in self.store.personal().terms}
        fixes = copy.fixes()
        copy.before, self.begun = copy.text, False  # what follows is compared with this
        for heard, typed in fixes:
            if typed in known:
                self.store.learn_correction(heard, typed)  # it's theirs already: only the mishearing is new
            elif self._asked[typed.lower()] < 2:
                self._asked[typed.lower()] += 1
                self._waiting, self._since, self._shown = (heard, typed), 0.0, 0.0
                return self._show()

    @Slot()
    def _show(self) -> None:
        """The offer waits until nobody talks. If the next dictation covers it before it could be read, it comes back afterwards."""
        e = self.engine
        if not self._waiting:
            return
        if self._since and e.state != "notice":
            self._shown, self._since = self._shown + time.monotonic() - self._since, 0.0
            if e.state == "idle" or self._shown > READ_S:  # closed, or there for long enough
                self._waiting = None
                return
        if not self._since and e.state == "idle" and not e.recorder and not e.working:
            heard, typed = self._waiting
            self._since = time.monotonic()
            e.offer(f"Add “{typed}” to your dictionary?", "Add", self._add(heard, typed), f"You changed it from “{heard}”.")

    def _add(self, heard: str, typed: str) -> Callable[[], None]:
        def add() -> None:
            self._waiting = None
            self.store.add_fix(heard, typed)
            self.engine.wordsLearned.emit()
            self.engine.tell(f"Got it. LibreWispr listens for {typed} now.")
        return add
