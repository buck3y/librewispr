"""How one person likes things written: "BP" for "blood pressure", "2.8 mm", "the Claimant", "&".

A phone keyboard learns words. This learns what someone always changes. It compares what LibreWispr wrote with what the person made of it,
collects small replacements, and keeps only those that would have saved them more work than they'd have caused, in at least two different
dictations. No model is trained: a habit is one line that can be read, and deleted.

Numbers stand for any number: "number 42" -> "#42" teaches "number 7" -> "#7". Habits belong to a kind of text. Someone who writes "pt" in their
notes still writes "patient" to the patient's daughter.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from . import numbers
from .learn import _DAYS, alike, common, letters, sound

LONGEST = 6            # words on either side
MOST = 200             # habits
_DIGITS = re.compile(r"\d+(?:[.,:]\d+)*")
_EDGE = re.compile(r"^([(\[\"'“‘„]*)(.*?)([.,;:!?)\]\"'”’…]*)$", re.S)
_ENDS = re.compile(r"[.!?:…][\"'”’)]*$|\n")


_HUMS = set("um uh uhm umm er erm hm hmm mhm ah oh äh ähm ehm öh öhm euh eh".split())
_NUMBER_WORDS = set("zero one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion half point first second third fourth fifth sixth "
                    "seventh eighth ninth tenth null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf zwanzig dreißig vierzig fünfzig sechzig siebzig achtzig neunzig hundert tausend komma halb".split())


@dataclass(frozen=True)
class Habit:
    said: str                # "number <1>"
    typed: str               # "#<1>"
    kinds: tuple[str, ...]   # the kinds of text it belongs to
    fixed: int = 0           # dictations it would have put right, and made worse
    broke: int = 0

    def shown(self) -> tuple[str, str]:
        """For people, with some numbers filled in: "number 12" and "#12" """
        first = next((n for end, n in (("st", 21), ("nd", 22), ("rd", 23)) if f"<1>{end}" in self.said), 12)
        return tuple(re.sub(r"<(\d)>", lambda m: str(first + 22 * (int(m[1]) - 1)), t) or "(nothing)" for t in (self.said, self.typed))


@dataclass
class _Word:
    core: str      # without the punctuation around it
    before: str
    after: str
    start: bool    # the first of a sentence
    space: str     # what stood between the previous word and this one


def _words(text: str) -> list[_Word]:
    out, start = [], True
    for m in re.finditer(r"(\s*)(\S+)", text):
        before, core, after = _EDGE.match(m[2]).groups()
        if not core:  # nothing but punctuation: "?" on its own is a word
            before, core, after = "", m[2], ""
        elif m[2] in ("&", "?", "%"):
            before, core, after = "", m[2], ""
        # "ggf. noch" and "z. B. am": this full stop belongs to the word and doesn't end the sentence.
        rest = text[m.end():].lstrip()
        if after == "." and rest and (len(core) == 1 and core.isalpha() and core != "I" or rest[0].islower()):
            core, after = core + ".", ""
        if core.count("(") > core.count(")") and after[:1] == ")":  # "12(b)"
            core, after = core + ")", after[1:]
        out.append(_Word(core, before, after, start or "\n" in m[1], m[1]))
        start = bool(_ENDS.search(m[2])) and not core.endswith(".")
    return out


def _join(words: list[_Word]) -> str:
    return "".join(w.space + w.before + w.core + w.after for w in words)


def _same(word: _Word) -> str:
    """The word as it counts for a comparison: a capital that only starts a sentence doesn't."""
    c = word.core
    return c.lower() if word.start and c[1:] == c[1:].lower() else c


@lru_cache(maxsize=20000)
def _shape(core: str) -> tuple[str, tuple[str, ...]]:
    """"9.1a" -> "<>a", ("9.1",)"""
    found = tuple(_DIGITS.findall(core))
    return _DIGITS.sub("<>", core), found


