"""Learning how one person talks: the words they use, and what those get misheard as.

It works like a phone keyboard's autocorrect, with sound in place of finger positions. For each stretch
of one to three heard words and each word this person is known to use, it asks:

  how alike do they sound?  x  how often does this person say it, and near which other words?
                            x  has it been misheard like this before?
  against: how ordinary is what was heard, taken as it is?

Clear winners are put right on the spot, with any speech model and no language model. Maybes are passed
to the clean-up model as hints, because it can see whether they make sense. Everything stays in the
local database, and the keyboard is never watched: it learns from finished dictations, from corrections
made in the History list, and from folders of the user's own writing if they choose one.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

SURE, MAYBE = 0.86, 0.30  # confidence to correct outright, and to suggest to the clean-up model
_SMALL = set("a an the to of and or is are was in on at it its i my we you he she they this that for with be as so but if then".split())
WORD = re.compile(r"[^\W_]+(?:[’'.\-][^\W_]+)*", re.UNICODE)


@lru_cache(maxsize=1)
def common() -> dict[str, int]:
    """Everyday English words and their frequency rank."""
    lines = (Path(__file__).parent / "data/common-en.txt").read_text(encoding="utf-8").split()
    return {w: i for i, w in enumerate(lines)}


def ordinary(word: str) -> bool:
    w = word.lower().replace("’", "'")
    return w in common() or w.removesuffix("'s") in common() or (w.endswith("s") and w[:-1] in common()) or not re.search(r"[a-z]", w)


def everydayness(word: str) -> float:
    """1 for words everyone says, falling towards 0 for ones that are in the dictionary but rarely said."""
    w = word.lower().replace("’", "'")
    rank = min((common().get(x, 99999) for x in (w, w.removesuffix("'s"), w[:-1] if w.endswith("s") else w)))
    return 0.0 if rank == 99999 and not ordinary(word) else max(0.1, min(1.0, 1 - (rank - 1500) / 18000))


# --- how words sound -------------------------------------------------------------------------------------

_SOUNDS = [(re.compile(a), b) for a, b in [
    (r"[^a-z]", ""), (r"^(?:kn|gn|pn)", "n"), (r"^wr", "r"), (r"^ps", "s"), (r"^x", "s"), (r"^gh", "g"), (r"ght", "t"), (r"ph", "f"), (r"gh", ""),
    (r"tch|ch", "C"), (r"sch", "sk"), (r"sh|ti(?=on)|ci(?=an|ou)", "S"), (r"th", "0"), (r"dge|dj|j", "J"), (r"qu|qw|q", "kw"), (r"ck", "k"), (r"x", "ks"),
    (r"c(?=[eiy])", "s"), (r"c", "k"), (r"z", "s"), (r"wh", "w"), (r"mb$", "m"), (r"(?<=[aeiouy])r?h", ""),
    (r"ee|ea|ie|ei|ey|y$|i$", "I"), (r"oo|ou|ew|ue|u", "U"), (r"ai|ay|a(?=[^aeiou]e$)", "E"), (r"aw|au|al(?=[kl])|o", "O"), (r"(?<=[a-zA-Z0])e$", ""), (r"y", "I"), (r"i", "I"),
    (r"(.)\1+", r"\1")]]
_VOWELS = set("aeIUEO")
_NEAR = {frozenset(p) for p in ("bp", "dt", "gk", "vf", "sS", "CS", "CJ", "mn", "0t", "0f", "wv", "lr", "0s", "Jg")}


@lru_cache(maxsize=20000)
def sound(words: str) -> str:
    """A rough spelling of the pronunciation: "Quen" and "Qwen" both become "kwen"."""
    s = words.lower()
    for rx, to in _SOUNDS:
        s = rx.sub(to, s)
    return s


def _swap(a: str, b: str) -> float:
    if a == b:
        return 0
    if a in _VOWELS and b in _VOWELS:
        return 0.35
    return 0.5 if frozenset((a, b)) in _NEAR else 1 if (a in _VOWELS) == (b in _VOWELS) else 1.2


@lru_cache(maxsize=50000)
def alike(a: str, b: str) -> float:
    """0 to 1: how alike two sound() strings are."""
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    drop = [0.4 if c in _VOWELS else 0.6 if c in "hw" else 0.9 for c in b]
    row = [0.0]
    for d in drop:
        row.append(row[-1] + d)
    for ca in a:
        cut = 0.4 if ca in _VOWELS else 0.6 if ca in "hw" else 0.9
        new = [row[0] + cut]
        for j, cb in enumerate(b):
            new.append(min(row[j] + _swap(ca, cb), row[j + 1] + cut, new[j] + drop[j]))
        row = new
    return max(0.0, 1 - row[-1] / (0.72 * max(len(a), len(b))) * 0.8)


# --- one person's words ------------------------------------------------------------------------------------

@dataclass
class Term:
    word: str
    sounds: list[str] = field(default_factory=list)  # spellings the user says it gets misheard as
    uses: int = 0
    near: dict[str, int] = field(default_factory=dict)  # words that tend to be close by
    trusted: bool = True  # added or confirmed by the user, or found in their own writing

    def __post_init__(self):
        self.sound = sound(self.word)
        self.plain = re.sub(r"[^a-z0-9]", "", self.word.lower())


@dataclass
class Hint:
    heard: str
    word: str
    sure: float


class Personal:
    """A snapshot of everything learned, safe to use from any thread."""

    def __init__(self, terms: list[Term] = (), confusions: dict[tuple[str, str], int] | None = None):
        self.terms = list(terms)
        self.confusions = confusions or {}
        self._by_start: dict[str, list[Term]] = defaultdict(list)
        self._plain: dict[str, Term] = {}
        self._known: dict[str, list[tuple[Term, int]]] = defaultdict(list)
        for t in self.terms:
            if t.sound:
                self._by_start[self._start(t.sound)].append(t)
            self._plain.setdefault(t.plain, t)
            for s in t.sounds:
                self._known[s.lower()].append((t, 1))
        words = {t.word: t for t in self.terms}
        for (heard, typed), n in self.confusions.items():
            self._known[heard].append((words.get(typed) or Term(typed), n))

    @staticmethod
    def _start(s: str) -> str:
        c = next((c for c in s if c not in _VOWELS), "")
        return {"p": "b", "t": "d", "k": "g", "f": "v", "S": "s", "C": "s", "J": "s", "0": "d", "n": "m", "w": "g" if s[:1] in "kg" else "w"}.get(c, c)

    def _score(self, heard: list[str], term: Term, around: set[str], misheard: int) -> float:
        """Probability that `heard` was really `term`."""
        joined = " ".join(heard).lower()
        like = alike(sound(re.sub(r"[’']s$", "", joined)), term.sound)
        if any(joined == s.lower() for s in term.sounds):
            return 1.0
        if like < 0.6 and not misheard:
            return 0.0
        x = 16 * (like - 0.82) + 0.55 * math.log1p(term.uses) + (0.7 if term.trusted else -0.8)
        x += 4.6 * math.log1p(misheard) if misheard > 0 else 3.0 * misheard
        total = sum(term.near.values())
        if total:
            x += 2.2 * min(1.0, 3 * sum(term.near.get(w, 0) for w in around) / total)
        # What was heard may simply be right. The more ordinary it is, the more evidence it takes.
        x -= (4.6 if len(heard) == 1 else 3.6) * min(everydayness(w) for w in heard)
        if len(term.plain) <= 3:
            x -= 2.0
        return 1 / (1 + math.exp(-x))

    def fix(self, said: str) -> tuple[str, list[Hint]]:
        """Put sure mishearings right; return the text and the maybes."""
        if not self.terms and not self.confusions:
            return said, []
        # Paths, addresses, flags and handles are exact: ~/.config/ghostty must not become ~/.config/Ghostty.
        spots = [m for m in WORD.finditer(said) if not re.search(r"[/\\@_~$#=.\-]$", said[:m.start()]) and not re.match(r"[/\\@_=]|[.:]\w", said[m.end():])]
        # The same for paths said out loud: "tilde slash dot config slash ghostty".
        said_path = {i + d for i, m in enumerate(spots) if m.group().lower() in ("slash", "backslash", "underscore", "tilde") for d in (-1, 0, 1)}
        spots = [m for i, m in enumerate(spots) if i not in said_path]
        tokens = [m.group() for m in spots]
        around_all = [w.lower() for w in tokens]
        found: list[tuple[float, int, int, Term]] = []
        for i in range(len(tokens)):
            for n in (1, 2, 3):
                if i + n > len(tokens) or n > 1 and re.search(r"[.!?,;:\n]", said[spots[i + n - 2].end():spots[i + n - 1].start()]):
                    break
                heard = tokens[i:i + n]
                key = " ".join(heard).lower()
                same = self._plain.get(re.sub(r"[^a-z0-9]", "", key))
                if same and " ".join(heard) == same.word:
                    found.append((2.0, i, n, same))  # already right: also shields it from other terms
                    continue
                if same and (n == 1 and not ordinary(key) or n == len(same.word.split()) and not ordinary(same.word)):
                    found.append((1.5, i, n, same))  # only capitals, hyphens or spaces differ
                    continue
                if n > 1 and (heard[0].lower() in _SMALL or heard[-1].lower() in _SMALL) and key not in self._known:
                    continue  # "a Lama swap": the "a" isn't part of the name
                around = set(around_all[max(0, i - 8):i] + around_all[i + n:i + n + 8])
                options: dict[int, tuple[Term, int]] = {id(t): (t, c) for t, c in self._known.get(key, [])}
                snd, digits = sound(re.sub(r"[’']s$", "", key)), re.sub(r"\D", "", key)
                for t in self._by_start.get(self._start(snd), []) if snd else []:
                    if abs(len(t.sound) - len(snd)) <= 2 + len(snd) // 4 and digits == re.sub(r"\D", "", t.word):  # digits have no sound here: "8 GB" isn't "1 GB"
                        options.setdefault(id(t), (t, 0))
                best = sorted(((self._score(heard, t, around, c), t) for t, c in options.values()), key=lambda b: -b[0])
                if best and best[0][0] >= MAYBE:
                    p, t = best[0]
                    if len(best) > 1 and best[1][0] > p - 0.05 and p < 1:
                        p = min(p, SURE - 0.01)  # two words fit about equally well: don't guess
                    found.append((p, i, n, t))
        taken: set[int] = set()
        edits: list[tuple[int, int, str]] = []
        hints: list[Hint] = []
        for p, i, n, t in sorted(found, key=lambda f: (-f[0], -f[2])):
            if taken & set(range(i, i + n)):
                continue
            taken |= set(range(i, i + n))
            start, end = spots[i].start(), spots[i + n - 1].end()
            if said[start:end] == t.word:
                continue
            if p >= SURE:
                tail = "'s" if re.search(r"[’']s$", said[start:end]) and not t.word.endswith("'s") else ""
                edits.append((start, end, t.word + tail))
            else:
                hints.append(Hint(said[start:end], t.word, round(p, 2)))
        for start, end, new in sorted(edits, reverse=True):
            said = said[:start] + new + said[end:]
        return said, hints

    def often(self, limit: int = 150) -> list[str]:
        """The words to listen for: those they use most."""
        return [t.word for t in sorted(self.terms, key=lambda t: (-t.uses, not t.trusted, t.word))[:limit]]

    def relevant(self, said: str, limit: int = 40) -> list[str]:
        """The vocabulary worth mentioning to the clean-up model for this text."""
        low = said.lower()
        ranked = sorted(self.terms, key=lambda t: (t.word.lower() not in low, not t.trusted, -t.uses, t.word.lower()))
        return [t.word for t in ranked[:limit]]


# --- learning ----------------------------------------------------------------------------------------------

def corrections(before: str, after: str) -> list[tuple[str, str]]:
    """[(heard, typed)] for changes that look like a misheard word, not a change of mind."""
    a, b = WORD.findall(before), WORD.findall(after)
    out: list[tuple[str, str]] = []

    def pair(xs: list[str], ys: list[str]) -> None:
        heard, typed = " ".join(xs), " ".join(ys)
        if len(xs) == len(ys) > 1:  # several changes side by side, unless together they form one name
            each = [x.lower() == y.lower() or alike(sound(x), sound(y)) >= 0.55 for x, y in zip(xs, ys)]
            name = all(x[:1].isupper() for x in xs) or all(y[:1].isupper() for y in ys)
            if not all(each) or not name:
                for x, y in zip(xs, ys):
                    if x.lower() != y.lower():
                        pair([x], [y])
                return
        if len(xs) <= 3 and len(ys) <= 3 and alike(sound(heard), sound(typed)) >= 0.55:
            out.append((heard.lower(), typed))

    # Runs of changed words. New capitals next to a changed word belong to it: "cloud code", "Claude Code".
    xs: list[str] = []
    ys: list[str] = []
    changed = False
    for op, i1, i2, j1, j2 in SequenceMatcher(None, [w.lower() for w in a], [w.lower() for w in b], autojunk=False).get_opcodes():
        if op != "equal":
            xs, ys, changed = xs + a[i1:i2], ys + b[j1:j2], True
            continue
        for x, y in zip(a[i1:i2], b[j1:j2]):
            if x != y:
                xs, ys, changed = [*xs, x], [*ys, y], changed or y not in (y.lower(), y.capitalize())
                continue
            if changed and xs and ys:
                pair(xs, ys)
            xs, ys, changed = [], [], False
    if changed and xs and ys:
        pair(xs, ys)
    return out


def unusual(text: str) -> list[str]:
    """Words in a finished text that aren't everyday English: names, products, jargon."""
    words = WORD.findall(text)
    odd = [w for w in words if not ordinary(w) and 3 <= len(w) <= 24 and sum(c.isdigit() for c in w) <= 2 and not re.search(r"\.\w{2,4}$|’|'", w)]
    return [] if len(odd) > max(3, 0.45 * len(words)) else odd  # probably another language


