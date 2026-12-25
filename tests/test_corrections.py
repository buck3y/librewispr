"""Somebody dictates, puts a word right or changes their mind, and LibreWispr asks about the dictionary or stays quiet. Played with keys, in editors that
don't agree on what a word is, against a stand-in for the engine. `python tests/test_corrections.py -v` lists what goes wrong."""
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
    import conftest  # noqa: F401  (nothing here may touch the real settings)

import pytest
from PySide6.QtCore import QObject, Signal

from sotto import retouch
from sotto.store import Store

FOLLOWED = getattr(retouch, "EDITS", set())


def lines(part: int) -> list[tuple[str, str, str, bool]]:
    """(what was dictated, what is taken out, what is typed instead, should it ask?)"""
    out = []
    for line in (Path(__file__).parent / "corrections.txt").read_text(encoding="utf-8").split("# =====")[part].splitlines():
        if line.count("|") == 2 and line[0] != "#":
            said, change, ask = line.split("|")
            old, new = change.split(">")
            out.append((said.strip(), old.strip(), new.strip(), ask.strip() == "ask"))
    return out


class Editor:
    """A text box, as somebody sees it. `kind`: how far Ctrl + Left goes. In "spaces", as with Ctrl+W in terminals, a word is all there is between two spaces; in "letters", as in
    GTK, punctuation isn't part of it; in "runs", as in Qt and on Windows, punctuation is a word of its own, and to the right it goes on to the next word."""

    def __init__(self, text: str, kind: str):
        self.text, self.kind, self.at, self.mark = text, kind, len(text), None

    def _left(self) -> int:
        before = self.text[:self.at]
        return len(re.sub({"spaces": r"\S+\s*$", "letters": r"\w+\W*$", "runs": r"(?:\w+|[^\w\s]+)\s*$"}[self.kind], "", before, count=1))

    def _right(self) -> int:
        return self.at + len(re.match({"spaces": r"\s*\S*", "letters": r"\W*\w*", "runs": r"(?:\w+|[^\w\s]+)?\s*"}[self.kind], self.text[self.at:])[0])

    def press(self, key: str) -> None:
        name, marking = key.removeprefix("mark_"), key.startswith("mark_")
        to = {"left": max(0, self.at - 1), "right": min(len(self.text), self.at + 1), "word_left": self._left(), "word_right": self._right(), "home": 0, "end": len(self.text),
              "back": max(0, self.at - 1), "word_back": self._left(), "delete": min(len(self.text), self.at + 1), "word_delete": self._right()}.get(name)
        if name in ("left", "right", "word_left", "word_right", "home", "end"):
            self.mark = (self.at if self.mark is None else self.mark) if marking else None
            self.at = to
            return
        a, b = sorted((self.at, self.mark if self.mark is not None else to if to is not None else self.at))
        letters = "" if to is not None else key
        self.text, self.at, self.mark = self.text[:a] + letters + self.text[b:], a + len(letters), None


WAYS = ("back", "minimal", "word_back", "mark", "word_mark", "in_front", "front_word", "from_front", "home")


def hands(text: str, old: str, new: str, kind: str, way: str) -> list[str]:
    """The keys somebody presses who looks at the screen."""
    e, keys = Editor(text, kind), []
    start = re.search(rf"(?<!\w){re.escape(old)}(?!\w)", text).start()
    end = start + len(old)

    def press(key: str, times: int = 1) -> None:
        for _ in range(times):
            e.press(key)
            keys.append(key)

    def go(to: int) -> None:
        """Word by word for as long as that helps, and then letter by letter."""
        while e.at - to > 6 and e._left() >= to:
            press("word_left")
        press("left", max(0, e.at - to))
        press("right", max(0, to - e.at))
    if way == "minimal":  # only the letters that differ
        while old and new and old[-1] == new[-1] and end > start:
            old, new, end = old[:-1], new[:-1], end - 1
        while old and new and old[0] == new[0]:
            old, new, start = old[1:], new[1:], start + 1
        go(end)
        press("back", len(old))
    elif way == "back":
        go(end)
        press("back", len(old))
    elif way == "word_back":
        go(end)
        while e.at > start and e._left() >= start:
            press("word_back")
        press("back", e.at - start)
    elif way == "mark":
        go(end)
        press("mark_left", len(old))
    elif way == "word_mark":
        go(end)
        while e.at > start and e._left() >= start:
            press("mark_word_left")
        press("mark_left", e.at - start)
    elif way in ("in_front", "front_word"):
        go(start)
        for c in new:
            press(c)
        if way == "front_word" and e._right() == e.at + len(old):
            press("word_delete")
        else:
            press("delete", len(old))
        new = ""
    elif way == "from_front":
        go(start)
        press("delete", len(old))
    elif way == "home":
        press("home")
        while e.at < start and e._right() <= start:
            press("word_right")
        press("right", start - e.at)
        press("delete", len(old))
    for c in new:
        press(c)
    return keys