def _pattern(said: list[str], typed: list[str]) -> tuple[str, str] | None:
    """The replacement with numbers taken out, or None if it can't be told which number goes where."""
    numbers: list[str] = []
    left = []
    for w in said:
        shape, found = _shape(w)
        for n in found:
            numbers.append(n)
            shape = shape.replace("<>", f"<{len(numbers)}>", 1)
        left.append(shape)
    right = []
    for w in typed:
        shape, found = _shape(w)
        for n in found:
            if numbers.count(n) != 1:
                return None
            shape = shape.replace("<>", f"<{numbers.index(n) + 1}>", 1)
        right.append(shape)
    return (" ".join(left), " ".join(right)) if len(numbers) <= 9 else None


class Habits:
    """What was learned, ready to use from any thread."""

    def __init__(self, habits: list[Habit] = ()):
        # The longest first, which gives the same on every device. One from elsewhere that puts in a number nobody said would be broken, so it's left out.
        self.all = sorted((h for h in habits if h.said.split() and set(re.findall(r"<\d>", h.typed)) <= set(re.findall(r"<\d>", h.said))), key=lambda h: (-len(h.said.split()), h.said, h.typed))
        self._said = [(h, h.said.split(), re.sub(r"<\d>", "<>", h.said.split()[0]).lower()) for h in self.all]

    def apply(self, text: str, kind: str) -> str:
        return _join(self._run(_words(text), kind)) if self.all and text else text

    def _run(self, words: list[_Word], kind: str | None) -> list[_Word]:
        shapes = [_shape(w.core)[0].lower() for w in words]
        for h, said, first in self._said:
            if first not in shapes or kind is not None and kind not in h.kinds:
                continue
            out: list[_Word] = []
            i = 0
            while i < len(words):
                new = _put(words[i:i + len(said)], said, h.typed) if shapes[i] == first else None
                out += [words[i]] if new is None else new
                i += 1 if new is None else len(said)
            words, shapes = out, [_shape(w.core)[0].lower() for w in out]
        return words


def _put(here: list[_Word], said: list[str], typed: str) -> list[_Word] | None:
    """`here` rewritten, or None if it isn't what was `said`."""
    if len(here) < len(said) or any(w.after or n.before or "\n" in n.space for w, n in zip(here, here[1:])):
        return None
    numbers: list[str] = []
    for w, s in zip(here, said):
        shape, found = _shape(w.core)
        if shape.lower() != re.sub(r"<\d>", "<>", s).lower():
            return None
        numbers += found
    new = re.sub(r"<(\d)>", lambda m: numbers[int(m[1]) - 1], typed).split()
    first, last = here[0], here[-1]
    if not new:  # something they never want: its punctuation goes with it
        return []
    if [w.core for w in here] == new:
        return None
    if first.start and first.core[:1].isupper() and new[0].isalpha() and new[0].islower():
        new[0] = new[0][0].upper() + new[0][1:]
    after = last.after
    if new[-1].endswith(".") and after.startswith("."):
        after = after[1:]
    return [_Word(c, first.before if i == 0 else "", after if i == len(new) - 1 else "", first.start and i == 0, first.space if i == 0 else " ") for i, c in enumerate(new)]


def _wrong(a: list[_Word], b: list[_Word]) -> int:
    """Words to change, add or take out."""
    x, y = [_same(w) for w in a], [_same(w) for w in b]
    row = list(range(len(y) + 1))
    for i, p in enumerate(x, 1):
        new = [i]
        for j, q in enumerate(y, 1):
            new.append(min(row[j] + 1, new[-1] + 1, row[j - 1] + (p != q)))
        row = new
    return row[-1]


def _lands(old: list[_Word], new: list[_Word], wanted: list[_Word]) -> bool:
    """Is everything it wrote just what the person wrote there? "once a day" -> "once BD" is fewer mistakes, and a wrong dose."""
    before, x, y = ({id(w) for w in old}, [_same(w) for w in new], [_same(w) for w in wanted])
    right = {i for m in SequenceMatcher(None, x, y, autojunk=False).get_matching_blocks() for i in range(m.a, m.a + m.size)}
    return all(i in right for i, w in enumerate(new) if id(w) not in before)


