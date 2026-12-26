"""You dictate "ask kira", take the last word away and type "kyra". That is how people put a word right, in whatever app they are in, and it is the
moment to offer it for the dictionary.

No app is asked what stands in it: terminals and many others couldn't say. Instead this follows the keys on a copy of the text that was just dictated.
It only begins with a key that moves in that text or takes something away, right after a dictation, and it ends when somebody goes on writing, with the first key that means anything
else, with a click, with Enter, or after a while. What was typed is compared with what was dictated, and then forgotten. Nothing is kept unless the user
says yes, and a no is remembered. `config["notice_fixes"]` switches it off.

A word of that text can also be marked with the mouse. On Linux with X11, what is marked can be read by everybody. On macOS and Windows, the program is asked after a click
what stands around its cursor, as it is for fitting words into a text (`config["fit"]`)."""
from __future__ import annotations

import re
import threading
import time
from collections import Counter, deque
from collections.abc import Callable
from contextlib import suppress
from typing import NamedTuple

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from . import learn
from .system import WINDOWS

MOVES = {"left", "right", "word_left", "word_right", "home", "end"}
EDITS = {"back", "word_back", "delete", "word_delete", *MOVES, *("mark_" + m for m in MOVES)}  # "mark_": with Shift
SETTLED_MS = 1600   # without a key: the word is finished
THINKS_MS = 5000    # and what looked like half of it wasn't
FOLLOWS_S = 600     # after a dictation, for this long
READ_S = 3.5        # an offer that was there for this long has been seen
OFTEN = 3           # whoever doesn't answer the same question that often doesn't want to hear it again before the next start
MOST = 2000         # letters of earlier dictations in the same place that can still be reached
WRITING = 4         # words typed one after the other: that isn't a correction any more
# How far Ctrl + Left goes, and Ctrl + Backspace takes away, to the left and to the right. Every program has its own idea of a word: all there is between two spaces, as with Ctrl + W in
# terminals; only letters, as in GTK and on macOS; or the punctuation as a word of its own, as in Qt and on Windows, and to the right on to the next word. So all three are tried.
KINDS = ((r"\S+\s*$", r"\s*\S*"), (r"\w+\W*$", r"\W*\w*"), (r"(?:\w+|[^\w\s]+)\s*$", r"(?:\w+|[^\w\s]+)?\s*"))