class Engine(QObject):
    """What retouch.py sees of the real one."""
    changed, lookedAway, closed = Signal(), Signal(), Signal()
    typed, stroke = Signal(str, bool), Signal(str)
    wordsLearned = Signal()

    def __init__(self):
        super().__init__()
        self.config = {"notice_fixes": True, "learn": True}
        self.keys = type("Keys", (), {"follow": lambda s, on: None})()
        self.desktop = type("Desktop", (), {"clicked": lambda s: False, "focused": lambda s: {"window": 1, "class": "Editor"}})()
        self.state, self.recorder, self.working, self._ended, self._pasted_to = "idle", None, False, None, {"window": 1, "class": "Editor"}
        self.last_input, self.offers, self.end, self.notice = 0.0, [], None, ""

    def offer(self, message, button, do, detail=""):
        self.offers.append((message, detail))
        self.state, self.notice, self.do = "notice", message, do

    def tell(self, message, detail=""):
        pass

    def still_there(self, text):
        self.end = text

    def dictate(self):
        """The key goes down for the next one."""
        self.state = "recording"
        self.lookedAway.emit()

    def _dismiss(self):
        """The question goes, without an answer."""
        self.state = "idle"
        self.changed.emit()


def play(text: str, old: str, new: str, kind: str = "spaces", way: str = "back", ends: str = "pause", stops: bool = False, second: str = "", store=None) -> list[tuple[str, str]]:
    """What is asked. `stops`: the hands rest for two seconds after the old word is gone, and once inside the new one. `second`: said right after it, before the word is put right."""
    e = Engine()
    e.r = r = retouch.Retouch(e, store or Store(":memory:"))

    def rest(long: bool = True) -> None:
        while r._soon.isActive():
            r._soon.stop()
            r._soon.timeout.emit()
            if not long:
                break
        if e.state == "notice":
            e._dismiss()
    e.typed.emit(text, False)
    if second:
        e.dictate()
        e.state = "idle"
        e.typed.emit(second, True)
    keys, letters = hands(text + second, old, new, kind, way), 0
    for i, key in enumerate(keys):
        if stops and len(key) == 1:
            letters += 1
            if letters in (1, 3):
                rest(long=False)
        e.stroke.emit(key if len(key) == 1 or key in FOLLOWED else "")
    if ends == "enter":
        e.stroke.emit("")
    elif ends == "click":
        e.lookedAway.emit()
    elif ends == "dictation":
        e.dictate()
        e.state = "idle"
        e.changed.emit()
        e.typed.emit(" That is all.", True)
    elif ends == "goes on":
        for key in ("end", *" and one more thing"):
            e.stroke.emit(key)
        rest()
    rest()
    return e.offers


ENDS, KINDS = ("pause", "enter", "goes on", "click", "dictation"), ("spaces", "letters", "runs")


def score(part: int, simple: bool = False, verbose: bool = False) -> tuple[int, int, int]:
    """(right, wrong, missing). Wrong: it asked for no reason, or for something else than what was typed."""
    right = wrong = missing = 0
    for i, (text, old, new, ask) in enumerate(lines(part)):
        how = {} if simple else {"kind": KINDS[i % 3], "way": WAYS[i % len(WAYS)], "ends": ENDS[i // 3 % 5], "stops": i % 4 == 1, "second": f" {text.split()[-1]}" if i % 7 == 3 else ""}
        offers = play(text, old, new, **how)
        asked = [message for message, _ in offers]
        want = [f"Add “{re.sub(r'[’\u0027]s$', '', new)}” to your dictionary?"] if ask else []
        ok = asked == want
        right += ok
        missing += bool(want and not asked)
        wrong += bool(not ok and asked)
        if verbose and not ok:
            print("missing" if want and not asked else "wrong  ", f"{old!r} > {new!r}", "" if simple else how, asked if asked else "")
    return right, wrong, missing


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    qt = QApplication([])
    parts = [int(a) for a in sys.argv[1:] if a.isdigit()] or [0]
    for n in parts:
        for simple in (True, False):
            print(f"part {n + 1}, {'taken away with Backspace, then a pause' if simple else 'nine ways, five ends, three kinds of editor'}: "
                  "{} right, {} wrong, {} missing".format(*score(n, simple, "-v" in sys.argv)))