def _related(a: str, b: str) -> bool:
    """Is it the same word, written another way? A short form ("patient", "pt"), the same letters, or a sign. Staging and production, Thursday and Friday, and Marcus and Priya aren't."""
    dot = (a + b)[-1:] == "."  # "No."
    a, b = letters(re.sub(r"<\d>", "", a)), letters(re.sub(r"<\d>", "", b))
    if a == b or not a or not b:
        return True
    short, long = sorted((a, b), key=len)
    rest = iter(long)
    if short[0] == long[0] and (dot or len(long) > 3 and 3 * len(short) <= 2 * len(long) and (all(c in rest for c in short) or len(short) < 4 and short[:2] == long[:2] or short[1:] == "x")):  # "wk", "thx", and "hx" for history
        return True
    return not {a, b} <= _DAYS and alike(sound(a), sound(b)) >= 0.85


def _harmless(said: str, typed: str) -> bool:
    """Nothing that was said may disappear, and no number may change. Hesitations may go."""
    a, b = said.lower().split(), typed.lower().split()
    gone = Counter(a) - Counter(b)
    if not Counter(b) - Counter(a) and gone:  # only leaves something out
        return all(w in _HUMS for w in gone)
    if sorted(re.findall(r"<\d>", said)) != sorted(re.findall(r"<\d>", typed)):
        return False
    new = Counter(b) - Counter(a)
    if len(out := [w for w in a if w in gone]) == len(put := [w for w in b if w in new]) and not all(map(_related, out, put)):
        return False  # one word for another: they changed their mind, however often
    return not any(w in _NUMBER_WORDS or w.endswith("teen") for w in [*gone, *new])


def _proof(said: str, typed: str) -> int:
    """In how many dictations it has to have been right. The more ordinary a word, the more often it's meant as it stands."""
    if " " in said or "'" in said:
        return 2
    rank = common().get(said, 99999)
    return 6 if rank < 300 else 3 if rank < 2500 else 2


def _candidates(got: list[_Word], wanted: list[_Word]) -> set[tuple[str, str]]:
    """Every small replacement that would bring `got` closer to `wanted`."""
    x, y = [_same(w) for w in got], [_same(w) for w in wanted]
    out = set()

    def add(i1: int, i2: int, j1: int, j2: int) -> None:
        if not 0 < i2 - i1 <= LONGEST or j2 - j1 > LONGEST or any(w.after for w in got[i1:i2 - 1]):
            return
        p = _pattern([w.core.lower() for w in got[i1:i2]], y[j1:j2])
        if p and p[0] != p[1] and re.search(r"[^\W\d_]|%", re.sub(r"<\d>", "", p[0])) and _harmless(*p):
            out.add(p)

    for op, i1, i2, j1, j2 in SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        add(i1, i2, j1, j2)
        for a, b in ((1, 0), (0, 1), (1, 1)):  # with a neighbour, when it only makes sense next to it
            if i1 - a >= 0 and j1 - a >= 0 and i2 + b <= len(x) and j2 + b <= len(y) and x[i1 - a:i1] == y[j1 - a:j1] and x[i2:i2 + b] == y[j2:j2 + b]:
                add(i1 - a, i2 + b, j1 - a, j2 + b)
        if op == "replace" and i2 - i1 <= 12 and j2 - j1 <= 12:  # several changes side by side: any two halves, and any piece
            for i in range(i1, i2 + 1):
                for j in range(j1, j2 + 1):
                    add(i1, i, j1, j)
                    add(i, i2, j, j2)
                    for k in range(1, 4):
                        for m in range(1, 4):
                            if i + k <= i2 and j + m <= j2:
                                add(i, i + k, j, j + m)
    return out


@dataclass
class Example:
    """One dictation: what LibreWispr wrote before any habits, and what the person made of it."""
    kind: str
    got: str
    wanted: str
    corrected: bool
    raw: str = ""   # what was heard


