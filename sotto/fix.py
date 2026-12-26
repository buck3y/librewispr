"""Putting the last text right, in two seconds: a key opens a small card with it, Enter saves.

What was wrong goes to where corrections already went, the history and what is learned from it. The text in the app it was typed in is only
touched when nothing can have happened to it since. Text in somebody's document is sacred, so in every other case the right version is on
the clipboard, and LibreWispr says so."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtQuick import QQuickTextDocument

from . import project, text
from .learn import WORD, Personal, common, ordinary

LONGEST = 500  # characters to highlight again. That's up to half a second, in which nobody should be typing
# Windows in which Shift + Left means something else or arrives on another computer, and LibreOffice, which doesn't tell what is highlighted.
_NOT_TEXT = re.compile(r"office|excel|gnumeric|remmina|rdp|vnc|spice|virt-|virtualbox|vmware|citrix|wfica|anydesk|teamviewer|rustdesk|parsec|moonlight|nomachine|remote|vim|emacs", re.I)
_NOT_TEXT_PAGE = re.compile(r"terminal|\bssh\b|\bshell\b|console|\btty\b|codespace|visual studio code|code-server|jupyter|\bvnc\b|remote desktop|guacamole|spreadsheet|google sheets|excel|\w@[\w.-]+: ?[~/]", re.I)
_SMALL = set("a an the to of and or is are was in on at it its my we you he she they this that these those for with be as so but if then when who what where how not no his her their our your from by about".split())
_OTHER_WAY = re.compile(r"[\u0590-\u08ff\u200e\u200f\u202a-\u202e\u2066-\u2069\ufb1d-\ufdff\ufe70-\ufeff]")  # right to left


def changed_end(old: str, new: str) -> tuple[str, str]:
    """What to replace with what: everything from the first word that differs. Less to highlight, and nothing before it is touched."""
    n = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
    n = max(old.rfind(" ", 0, n), old.rfind("\n", 0, n)) + 1
    return old[n:], new[n:]


def can_reach(target: dict, words: str) -> bool:
    """Is this a window in which these words can be highlighted with Shift + Left, and pasted over without anything else changing? Several
    lines, for one, get a line break of their own in many editors on the web when they are pasted into the middle of one."""
    name = target.get("class", "")
    return bool(name and target.get("window")) and not (
        target.get("terminal") or target.get("xterm") or text.categorize(name, "") == "prompts" or _NOT_TEXT.search(name) or _NOT_TEXT_PAGE.search(target.get("title", ""))
        or "\n" in words or _OTHER_WAY.search(words) or len(words) > LONGEST or project.runs_a_terminal(target.get("pid", 0)))


def unsure(said: str, raw: str, personal: Personal) -> set[str]:
    """The words most likely to be wrong: ones that sounded a little like something from the dictionary, and names and rare words it doesn't have
    yet. With the invented people this found half of what they corrected, by marking two words in each dictation."""
    known = {t.word.lower() for t in personal.terms if t.trusted}
    out = {w for h in personal.fix(raw or said)[1] for w in WORD.findall(h.heard)}
    if text.is_english(said):
        for m in WORD.finditer(said):
            inside = re.search(r"[^\s.!?:]\s*$", said[:m.start()])
            name = inside and m[0][:1].isupper() and not re.match(r"I\b", m[0])
            if (name or not ordinary(m[0])) and m[0].lower() not in known:
                out.add(m[0])
    return {w.lower() for w in out if not w[0].isdigit()}


_ABBREVIATED = re.compile(r"\b(?:etc|vs|approx|[ap]\.m|e\.g|i\.e|Mr|Mrs|Ms|Dr|Prof|Jr|Sr|St|Inc|Ltd|Co|No)\.$")
_NO_SPACES = re.compile(r"[\u0e00-\u0eff\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff\uff00-\uffef]")  # Thai, Chinese and Japanese are written without
_LINE_BEGINS = re.compile(r"\s*(?:(?:[-*+\u2022\u2013]|\d+[.)]|[A-Za-z][.)]|\[[ xX]?\])\s*)*(?:@\S+\s*)*")  # with a mark of a list, or whom it's for


@lru_cache(maxsize=1)
def _capitals() -> frozenset[str]:
    """Everyday words that have a capital in the middle of a sentence, too, such as "london" and "i'll"."""
    return frozenset((Path(__file__).parent / "data/capitals-en.txt").read_text(encoding="utf-8").split())


def _small(word: str) -> bool:
    w = word.lower().replace("\u2019", "'")
    return word[1:] == word[1:].lower() and (w in _SMALL or common().get(w, 99999) < 15000 and w not in _capitals() and w.removesuffix("'s") not in _capitals())


def within(before: str) -> bool:
    """Is a sentence still going on there?"""
    line = before.rpartition("\n")[2]
    opened = line.rstrip().endswith('"') and line.count('"') % 2
    return not opened and bool(re.search(r"[\w,;)\]\"'\u2019\u201d%&]\s*$", line)) and not _LINE_BEGINS.fullmatch(line) and not _ABBREVIATED.search(line)


def without_spaces(letters: str) -> bool:
    return bool(_NO_SPACES.search(letters))


def fitting(said: str, before: str, after: str, instead: str = "", own=frozenset(), follows: bool = False) -> str:
    """Words said into a text that is there already: no capital and full stop of their own in the middle of a sentence, and a space where one is needed. `instead`: what they
    replace. `own`: words, in small letters, that the user writes with a capital. `follows`: they are a sentence of their own, and whoever asks has seen to how they begin."""
    said = said.strip()
    if not said or not instead and re.search(r"\w$", before) and re.match(r"\w", after) and not without_spaces(before[-1] + after[0]):
        return said  # inside of a word. Nobody wants that, so it's likely that the cursor is somewhere else
    line, rest, going_on = before.rpartition("\n")[2], after.partition("\n")[0].lstrip(), not follows and within(before)
    if rest and (rest[0] in ".!?,;:" or (going_on or not rest[0].isupper()) and not re.search(r"[.!?\n].*\S", said)) and not _ABBREVIATED.search(said) and not said.endswith(".."):
        said = said.removesuffix(".")
    first = WORD.match(said)
    if first and going_on and first[0][0].isupper() and first[0].lower() not in own and (text.is_english(f"{line} {said}") or first[0].lower() in _SMALL) and _small(first[0]):
        said = said[:1].lower() + said[1:]
    closed = re.search(r"[\w.,;:!?)\]}'\u2019\u201d%\u2026]$", line) or line.endswith('"') and not line.count('"') % 2
    gap = not follows and closed and re.match(r"[^\s.,;:!?)\]}%\u2026]", said) and not without_spaces(line[-1] + said[0])
    return (" " if gap else "") + said + (" " if re.match(r"[\w\"\u201c($\u20ac#@]", after) and not (after[0] == '"' and line.count('"') % 2) and not without_spaces(said[-1] + after[0]) and re.search(r"[\w.,;:!?)\"\u201d%]$", said) else "")


def thanks(words: list[str]) -> str:
    """The line for words that were learned just now. It says what is always true: a word can still be misheard in a way nobody has heard before."""
    if not words:
        return ""
    return f"Got it. LibreWispr listens for {' and '.join(words) if len(words) < 3 else f'{len(words)} new words'} now."


class _Marks(QSyntaxHighlighter):
    """Shows which words Tab goes to."""

    words: set[str] = set()

    def __init__(self, document):
        super().__init__(document)
        self.look = QTextCharFormat()
        self.look.setForeground(QColor("#FFDB80"))
        self.look.setFontUnderline(True)

    def highlightBlock(self, line: str) -> None:
        for m in WORD.finditer(line):
            if m[0].lower() in self.words:
                self.setFormat(m.start(), m.end() - m.start(), self.look)


class Fix(QObject):
    changed = Signal()
    opened = Signal()
    closed = Signal()
    put = Signal(str)  # words for the card, where its cursor is

    def __init__(self, hub):
        super().__init__(hub)
        self.hub, self.engine, self.store, self.config = hub, hub.engine, hub.store, hub.config
        self._id, self._text, self._raw = 0, "", ""
        self._unsure: set[str] = set()
        self._target: dict = {}   # what it was typed into
        self._front: dict = {}    # who had the keyboard before the card
        self._open = self._active = False
        self._marks = self._go = None
        self._wait = QTimer(self, interval=50, singleShot=True)
        self._wait.timeout.connect(self.open)
        self.engine.fixLast.connect(self.open)
        self.engine.card = self

    text = Property(str, lambda s: s._text, notify=changed)
    unsure = Property(int, lambda s: len(s._unsure), notify=changed)
    isOpen = Property(bool, lambda s: s._open, notify=changed)

    def _set_active(self, on: bool) -> None:
        self._active = on

    active = Property(bool, lambda s: s._open and s._active, _set_active, notify=changed)  # it has the keyboard

    @property
    def target(self) -> dict:
        """What is said into the card is meant for the same place as the text in it."""
        return self._target or self._front

    @Slot()
    def open(self) -> None:
        if self._open:  # the same key again
            return self.close()
        engine = self.engine
        if engine.recorder and not engine.free or engine.working:  # the text is still on its way
            return self._wait.start()
        found = engine.last_text()
        if not found:
            return engine.tell("There's nothing to put right yet")
        self._id, self._text, self._raw = found
        self._front = engine.desktop.focused() or {}
        self._target = engine.where(self._text)
        self._unsure = unsure(self._text, self._raw, self.store.personal())
        self._open, self._active = True, False
        self.changed.emit()
        self.opened.emit()

    @Slot(QQuickTextDocument)
    def mark(self, document: QQuickTextDocument) -> None:
        self._marks = self._marks or _Marks(document.textDocument())
        self._marks.words = self._unsure
        self._marks.rehighlight()

    @Slot(str, int, bool, result=list)
    def next(self, now: str, at: int, back: bool) -> list:
        """[from, to] of the next word LibreWispr wasn't sure of. Empty when there's no other one."""
        spots = [[m.start(), m.end()] for m in WORD.finditer(now) if m[0].lower() in self._unsure]
        return next((s for s in (reversed(spots) if back else spots) if (s[1] <= at if back else s[0] >= at)), [])

    def say(self, words: str) -> bool:
        """A dictation came in. True if the card has it."""
        if self.active:
            self.put.emit(words)
        return self.active

    @Slot(str, str, str, str, result=str)
    def fitting(self, said: str, before: str, after: str, instead: str) -> str:
        return fitting(said, before, after, instead)

    @Slot()
    def close(self) -> None:
        """After Enter, that's when it comes up again. Any earlier, and it would repeat in the window that has the keyboard next."""
        if self._open:
            self.left()
            self.engine.give_back(self._front)
            go, self._go = self._go, None
            if go:
                go()

    @Slot()
    def left(self) -> None:
        """The card goes, and the keyboard is somewhere else already."""
        self._open = self._active = False
        self.closed.emit()
        self.changed.emit()

    @Slot(str)
    def save(self, value: str) -> None:
        """Enter went down. Everything is done now but the last step."""
        value, old = value.strip(), self._text
        if not self._open or self._go or not value or value == old:
            return
        known = {t.word.lower() for t in self.store.personal().terms}
        learned, problem = self.hub.correct(self._id, old, value)
        line = problem or thanks([w for w in learned if w.lower() not in known])
        front = self._front

        def done(there: bool) -> None:
            if not there:
                self.engine.leave(value, line, front)
            elif line:
                self.engine.tell(line)
        self._go = self.engine.correct(old, value, done)