class Copy:
    """The text that was dictated, and the cursor in it."""

    def __init__(self, text: str, kind: int = 0):
        self.before = self.text = text
        self.at = len(text)
        self.mark: int | None = None  # where the highlighted part begins or ends, at the other end from the cursor
        self._was: list[int | None] = list(range(len(text)))  # for each letter, where it stood in what was dictated. None: typed since
        self._last = ""
        self._back, self._on = map(re.compile, KINDS[kind])

    def add(self, text: str) -> None:
        """More was dictated, right after this."""
        self._was += range(len(self.before), len(self.before) + len(text))
        self.before, self.text = self.before + text, self.text + text
        self.at, self.mark = len(self.text), None

    def select(self, words: str, before: str = "") -> bool:
        """These words of it were marked with the mouse. `before`: what stands before them, if that's known. Then it has to be the same here."""
        places = re.finditer(rf"(?<!\w){re.escape(words)}(?!\w)", self.text) if words else ()
        found = next((p for p in places if not before or (own := self.text[:p.start()][-40:]) == before[-len(own):] or not own), None)
        if found:
            self.mark, self.at = found.span()
        return bool(found)

    def press(self, key: str) -> bool:
        """False once it can't be followed any more: before our own words stands something that isn't known."""
        name, at, self._last = key.removeprefix("mark_"), self.at, key
        if name in MOVES:
            marked, self.mark = self.mark, (at if self.mark is None else self.mark) if name != key else None
            if marked is not None and name == key and name in ("left", "right"):  # it only takes the highlighting away
                self.at = (min if name == "left" else max)(marked, at)
                return True
            if at == 0 and name in ("left", "word_left"):
                return False
            self.at = self._to(name)
        elif self.mark is not None:
            self._put(*sorted((self.mark, at)), "" if key in EDITS else key)
        elif key in ("back", "word_back"):
            if at == 0:
                return False
            self._put(self._to("left" if key == "back" else "word_left"), at)
        elif key in ("delete", "word_delete"):
            self._put(at, self._to("right" if key == "delete" else "word_right"))
        else:
            self._put(at, at, key)
        return True

    def _to(self, move: str) -> int:
        t, at = self.text, self.at
        if move == "word_left":
            return len(self._back.sub("", t[:at], count=1))
        if move == "word_right":
            return at + len(self._on.match(t[at:])[0])
        return {"left": max(0, at - 1), "right": min(len(t), at + 1), "home": t.rfind("\n", 0, at) + 1, "end": n if (n := t.find("\n", at)) >= 0 else len(t)}[move]

    def _put(self, a: int, b: int, letters: str = "") -> None:
        self.text = self.text[:a] + letters + self.text[b:]
        self._was[a:b] = [None] * len(letters)
        self.at, self.mark = a + len(letters), None

    @property
    def written(self) -> int:
        """How many words were typed one after the other at most."""
        runs = "".join(c if was is None else "\0" for c, was in zip(self.text, self._was)).split("\0")
        return max(len(r.split()) for r in runs)

    def makes_sense(self) -> float:
        """How well what was typed fits what it stands for. With the wrong idea of a word, it lands in the middle of another one."""
        out = []
        for a, b, start, end in self._spots():
            old, new, was = self.before[a:b], self.text[start:end], self._was[start:end]
            if len(old) > 200:  # that much was written anew
                continue
            now = new.split()
            fit = max((learn.like_words(old, " ".join(now[i:i + n])) for i in range(min(9, len(now))) for n in (1, 2, 3)), default=0)
            known = [all(map(what, learn.WORD.findall(t))) for what, t in ((learn.everyday, old), (learn.ordinary, new))]
            fit += 0.1 * known[1] - 0.1 * (known[0] and not known[1])
            lost = {old.count(" ", 0, n - a) for n in range(a, b) if n not in was and not self.before[n].isspace()}
            for w in re.finditer(r"\S+", new):
                mine = {None if n is None else old.count(" ", 0, n - a) for n, c in zip(was[w.start():w.end()], w[0]) if c.isalnum()}
                if None in mine and len(mine) > 1:  # partly typed, partly from before
                    fit -= 0.4 if len(lost | mine) > 2 else 0.4 if known[0] and not known[1] else 0.15
            out.append(fit)
        return sum(out) / len(out) if out else 0

    def torn(self) -> bool:
        """Were letters typed into the middle of an everyday word, so that it is none any more? "problthem": with this idea of a word, the cursor was somewhere else."""
        for a, b, start, end in self._spots():
            for w in re.finditer(r"\S+", self.text[start:end]) if all(map(learn.everyday, learn.WORD.findall(self.before[a:b]))) else ():
                was = self._was[start + w.start():start + w.end()]
                if None in was and any(n is not None and self.before[n].isalnum() for n in was) and not all(map(learn.ordinary, learn.WORD.findall(w[0]))):
                    return True
        return False

    def changes(self) -> list[tuple[str, str, int, int]]:
        """[(words that stood there, words that stand there now, from, to)]"""
        return [(self.before[a:b], self.text[c:d], c, d) for a, b, c, d in self._spots()]

    def _spots(self) -> list[list[int]]:
        """[[from, to, in what was dictated, from, to, now]]. As it's known where each letter came from, there's nothing to guess about what became of what."""
        out: list[list[int]] = []
        old = new = 0  # where the stretch between two untouched spaces begins
        at, touched = 0, False  # the next letter that should come if nothing was changed
        for n in range(len(self.text) + 1):
            was = self._was[n] if n < len(self.text) else len(self.before)
            if was is None:
                touched = True
                continue
            touched |= was > at
            at = was + 1
            if n < len(self.text) and not self.text[n].isspace():
                continue
            if touched and out and new <= out[-1][3] + 1:  # side by side: "cloud code" became "Claude Code"
                out[-1][1::2] = was, n
            elif touched:
                out.append([old, was, new, n])
            old, new, touched = was + 1, n + 1, False
        return out

    def fixes(self) -> list[tuple[str, str]]:
        """[(what was heard, what it should be)]: only words that were misheard, and only if the new one is something to remember."""
        return [(f.heard.lower(), f.typed) for f in self.found()]

    def halfway(self) -> bool:
        """The hands are still, but does it look as if they were only thinking?"""
        for old, new, start, end in self.changes():
            if start <= self.at <= end:
                typed, old, new = self._was[start:end].count(None), old.strip(".,!?"), new.strip(".,!?")
                if self.at == end and len(new) > 2 and learn.ordinary(new):  # "Sara", out of "Sarah", is a word
                    return False
                sounds = learn.sound(old), learn.sound(self.text[start:self.at])
                return (self._last in ("back", "word_back") or not typed or len(new) < max(3, 0.6 * len(old))  # a letter is gone, or there's not much yet
                        or self.at < end and len(new) - typed == len(old)         # the old word is still there, behind the new one
                        or self.at == end and sounds[0] != sounds[1] and sounds[0].startswith(sounds[1]))
        return False

    def found(self, known: dict[str, str] | None = None) -> list[Fix]:
        """`known`: the words of the dictionary, as they are written there."""
        out = []
        for old, new, start, end in self.changes():
            was, now = learn.WORD.findall(old), learn.WORD.findall(new)
            for x, y in zip(was, now) if len(was) == len(now) else ():  # only written differently: kyra, Kyra
                if known and x != y and x.lower() == y.lower() and known.get(x.lower()) == x and not y.islower():  # small letters are quickly typed, and mean nothing
                    out.append(Fix(x, y, x))
            for heard, typed in learn.changes(old, new):
                heard, typed = (re.sub(r"[’']s$", "", w) for w in (heard, typed))
                at = re.search(rf"(?<!\w){re.escape(typed)}(?!\w)", self.text[start:])
                led = self.text[:start + at.start()] if at else ""
                inside = bool(re.search(r"[\w,;:’')]\s+$", led))
                if heard.islower() and learn.everyday(typed) and " " not in typed and typed.istitle() and typed.lower() not in learn.names() and (first := re.search(r"([\w-]+) $", led)) \
                        and first[1].istitle() and (re.search(r"[\w,;:]\s+$", led[:first.start()]) or not learn.everyday(first[1])):
                    heard, typed = f"{first[1]} {heard}", f"{first[1]} {typed}"  # "Mail" alone is nothing, but "Proton Mail" is
                first = old.split()[:1]
                if first and " " in heard and typed.startswith(first[0]) and typed[len(first[0]):][:1].isupper():  # "onKubernetes": they took a space too many
                    continue
                if learn.worth_asking(heard, typed, self.before, inside):
                    out.append(Fix(heard, typed))
        return out