class Earlier:
    """Dictations this person has corrected. The most similar ones go along with a new one, so that the clean-up model sees how they like it."""
    LONGEST = 80   # words: long ones cost time and teach little

    def __init__(self, rows: list[Example] = ()):
        self.rows = [e for e in rows if e.corrected and e.raw and len(e.raw.split()) <= self.LONGEST]
        self._words = [set(re.findall(r"\w+", e.raw.lower())) for e in self.rows]
        self._seen = Counter(w for ws in self._words for w in ws)

    def like(self, raw: str, kind: str, n: int = 3) -> list[tuple[str, str]]:
        """[(what was heard, what they wanted)]. Rare words in common count most, and the same kind of text."""
        mine = set(re.findall(r"\w+", raw.lower()))
        worth = [(sum(1 / (1 + self._seen[w]) ** 0.5 for w in mine & ws) / (len(ws) + 5) ** 0.3 + 0.6 * (e.kind == kind), i)
                 for i, (e, ws) in enumerate(zip(self.rows, self._words))]
        return [(self.rows[i].raw, self.rows[i].wanted) for _, i in sorted(sorted(worth, reverse=True)[:n])]


def made_up(raw: str, clean: str, seen: str) -> list[str]:
    """Numbers and unusual words in the answer that come from what the model was shown besides this dictation (`seen`: the person's words, and earlier dictations),
    and that sound like nothing in it. A figure counts as said if its number was: "five minutes" is where the 5 comes from, and not GPT-5. "75 mg" must never become the "30 mg" of last week, nor a medicine misheard become another one."""
    said = re.findall(r"[^\W_]+", raw.lower())
    shown = set(re.findall(r"[^\W_]+", seen.lower()))
    near = [sound(" ".join(said[i:i + n])) for n in (1, 2, 3) for i in range(len(said) - n + 1)]
    figures = "".join((*numbers.said(raw), *numbers.days(raw)))
    out = []
    for w in re.findall(r"[^\W_]+", clean.lower()):
        if w in said or w not in shown or any(c.isdigit() for c in w) and re.sub(r"\D", "", w) in figures:
            continue
        if any(c.isdigit() for c in w) or len(w) > 3 and common().get(w, 99999) >= 1000 and not any(s[:3] == w[:3] for s in said) and max((alike(sound(w), s) for s in near), default=0) < 0.6:
            out.append(w)
    return out