def study(folder: Path, limit: int = 400, max_files: int = 4000, stopped=lambda: False) -> list[tuple[str, int]]:
    """Find the unusual words in a folder of the user's own writing. [(word, times used)]"""
    seen: dict[str, Counter] = defaultdict(Counter)
    files: Counter = Counter()
    phrases: Counter = Counter()
    count = 0
    for path in sorted(folder.rglob("*")):
        if stopped() or count >= max_files:
            break
        if path.suffix.lower() not in (".md", ".txt", ".org", ".rst", ".tex", ".markdown") or any(p.startswith((".", "node_modules", "__")) for p in path.relative_to(folder).parts):
            continue
        try:
            if path.stat().st_size > 2_000_000:
                continue
            body = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        count += 1
        body = re.sub(r"(?s)```.*?```|`[^`\n]*`|https?://\S+|\S+@\S+|<[^>\n]+>|\[\[|\]\]", " ", body)
        here = Counter(w for w in WORD.findall(body) if 3 <= len(w) <= 24 and not ordinary(w) and not re.search(r"\d.*\d.*\d|^\d|\.\w{2,4}$|['’]", w))
        for w, n in here.items():
            seen[w.lower()][w] += n
        files.update({w.lower() for w in here})
        phrases.update(m.group() for m in re.finditer(r"(?<=[a-z,] )[A-Z][a-z]+ [A-Z][a-zA-Z]+\b", body))
    out = []
    for low, forms in seen.items():
        total = sum(forms.values())
        if total >= 3 and (files[low] >= 2 or total >= 5):
            best, n = forms.most_common(1)[0]
            if best.isupper() and len(best) > 5 or not re.search(r"[aeiouyAEIOUY]", best) and not best.isupper():
                continue
            out.append((best, total, files[low]))
    out += [(p, n, 2) for p, n in phrases.items() if n >= 4 and not all(ordinary(w) and common().get(w.lower(), 0) < 800 for w in p.split())]
    out.sort(key=lambda t: -(math.log1p(t[1]) * (1 + math.log1p(t[2]))))
    return [(w, n) for w, n, _ in out[:limit]]