class Fix(NamedTuple):
    heard: str
    typed: str
    known: str = ""  # how it's written in the dictionary, if it's there already


class Retouch(QObject):
    """Between the keys and the dictionary."""
    teaching = Signal()  # a word is about to go into the dictionary, and it may be among those that were just deleted
    _read = Signal(float, str)  # what is highlighted, and the click that it was done with
    _told = Signal(float, str, str)  # with what stands before it

    def __init__(self, engine, store, parent=None):
        super().__init__(parent)
        self.engine, self.store = engine, store
        self.copies: list[Copy] = []       # the same text, for each idea of what a word is. Empty: nothing is followed
        self._aside: list[Copy] = []       # while it isn't known where the cursor is
        self.begun = False                 # something was changed already
        self._had: set[tuple[str, str]] = set()  # what was looked at already in this text
        self._asked: Counter = Counter()   # how often something was offered
        self._waiting: deque[Fix] = deque()  # to be offered as soon as nobody is talking
        self._since = 0.0            # when the first of these came up. 0: it isn't there
        self._shown = 0.0            # and for how long it could be read so far
        self._question = ""
        self._learned = ""           # to be said as soon as nobody is talking
        self._clicked = 0.0
        self._window = None
        engine.changed.connect(self._show)
        engine.closed.connect(self._refused)
        self._soon = QTimer(self, singleShot=True)
        self._soon.timeout.connect(self._settled)
        self._thinking = False       # they rested in the middle of something
        self._enough = QTimer(self, singleShot=True, interval=FOLLOWS_S * 1000)
        self._enough.timeout.connect(self.stop)
        self._marks = QTimer(self, singleShot=True, interval=60)  # by then the click is known as well
        self._marks.timeout.connect(self._marked)
        self._read.connect(self._was_marked)
        board = QGuiApplication.clipboard()
        if board.supportsSelection() and not hasattr(engine.desktop, "prepare"):  # X11. On Wayland no key can be followed anyway
            board.selectionChanged.connect(self._marks.start)
        self._looks = QTimer(self, interval=350)  # the second click of two comes a moment after the first
        self._looks.timeout.connect(self._ask_what_is_marked)
        self._tries, self._asking = 0, None
        self._told.connect(self._was_marked)
        self._mouse = QTimer(self, interval=250)  # on Windows a click is only noticed by asking for it
        self._mouse.timeout.connect(self._ask_for_clicks)
        engine.typed.connect(self.dictated)
        engine.stroke.connect(self.stroke)
        engine.lookedAway.connect(self._away)

    @Slot(str, bool)
    def dictated(self, text: str, goes_on: bool) -> None:
        """Our own words have just been typed. `goes_on`: right after the ones before."""
        if not self.engine.config["notice_fixes"] or not self.engine.config["learn"]:
            return self.stop()
        copies = self.copies or self._aside
        if goes_on and copies and len(copies[0].text) + len(text) <= MOST and all(c.at == len(c.text) for c in copies):
            for c in copies:
                c.add(text)
        else:
            copies = [Copy(text[-MOST:], n) for n in range(len(KINDS))]
            self._had.clear()
        self._window = (self.engine._pasted_to or {}).get("window")
        self._follow(copies)

    def _follow(self, copies: list[Copy]) -> None:
        self.copies, self._aside, self.begun = copies, [], False
        self._soon.stop()
        self._enough.start()
        self.engine.keys.follow(True)
        if WINDOWS:
            self._mouse.start()

    @Slot(str)
    def stroke(self, key: str) -> None:
        if self.copies and self.engine.desktop.clicked():  # on Windows a click is only noticed by asking for it
            self.engine._moved(True)
        if not self.copies:
            return
        if not key or not self.begun and key not in EDITS:
            return self.done()  # somebody goes on writing, or does something else
        self.copies = [c for c in self.copies if c.press(key)] or self._gone()
        if not self.copies:
            return self.engine.still_there("")
        self.begun, self._thinking = True, False
        self._soon.start(SETTLED_MS)
        if any(c.written > WRITING for c in self.copies):
            return self.done()
        if all(c.at == len(c.text) and c.mark is None for c in self.copies):  # so the next dictation begins with a space, and with none if there is one
            self.engine.still_there(min((c.text for c in self.copies), key=lambda t: t[-1:].isspace()), all(c.text.split()[-1:] == c.before.split()[-1:] for c in self.copies))

    def _gone(self) -> list:
        self.done()
        return []

    @Slot()
    def _away(self) -> None:
        """A click, or the next dictation: that one may go on where this one ends."""
        copies, talking = self.copies or self._aside, self.engine.state == "recording" and not self.engine.recorder
        self.done()
        self._aside = copies
        if copies:
            self._enough.start()
        self._clicked = 0.0 if talking else self.engine.last_input
        if copies and self._clicked and self.engine.config["fit"] and hasattr(self.engine.desktop, "around"):
            self._tries = 4
            self._looks.start()

    @Slot()
    def _ask_for_clicks(self) -> None:
        if not self.copies and not self._aside:
            return self._mouse.stop()
        if self.engine.desktop.clicked():
            self.engine.last_input = time.monotonic()
            self.engine._moved(True)

    @Slot()
    def _ask_what_is_marked(self) -> None:
        """In a thread, because the program may be busy."""
        self._tries -= 1
        if self._tries <= 0 or not self._by_mouse():
            self._looks.stop()
        if not self._by_mouse() or self._asking and self._asking.is_alive():
            return

        def work(clicked: float) -> None:
            with suppress(Exception):  # the programs of others answer in every possible way
                before, _, marked = self.engine.desktop.around() or ("", "", "")
                if marked.strip():
                    self._told.emit(clicked, marked, before)
        self._asking = threading.Thread(target=work, args=(self._clicked,), name="sotto-marked", daemon=True)
        self._asking.start()

    @Slot()
    def _marked(self) -> None:
        """Something else is highlighted now. If that was done with the mouse, and it is a word of ours, then what is typed next takes its place."""
        if self._by_mouse():
            threading.Thread(target=lambda clicked: self._read.emit(clicked, self._highlighted()), args=(self._clicked,), daemon=True).start()

    def _by_mouse(self) -> bool:
        e = self.engine
        return bool(self._aside and not self.copies and self._clicked and e.last_input == self._clicked and time.monotonic() - self._clicked <= 5
                    and (e.desktop.focused() or {}).get("window") == self._window)

    @Slot(float, str)
    @Slot(float, str, str)
    def _was_marked(self, clicked: float, words: str, before: str = "") -> None:
        before, words = before + words[:len(words) - len(words.lstrip())], words.strip()
        if clicked == self._clicked and self._by_mouse() and len(words) < 80 and all(c.select(words, before) for c in self._aside):
            self._looks.stop()
            self._follow(self._aside)
            self.begun = True

    def _highlighted(self) -> str:
        """For a thread: the program it is highlighted in may be busy, and Qt would wait for its answer for many seconds."""
        found: dict[str, bytes] = {}
        self.engine.desktop.read_clipboard(found, time.monotonic() + 0.3, "PRIMARY")
        return found.get("UTF8_STRING", b"").decode("utf-8", "replace")

    @Slot()
    def _settled(self) -> None:
        """The hands are still. In the middle of a word that may only be a pause, so then it looks once more."""
        self.look(still=not self._thinking)
        if self.begun and not self._thinking:
            self._thinking = True
            self._soon.start(THINKS_MS)

    @Slot()
    def done(self) -> None:
        self.look()
        self.stop()

    def stop(self) -> None:
        self.copies, self._aside, self.begun = [], [], False
        self._soon.stop()
        self._enough.stop()
        self.engine.keys.follow(False)

    def look(self, still: bool = False) -> None:
        """Is there a word that was put right? `still`: only because the hands are still, and they may go on."""
        self._soon.stop()
        if not self.copies or not self.begun:
            return
        found: list[Fix] = []
        if not (still and any(c.halfway() for c in self.copies)):
            likely = [c for c in self.copies if not c.torn()] or self.copies
            sense = {id(c): c.makes_sense() for c in likely}
            best = max(sense.values())
            known = {t.word.lower(): t.word for t in self.store.personal().terms}
            found = next(filter(None, (c.found(known) for c in sorted(likely, key=lambda c: -sense[id(c)]) if sense[id(c)] > best - 0.2)), [])
        # After a pause, a letter still belongs to it if it goes into the middle of the text, or where something was changed.
        self.begun = still and any(c.at < len(c.text) or any(start <= c.at <= end for _, _, start, end in c.changes()) for c in self.copies)
        personal = self.store.personal()
        known = {t.word.lower(): t.word for t in personal.terms}
        for f in found:
            pair = (f.heard.lower(), f.typed)
            if pair in self._had:
                continue
            self._had.add(pair)
            mine = known.get(f.typed.lower(), "")
            if mine and f.heard.lower() != mine.lower():  # it's theirs already: only the mishearing is new
                new = (f.heard.lower(), mine) not in personal.confusions
                self.store.learn_fix(f.heard, mine)
                if new and mine == f.typed and not self._waiting:
                    self._learned = f"Got it. LibreWispr knows that “{f.heard}” can mean “{mine}”."
            if mine == f.typed:
                continue
            f = f._replace(known=mine)
            if (f.typed.lower(), known.get(pair[0])) in personal.confusions:
                self.store.unlearn(f.typed, known[pair[0]])  # what they once said yes to was wrong this time
            elif self._asked[pair] < OFTEN and not self.store.refused(f.heard, f.typed):
                self._asked[pair] += 1
                if self._waiting and self._waiting[0].heard == f.heard:  # they went on: that one was only half of the word
                    self._waiting.popleft()
                    self._since = self._shown = 0.0
                    if self._there():
                        self.engine._dismiss()
                self._waiting.append(f)
        self._show()

    @Slot()
    def _show(self) -> None:
        """The offer waits until nobody talks. If the next dictation covers it before it could be read, it comes back afterwards."""
        e = self.engine
        if self._waiting and self._since and not self._there():
            self._shown, self._since = self._shown + time.monotonic() - self._since, 0.0
            if e.state == "idle" or self._shown > READ_S:  # it went by itself, or was there for long enough
                self._next()
        if self._learned and e.state == "idle" and not e.recorder and not e.working:
            said, self._learned = self._learned, ""
            return e.tell(said)
        if self._waiting and not self._since and e.state == "idle" and not e.recorder and not e.working:
            f = self._waiting[0]
            self._since = time.monotonic()
            if f.known:
                self._question = f"Write “{f.typed}” from now on?"
                return e.offer(self._question, "Yes", self._add(f), f"In your dictionary it is “{f.known}”.")
            all_of_them = learn.would_change(self.store.personal(), f.heard, f.typed)
            self._question = f"Add “{f.typed}” to your dictionary?"
            e.offer(self._question, "Add", self._add(f), f"From then on, every “{f.heard}” becomes “{f.typed}”." if all_of_them else f"You changed it from “{f.heard}”.")

    def _there(self) -> bool:
        return self.engine.state == "notice" and self.engine.notice == self._question

    def _next(self) -> None:
        if self._waiting:
            self._waiting.popleft()
        self._since = self._shown = 0.0

    @Slot()
    def _refused(self) -> None:
        """The question was closed by hand: that is a no."""
        if self._waiting and self._since and self._there():
            self.store.refuse(self._waiting[0].heard, self._waiting[0].typed)
            self._next()

    def _add(self, f: Fix) -> Callable[[], None]:
        def add() -> None:
            self._waiting = deque(w for w in self._waiting if w != f)
            self._since = self._shown = 0.0
            self.teaching.emit()
            if f.known and (old := next((w for w in self.store.words() if w["word"] == f.known), None)):
                self.store.change_word(old["id"], f.typed, old["sounds"])
            else:
                self.store.add_fix(f.heard, f.typed)
            self.engine.wordsLearned.emit()
            self.engine.tell(f"Got it. LibreWispr listens for {f.typed} now.")
        return add