def learn(examples: list[Example], known: list[Habit] = (), never: set[tuple[str, str]] = frozenset(), stopped=lambda: False, eager: int = 0) -> list[Habit]:
    """The replacements that would have saved this person the most work.

    `known` ones stay, except where the person has been undoing them. Then one at a time: the best one is added, and the rest is
    looked at again with that one in place. `eager`: with that much less proof."""
    def proof(p: tuple[str, str]) -> int:
        return _proof(*p) - eager

    def refused(said: str, typed: str) -> bool:
        """Deleted by the person, alone or with a neighbour."""
        return any(f" {a} " in f" {said} " and f" {b} " in f" {typed} " or f" {said} " in f" {a} " and typed == b for a, b in never)

    rows = [[e.kind, _words(e.got), _words(e.wanted)] for e in examples if e.corrected]
    others = [(e.kind, _words(e.got), _words(e.wanted)) for e in examples if not e.corrected]
    where: dict[str, list[int]] = defaultdict(list)     # first word -> dictations with it
    where_not: dict[str, list[int]] = defaultdict(list)
    for index, source in ((where, rows), (where_not, others)):
        for n, r in enumerate(source):
            for s in {_shape(w.core)[0].lower() for w in r[1]}:
                index[s].append(n)
    found: Counter = Counter()
    for _, got, wanted in rows:
        if stopped():
            return list(known)
        found.update(_candidates(got, wanted))
    options = {p for p, n in found.items() if n >= proof(p) and not refused(*p)}
    wrong = [_wrong(r[1], r[2]) for r in rows]

    def seen(said: str, typed: str, saved: Counter | None = None) -> tuple[Counter, Counter]:
        """By kind of text: the corrected dictations it puts right, and the ones it makes worse."""
        one, fixed, broke = Habits([Habit(said, typed, ())]), Counter(), Counter()
        first = re.sub(r"<\d>", "<>", said.split()[0]).lower()
        for n in where.get(first, ()):
            kind, got, wanted = rows[n]
            new = one._run(got, None)
            if len(new) == len(got) and all(a.core == b.core for a, b in zip(new, got)):
                continue
            d = wrong[n] - _wrong(new, wanted)
            (fixed if d > 0 and _lands(got, new, wanted) else broke)[kind] += 1
            if saved is not None:
                saved[kind] += d
        return fixed, broke

    def weigh(p: tuple[str, str]) -> tuple[int, Habit | None]:
        saved: Counter = Counter()
        fixed, broke = seen(*p, saved)
        kinds = [k for k in fixed if fixed[k] > 5 * broke[k]]
        if sum(fixed[k] for k in kinds) < proof(p):
            return 0, None
        # Dictations that weren't corrected prove little, because nobody corrects everything. But if someone leaves it far more often than not, they don't mind.
        left, one = Counter(), Habits([Habit(*p, ())])
        first = re.sub(r"<\d>", "<>", p[0].split()[0]).lower()
        for n in where_not.get(first, ()):
            kind, got, wanted = others[n]
            if kind in kinds and _wrong(one._run(got, None), wanted) > _wrong(got, wanted):
                left[kind] += 1
        kinds = [k for k in kinds if left[k] <= 8 * fixed[k]]
        if sum(fixed[k] for k in kinds) < proof(p):
            return 0, None
        return sum(saved[k] for k in kinds), Habit(*p, tuple(sorted(kinds)), sum(fixed[k] for k in kinds), sum(broke[k] for k in kinds))

    def weigh_all(ps) -> dict:
        out = {}
        for p in ps:
            if stopped():  # somebody is back, and wants the computer
                return {}
            out[p] = weigh(p)
        return out

    def put_in_place(h: Habit) -> None:
        done = Habits([h])
        for n, r in enumerate(rows):
            new = done._run(r[1], r[0])
            if [w.core for w in new] != [w.core for w in r[1]]:
                r[1], wrong[n] = new, _wrong(new, r[2])
                for s in {_shape(w.core)[0].lower() for w in new}:
                    if n not in where[s]:
                        where[s].append(n)

    chosen: list[Habit] = []
    for h in sorted(known, key=lambda h: -len(h.said.split())):
        if refused(h.said, h.typed):
            continue
        fixed, broke = seen(h.said, h.typed)
        # The dictations it was learned from may have been deleted since. Only what speaks against it can take it away.
        if kinds := tuple(k for k in h.kinds if 5 * broke[k] < max(h.fixed, 1) and 2 * broke[k] <= fixed[k] + 1):
            h = Habit(h.said, h.typed, tuple(sorted({*kinds, *(k for k in fixed if fixed[k] > 5 * broke[k])})), max(h.fixed, sum(fixed.values())), sum(broke[k] for k in kinds))
            chosen.append(h)
            put_in_place(h)
    options -= {(h.said, h.typed) for h in chosen}
    scores, stale = weigh_all(options), False
    while scores and len(chosen) < MOST and not stopped():
        # The most words saved; of equals, the one that says it in fewer words.
        p = max(scores, key=lambda p: (scores[p][0], -len(p[0].split()) - len(p[1].split()), -p[0].count("<"), p))
        saved, habit = scores[p]
        if not habit or saved < 2:
            if not stale:
                break
            scores, stale = weigh_all(scores), False  # what is in place by now may have cleared the way for others
            continue
        # Things changed since it was weighed: look again before believing it.
        now = weigh(p)
        if now != scores[p]:
            scores[p] = now
            continue
        chosen.append(habit)
        del scores[p]
        put_in_place(habit)
        stale = True
    return chosen


def errors(habits: Habits, examples: list[Example]) -> int:
    """Words the person would still have had to change by hand."""
    return sum(_wrong(_words(habits.apply(e.got, e.kind)), _words(e.wanted)) for e in examples)
