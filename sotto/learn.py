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
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import accumulate
from pathlib import Path

SURE, MAYBE = 0.86, 0.30  # confidence to correct outright, and to suggest to the clean-up model
_SMALL = set("a an the to of and or is are was in on at it its i my we you he she they this that for with be as so but if then".split())
WORD = re.compile(r"[^\W_]+(?:[’'.\-][^\W_]+)*", re.UNICODE)


# Everyday words, too, though the list doesn't have them. Without this, Mr. Bach took the place of "biatch", and what somebody swears often went into the dictionary.
_SWEARS = """fuckery fuckton fuckup fuckups fuckface fucktard unfuck unfucked motherfuckin mofo clusterfuck shittier shittiest shitted shat shitload shitshow shitstorm shitfaced shithead shitheads shithole bullshitting bullshitter
bullshits horseshit batshit dipshit apeshit bitched biatch biotch asshat asswipe dumbasses jackasses badasses smartass arses arsehole arseholes arsed goddamned goddammit goddamnit dickheads dickish cocksucker twats wank wanker wankers
wanking tosser tossers buggered bellend knobhead craps crapped pisser douchebag douchebags stfu omfg turds""".split()


@lru_cache(maxsize=1)
def common() -> dict[str, int]:
    """Everyday English words and their frequency rank."""
    lines = (Path(__file__).parent / "data/common-en.txt").read_text(encoding="utf-8").split()
    return dict.fromkeys(_SWEARS, 1500) | {w: i for i, w in enumerate(lines)}


@lru_cache(maxsize=1)
def names() -> frozenset[str]:
    """Those of them that are only ever somebody's name: "sarah", but not "mark"."""
    return frozenset((Path(__file__).parent / "data/names-en.txt").read_text(encoding="utf-8").split())


def ordinary(word: str) -> bool:
    w = word.lower().replace("’", "'")
    return w in common() or w.removesuffix("'s") in common() or (w.endswith("s") and w[:-1] in common()) or not re.search(r"[a-z]", w)


def everydayness(word: str) -> float:
    """1 for words everyone says, falling towards 0 for ones that are in the dictionary but rarely said."""
    w = word.lower().replace("’", "'")
    rank = min((common().get(x, 99999) for x in (w, w.removesuffix("'s"), w[:-1] if w.endswith("s") else w)))
    return 0.0 if rank == 99999 and not ordinary(word) else max(0.1, min(1.0, 1 - (rank - 1500) / 18000))


def everyday(word: str) -> bool:
    return ordinary(word) and everydayness(word) > 0.3


# Of the most frequent English words, those that people also say in German, French, Spanish, Italian, Portuguese or Dutch.
_SHARED = set("""a i is on was as not or so me will no were also see do in an am all man had come part state son during under party team service public real national general local power music name war hand
art still last best set game city video after over we of for at men per control social area court fact person problem office university level home open water week case point place change long large live line
order run full final post person minute story four hard given early mean video t m d plan force american mind age use made did die little center""".split())


@lru_cache(maxsize=1)
def _english() -> frozenset[str]:
    return frozenset(w for w, rank in common().items() if rank < 400 and w not in _SHARED) | set("ask asked send sent talk write wrote meet met bring buy hear speak fix hey hello dear sorry".split())


def english(text: str, least: int = 3) -> bool:
    """Certainly English, and at least so many words? Only then does a word that isn't in the list of everyday ones stand out."""
    words = [w.lower().replace("’", "'") for w in WORD.findall(text)]
    return len(words) >= least and any(w in _english() for w in words) and sum(map(ordinary, words)) >= 0.5 * len(words)


# --- how words sound -------------------------------------------------------------------------------------

_SOUNDS = [(re.compile(a), b) for a, b in [
    (r"[^a-z]", ""), (r"^(?:kn|gn|pn)", "n"), (r"^wr", "r"), (r"^ps", "s"), (r"^x", "s"), (r"^gh", "g"), (r"ght", "t"), (r"ph", "f"), (r"gh", ""), (r"ch(?=[lr])", "k"), (r"(?<!g)g(?=y)", "J"),
    (r"sch(?=[mnlrw]|er|e$)", "S"), (r"sch", "sk"), (r"tch|ch", "C"), (r"sh|ti(?=on)|ci(?=an|ou)", "S"), (r"th", "0"), (r"dge|dj|j", "J"), (r"qu|qw|q", "kw"), (r"ck", "k"), (r"x", "ks"),
    (r"c(?=[eiy])", "s"), (r"c", "k"), (r"z", "s"), (r"wh", "w"), (r"mb$", "m"), (r"dt(?![aeiouy])", "t"), (r"mps", "ms"), (r"(?<=[aeiouy])r?h", ""),
    (r"ee|ea|ie|ei|ey|y$|i$", "I"), (r"oo|ou|ew|ue|u", "U"), (r"ai|ay|a(?=[^aeiou]e$)", "E"), (r"aw|au|al(?=k|l(?![aeiouy]))|o", "O"), (r"(?<=[a-zA-Z0])e$", ""), (r"y", "I"), (r"i", "I"),
    (r"(.)\1+", r"\1")]]
# Names that aren't said the way they are written, in letters that are.
_SAID = dict(pair.split("=") for pair in (
    "aisling=ashling aoife=eefa caoimhe=keeva ciara=keera eoin=owen niamh=neeve saoirse=sersha siobhan=shivon tadhg=tiger sean=shawn shaun=shawn sinead=shinaid seamus=shaymus geoff=jeff geoffrey=jeffrey graham=gram graeme=gram "
    "hugh=hew huw=hew isaac=izak louis=lewis rhys=reese stephen=steven rachael=rachel gene=jean jean=jeen xavier=zavier joaquin=wakeen juan=wan jose=hosay jorge=horhay javier=havier ximena=himena jimena=himena "
    "nicholas=nicolas zoe=zoey nguyen=win nietzsche=neecha leicester=lester worcester=wooster gloucester=gloster edinburgh=edinburra").split())
_VOWELS = set("aeIUEO")
_ALONE = str.maketrans({"ß": "ss", "ł": "l", "đ": "d", "ø": "o", "æ": "ae", "œ": "oe", "ı": "i", "ð": "d", "þ": "th"})  # letters that aren't another one with an accent
_NEAR = {frozenset(p) for p in ("bp", "dt", "gk", "vf", "sS", "CS", "CJ", "mn", "0t", "0f", "wv", "lr", "0s", "Jg")}


def _without_accents(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t.lower().translate(_ALONE)) if not unicodedata.combining(c))


def letters(words: str, accents: bool = False) -> str:
    """Only the letters and digits, to find a word however it was written: "llama-swap" and "Llama Swap" are "llamaswap", and "Noé" is "noe", not "no"."""
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", words.lower()) if accents else _without_accents(words))


@lru_cache(maxsize=20000)
def sound(words: str) -> str:
    """A rough spelling of the pronunciation: "Quen" and "Qwen" both become "kwen"."""
    s = _without_accents(words)
    s = re.sub(r"[a-z]+", lambda m: _SAID.get(m[0], m[0]), s)
    for rx, to in _SOUNDS:
        s = rx.sub(to, s)
    return s


@lru_cache(maxsize=2000)
def _swap(a: str, b: str) -> float:
    if a == b:
        return 0
    if a in _VOWELS and b in _VOWELS:
        return 0.35
    return 0.5 if frozenset((a, b)) in _NEAR else 1 if (a in _VOWELS) == (b in _VOWELS) else 1.2


def _drop(c: str) -> float:
    return 0.4 if c in _VOWELS else 0.6 if c in "hw" else 0.9


def _next(row: list[float], c: str, b: str, drop: list[float]) -> list[float]:
    """One line of the table that tells how far two sounds are apart: after one more letter, c."""
    cut = _drop(c)
    new = [row[0] + cut]
    for j, cb in enumerate(b):
        new.append(min(row[j] + _swap(c, cb), row[j + 1] + cut, new[j] + drop[j]))
    return new


@lru_cache(maxsize=50000)
def alike(a: str, b: str) -> float:
    """0 to 1: how alike two sound() strings are."""
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    drop = [_drop(c) for c in b]
    row = [0.0, *accumulate(drop)]
    for c in a:
        row = _next(row, c, b, drop)
    return max(0.0, 1 - row[-1] / (0.72 * max(len(a), len(b))) * 0.8)


class Sounds:
    """Thousands of sound() strings, to find the few that are alike without comparing each one. In alphabetical order they share their beginnings, and most are out after two or three letters."""

    def __init__(self, sounds):
        self.all = sorted(set(sounds))

    def like(self, a: str, least: float, longer: int) -> list[str]:
        """Those for which alike() may be `least`, and that are at most `longer` letters longer or shorter."""
        def far(n: int) -> float:
            return (1 - least) * 0.9 * max(len(a), n) + 1e-9
        drop = [_drop(c) for c in a]
        rows, before, out, i = [[0.0, *accumulate(drop)]], "", [], 0
        while i < len(self.all):
            b, i = self.all[i], i + 1
            if abs(len(b) - len(a)) > longer:
                continue
            n = next((k for k, (x, y) in enumerate(zip(before, b)) if x != y), min(len(before), len(b)))
            del rows[n + 1:]
            for k in range(n, len(b)):
                rows.append(_next(rows[-1], b[k], a, drop))
                if min(rows[-1]) > far(len(a) + longer):  # nothing that begins like this
                    i = bisect_right(self.all, b[:k + 1] + "\uffff", i)
                    break
            else:
                if rows[-1][-1] <= far(len(b)):
                    out.append(b)
            before = b[:len(rows) - 1]
        return out


# --- one person's words ------------------------------------------------------------------------------------

@dataclass
class Term:
    word: str
    sounds: list[str] = field(default_factory=list)  # spellings the user says it gets misheard as
    uses: int = 0
    near: dict[str, int] = field(default_factory=dict)  # words that tend to be close by
    trusted: bool = True  # added or confirmed by the user, or found in their own writing
    passing: bool = False  # only for one dictation, see names_in

    def __post_init__(self):
        self.sound = sound(self.word)
        self.plain = letters(self.word)
        self.short = len(re.sub(r"[^a-z0-9]", "", self.word.lower())) <= 3
        self.heard = {" ".join(s.lower().split()) for s in self.sounds}


# After these comes a person, or something that is spoken to like one: "ask cloud to fix it", but not "upload it to the cloud".
_ADDRESSED = set("ask asked asking tell told telling hey hi hello dear thank thanks remind reminded email emailed text texted message messaged met invite invited".split())


@dataclass
class Hint:
    heard: str
    word: str
    sure: float


class Personal:
    """A snapshot of everything learned, safe to use from any thread."""

    def __init__(self, terms: list[Term] = (), confusions: dict[tuple[str, str], int] | None = None, same: list[tuple[str, str]] = ()):
        own = {t.word.lower() for t in terms if t.trusted}
        self.terms = [t for t in terms if t.trusted or t.passing or t.word.lower() not in own]  # "Kaspian" was added, and "kaspian" only picked up
        self.confusions = confusions or {}
        self.same = list(same)  # what this person says, and writes instead: "blood pressure" and "BP". For finding either with the other
        self._by_sound: dict[str, list[tuple[int, Term]]] = defaultdict(list)
        self._plain: dict[str, Term] = {}  # what it is without capitals, signs and spaces
        self._words = {t.word: t for t in reversed(self.terms)}
        self._signed: list[tuple[re.Pattern, Term]] = []  # "C++" and ".NET" are only found with their signs: C is something else, and so is the net
        self._known: dict[str, list[tuple[Term, int]]] = defaultdict(list)
        for n, t in enumerate(self.terms):
            if t.sound:
                self._by_sound[t.sound].append((n, t))
            if re.fullmatch(r"[^\W_](?:.*[^\W_])?[.!?]*", t.word, re.S):
                for form in (letters(t.word, True), t.plain):  # "Muller" was heard, and Müller is meant. The other way round it's another word: French "là" isn't LA
                    self._plain.setdefault(form, t)
            else:
                self._signed.append((re.compile(rf"(?<![\w@/\\.\-]){re.escape(t.word)}(?!\w)", re.I), t))
            for s in t.heard:
                self._known[s].append((t, 1))
        starts: dict[str, list[str]] = defaultdict(list)
        for snd in self._by_sound:
            starts[self._start(snd)].append(snd)
        self._starts = {c: Sounds(them) for c, them in starts.items()}
        self._found: dict[tuple[str, float], list[Term]] = {}  # every text is gone through twice
        low = {t.word.lower(): t for t in reversed(self.terms)}
        for (heard, typed), n in self.confusions.items():
            self._known[heard].append((self._words.get(typed) or low.get(typed.lower()) or Term(typed), n))
        self._longest = min(8, max([3, *(len(k.split()) for k in self._known)]))

    @staticmethod
    def _start(s: str) -> str:
        c = next((c for c in s if c not in _VOWELS), "")
        return {"p": "b", "t": "d", "k": "g", "f": "v", "S": "s", "C": "s", "J": "s", "0": "d", "n": "m", "w": "g" if s[:1] in "kg" else "w"}.get(c, c)

    def _near(self, snd: str, usual: float) -> list[Term]:
        """The words that sound like this and can come to anything in _score, if what was heard is so usual."""
        least = round(max(0.6, 0.82 + (usual - 4.74) / 16), 2) - 0.01  # with everything that speaks for a word, x is 3.89 at most, and MAYBE begins at -0.85
        if (snd, least) not in self._found:
            there = self._starts.get(self._start(snd)) if snd else None
            self._found[snd, least] = [t for _, t in sorted((n, t) for s in (there.like(snd, least, 2 + len(snd) // 4) if there else ()) for n, t in self._by_sound[s])]
        return self._found[snd, least]

    def with_names(self, names: list[str]) -> Personal:
        """The same, and these names, which aren't kept."""
        return Personal([*self.terms, *(Term(n, trusted=False, passing=True) for n in names if n not in {t.word for t in self.terms})], self.confusions, self.same)

    def _meant(self, tokens: list[str], i: int, n: int, begins: bool, term: Term, misheard: int, around: set[str]) -> bool:
        """What was misheard once may be right all the other times. Does it look like the name here? "Mark called" and "mark it", "ask cloud to" and "in the cloud"."""
        words = [re.sub(r"[’']s$", "", w) for w in tokens[i:i + n]]
        word, low, name = words[0], words[0].lower(), term.word == term.word.capitalize()
        if n > 1:  # "red is" and "in video" are said all the time, "engine x" isn't
            return n > 2 or not (all(map(everyday, words)) and any(common().get(w.lower(), 999) < 300 for w in words))
        if low in names():
            # A Jason isn't JSON, but nobody writes his name like this: "the jason file". And Kira may be Kyra, but Claudia isn't Claude.
            return (name or word.islower()) and (misheard > 0 or alike(sound(word), term.sound) >= 0.95)
        if not ordinary(word):
            return misheard > 0 or not word.isupper() or term.word.isupper()  # "CLI" isn't Chloe
        if not word.islower():
            return name and (not everyday(word) or not begins and not (i and tokens[i - 1][:1].isupper()))  # "Google Cloud"
        if name and i and tokens[i - 1].lower() in _ADDRESSED:
            return True
        total = sum(term.near.values())
        return misheard > 2 and bool(total) and 3 * sum(term.near.get(w, 0) for w in around) >= 0.5 * total

    @staticmethod
    def _usual(heard: list[str]) -> float:
        return (4.6 if len(heard) == 1 else 3.6) * min(everydayness(w) for w in heard)

    def _score(self, heard: list[str], term: Term, around: set[str], misheard: int) -> float:
        """Probability that `heard` was really `term`."""
        joined = " ".join(heard).lower()
        bare = re.sub(r"[’']s$", "", joined)
        if joined in term.heard or bare in term.heard:
            return 1.0
        like = alike(sound(bare), term.sound)
        if like < 0.6 and not misheard:
            return 0.0
        x = 16 * (like - 0.82) + 0.55 * math.log1p(min(term.uses, 5)) + (0.7 if term.trusted else -0.8)
        # Without a limit to the uses, a word that is said every day swallows its neighbours: Claudia became Claude.
        x += 4.6 * math.log1p(misheard) if misheard > 0 else 3.0 * misheard
        total = sum(term.near.values())
        if total:
            x += 2.2 * min(1.0, 3 * sum(term.near.get(w, 0) for w in around) / total)
        # What was heard may simply be right. The more ordinary it is, the more evidence it takes.
        x -= self._usual(heard)
        if term.short:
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
        begins = [not re.search(r"[\w,;’')]\s*$", said[:m.start()]) for m in spots]  # a sentence, so a capital means nothing
        elsewhere = len(tokens) > 2 and not english(said)  # not English: what isn't in the list may be an everyday word all the same. In German, "wenn" sounds like Nguyen
        passing = any(t.passing for t in self.terms) and english(said, 2)  # in other languages, too many words sound like some name
        found: list[tuple[float, int, int, Term]] = []
        for i in range(len(tokens)):
            for n in range(1, self._longest + 1):
                if i + n > len(tokens) or n > 1 and re.search(r"[.!?,;:\n]", said[spots[i + n - 2].end():spots[i + n - 1].start()]):
                    break
                heard = tokens[i:i + n]
                key = " ".join(heard).lower()
                bare = re.sub(r"[’']s$", "", key)
                if n > 3 and key not in self._known and bare not in self._known:
                    continue
                same = self._words.get(" ".join(heard)) or self._plain.get(letters(key, True))
                if same and not same.trusted and (not passing if same.passing else any(c > 0 for _, c in self._known.get(key, ()))):  # "Keera" was only picked up, and they say that it's Kyra misheard
                    same = None
                if same and " ".join(heard) == same.word:
                    found.append((2.0, i, n, same))  # already right: also shields it from other terms
                    continue
                if same and same.word[-1] in ".!?" and all(map(ordinary, heard)) and (begins[i] or heard[0].islower()):  # "Go!" is a game, and "go" isn't
                    same = None
                if same and n == 1 and ordinary(key) and key not in names() and letters(key, True) != letters(same.word, True):  # "Jose" is José, but a bar isn't Mr. Bär, and "resume" no résumé
                    same = None
                if same and (n == 1 and not ordinary(key) or n == len(same.word.split()) and not ordinary(same.word)):
                    found.append((1.5, i, n, same))  # only capitals, hyphens or spaces differ
                    continue
                if n > 1 and (heard[0].lower() in _SMALL or heard[-1].lower() in _SMALL) and key not in self._known:
                    continue  # "a Lama swap": the "a" isn't part of the name
                around = set(around_all[max(0, i - 8):i] + around_all[i + n:i + n + 8])
                options: dict[int, tuple[Term, int]] = {id(t): (t, c) for t, c in self._known.get(key) or self._known.get(bare, [])}
                snd, digits = sound(bare), re.sub(r"\D", "", key)
                for t in self._near(snd, self._usual(heard)):
                    if digits == re.sub(r"\D", "", t.word) and (passing or not t.passing) and ("." not in key or "." in t.word):  # digits have no sound here: "8 GB" isn't "1 GB". And claude.ai isn't Claude
                        options.setdefault(id(t), (t, 0))
                best = sorted(((self._score(heard, t, around, c), t, c) for t, c in options.values()), key=lambda b: (-b[0], b[1].word.islower()))
                if best:
                    p, t, c = best[0]
                    best = [b for b in best if b[1] is t or b[1].word.lower() != t.word.lower()]  # "kyra" and "Kyra" are both there: no doubt about which name it is
                    if p < 1:  # otherwise they said themselves how it is misheard
                        p = min(p, SURE - 0.01) if not self._meant(tokens, i, n, begins[i], t, c, around) else max(p, 0.95) if c > 0 else p
                    if p < 1 and (len(best) > 1 and best[1][0] > p - 0.05 or elsewhere and c <= 0 and (alike(snd, t.sound) < 0.95 or len(snd) < 4 and SequenceMatcher(None, key, t.word.lower()).ratio() < 0.6)):
                        p = min(p, SURE - 0.01)  # two words fit about equally well: don't guess
                    if p >= MAYBE:
                        found.append((p, i, n, t))
        for rx, t in self._signed:
            for m in rx.finditer(said):
                if inside := [i for i, s in enumerate(spots) if m.start() <= s.start() < m.end()]:
                    found.append((2.0, inside[0], len(inside), t))
        taken: set[int] = set()
        edits: list[tuple[int, int, str]] = []
        hints: list[Hint] = []
        for p, i, n, t in sorted(found, key=lambda f: (-f[0], -f[2])):
            if taken & set(range(i, i + n)):
                continue
            taken |= set(range(i, i + n))
            start, end = spots[i].start(), spots[i + n - 1].end()
            before, after = re.match(r"\W*", t.word)[0], re.search(r"\W*$", t.word)[0]  # signs that are there already: "I work at Acme Inc."
            start -= next((k for k in range(len(before), 0, -1) if said[:start].endswith(before[-k:])), 0)
            end += next((k for k in range(len(after), 0, -1) if said.startswith(after[:k], end)), 0)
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

    def relevant(self, said: str, limit: int = 40) -> list[str]:
        """The vocabulary worth mentioning to the clean-up model for this text."""
        low = said.lower()
        ranked = sorted(self.terms, key=lambda t: (t.word.lower() not in low, not t.trusted, -t.uses, t.word.lower()))
        return [t.word for t in ranked[:limit]]


# --- learning ----------------------------------------------------------------------------------------------

def corrections(before: str, after: str) -> list[tuple[str, str]]:
    """[(heard, typed)] for changes that look like a misheard word, not a change of mind."""
    return [(heard.lower(), typed) for heard, typed in changes(before, after)]


def like_words(heard: str, typed: str) -> float:
    """How alike they sound, or how alike they are written: that finds "Nietzche"."""
    like = alike(sound(heard), sound(typed))
    return like if like >= 0.8 or like < 0.4 else max(like, w if (w := SequenceMatcher(None, heard.lower(), typed.lower()).ratio()) >= 0.8 else 0)


def changes(before: str, after: str) -> list[tuple[str, str]]:
    """The same, with what was heard as it was written."""
    a, b = WORD.findall(before), WORD.findall(after)
    out: list[tuple[str, str]] = []

    def pair(xs: list[str], ys: list[str]) -> None:
        if not xs or not ys or len(xs) * len(ys) > 150:  # that much is somebody writing it anew
            return
        if len(xs) == len(ys) > 1 and len(xs) <= 3:  # several changes side by side, unless together they form one name
            each = [x.lower() == y.lower() or like_words(x, y) >= 0.55 for x, y in zip(xs, ys)]
            if all(each) and (all(x[:1].isupper() for x in xs) or all(y[:1].isupper() for y in ys)):
                out.append((" ".join(xs), " ".join(ys)))
                return
        # Of all that was typed, what sounds most like any of what was taken away? "Kyra about the plan" for "kira".
        best = (0.0, 0, 0, 0, 0, 0)
        for i in range(len(xs)):
            for n in range(1, min(3, len(xs) - i) + 1):
                for j in range(len(ys)):
                    for m in range(1, min(3, len(ys) - j) + 1):
                        like = like_words(" ".join(xs[i:i + n]), " ".join(ys[j:j + m]))
                        if like >= (0.55 if n == len(xs) or n == m == 1 and len(xs) == len(ys) and i == j else 0.65):
                            best = max(best, (round(like, 2), -abs(n - m), n + m, i, n, j, m)[:3] + (i, n, j, m))
        if not best[0]:
            return
        i, n, j, m = best[3:]
        pair(xs[:i], ys[:j])
        heard, typed = " ".join(xs[i:i + n]), " ".join(ys[j:j + m])
        if heard.lower() != typed.lower() or typed not in (typed.lower(), typed.capitalize()):
            out.append((heard, typed))
        pair(xs[i + n:], ys[j + m:])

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
            if changed:
                pair(xs, ys)
            xs, ys, changed = [], [], False
    if changed:
        pair(xs, ys)
    return out


# These are never misheard names, whatever they sound like. (In most other languages they have no capital, and there only names are asked about.)
_DAYS = set("""monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu thur thurs fri sat sun january february march april may june july august september october november december
jan feb mar apr jun jul aug sep sept oct nov dec montag dienstag mittwoch donnerstag freitag samstag sonnabend sonntag januar jänner februar märz mai juni juli oktober dezember""".split())
_ENDINGS = set("s es ed d ing er ers or ors r rs ly al ally ment ments ness able ful n en in innen".split())
_BEGINNINGS = set("re un de in dis pre non over under mis sub inter".split())


def _grammar(a: str, b: str) -> bool:
    """The same word in another form: "refactor", "refactored"."""
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    long, short = sorted((a, b), key=len, reverse=True)
    return n >= 3 and {a[n:], b[n:]} <= _ENDINGS | {"", "e"} or long.endswith(short) and long[:-len(short)] in _BEGINNINGS


def _slip(a: str, b: str) -> bool:
    """A few letters wrong or in the wrong order: "recieve"."""
    if abs(len(a) - len(b)) > 1:
        return False
    row, older = list(range(len(b) + 1)), []
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            new.append(min(new[-1] + 1, row[j] + 1, row[j - 1] + (x != y)))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                new[-1] = min(new[-1], older[j - 2] + 1)
        older, row = row, new
    return row[-1] <= (1 if len(a) < 9 else 2)


def would_change(personal: Personal, heard: str, typed: str) -> bool:
    """After a yes, does this put every such word right, also where it was meant? That needs saying."""
    if not all(everyday(w) or w.lower() in names() for w in heard.split()):
        return False
    said = f"We saw {heard} there"
    return Personal([*personal.terms, Term(typed)], {**personal.confusions, (heard.lower(), typed): 1}).fix(said)[0] != said


def worth_asking(heard: str, typed: str, said: str = "", inside: bool = True) -> bool:
    """Somebody typed this over what was heard. Is it a word that was misheard and will come again? Or did they change their mind (Mark to Mike), the grammar or a
    slip of the keyboard, or is it a word that everybody uses? `said`: the text around it. `inside`: it doesn't begin a sentence, so a capital means something."""
    old, new = heard.split(), typed.split()
    a, b = (re.sub(r"[\W_]", "", x.lower()) for x in (heard, typed))
    digits = re.sub(r"\D", "", a)
    if len(re.findall(r"[^\W\d_]", typed)) < 2 or digits and (a == b or digits != re.sub(r"\D", "", b)) or _DAYS & {w.lower() for w in (*old, *new)}:
        return False
    usual, capital = all(everyday(w) or w.lower() in names() for w in new), typed != typed.lower()
    own = any(w != w.lower() and w != w.capitalize() for w in new)  # written like no other word: GitHub, JSON
    if a == b:  # the same letters
        return own and not (typed.isupper() and usual) or len(old) != len(new) and not usual and (capital and not ordinary(typed) or old[0].lower() in ("a", "an", "i"))
    if b == a + "s" or min(len(a), len(b)) > 2 and abs(len(a) - len(b)) > 2 and (a in b or b in a):  # Chris and Christine, or not finished yet
        return False
    like = alike(sound(heard), sound(typed))
    if capital and all(map(everyday, old)) and re.fullmatch(rf"{re.escape(min(a, b, key=len))}(?:a|le|ne)", max(a, b, key=len)):  # Paul and Paula, Daniel and Danielle
        return False
    if not english(said, 2):  # every word may be an everyday one there, and in German most of them have a capital
        return capital and like >= 0.87 and not (a.startswith(b) or b.startswith(a))
    as_words = heard == heard.lower() and all(map(everyday, old))  # not heard as a name at all
    little = as_words and all(common().get(w, 999) < 300 for w in old)  # "her" for "Harry"
    if usual and not own:
        if not capital or not inside and typed.lower() not in names() and len(new) == 1:
            return False
        if len(new) > 1:  # "Proton Mail"
            return typed == " ".join(w.capitalize() for w in new) and like >= 0.7
        if as_words:
            return like >= (0.85 if all(map(everyday, new)) else 0.7) and not little
        if all(map(everyday, old)):  # from one name to another: only if both sound the same
            return like >= 0.93
        return like >= 0.7 or SequenceMatcher(None, a, b).ratio() >= 0.85
    if not capital and len(old) == len(new) == 1 and (_grammar(a, b) or everyday(heard) and (_slip(a, b) or a[:3] == b[:3] and like >= 0.95)):  # or "tonite"
        return False
    if as_words:
        return like >= (0.85 if little else 0.55 if capital else 0.7)
    return like >= (0.8 if all(map(everyday, old)) else 0.7) or not all(map(everyday, old)) and SequenceMatcher(None, a, b).ratio() >= 0.8


def unusual(text: str) -> list[str]:
    """Words in a finished text that aren't everyday English: names, products, jargon."""
    words = WORD.findall(text)
    odd = [w for w in words if not ordinary(w) and 3 <= len(w) <= 24 and sum(c.isdigit() for c in w) <= 2 and not re.search(r"\.\w{2,4}$|’|'", w)]
    return [] if len(odd) > max(3, 0.45 * len(words)) else odd  # probably another language


_APPS = set("""slack microsoft teams outlook gmail google chrome chromium mozilla firefox thunderbird discord telegram whatsapp signal linkedin instagram messenger facebook zoom mattermost proton protonmail fastmail
brave vivaldi edge opera safari librewolf jira github gitlab element beeper vesktop evolution geary mailspring betterbird superhuman hotmail yahoo icloud webmail exchange inbox confluence notion trello asana
posteingang gesendet entwürfe betreff antwort kanal besprechung""".split())
# Windows whose title is nobody's business: private ones, and wherever a password is typed.
_CLOSED = re.compile(r"priv[aeé]|prywat|приват|プライベート|隐私|無痕|in[ck]ogn|inc[oó]gn|anonym|anonim|navegação an|passw|passcode|passphrase|kennwort|contraseñ|mot de passe|\bsenha\b|sign(?:ing)?[ -]?in\b|log[ -]?in\b|logon|anmeld|connexion|unlock|bitwarden|keepass|pinentry|keychain", re.I)


# Browsers in which nothing tells whether a window is a private one. Firefox and Edge write it into the title.
_SILENT = re.compile(r"chrom|brave|vivaldi|opera|safari|\barc\b", re.I)


def names_in(title: str, own: str = "", program: str = "") -> list[str]:
    """Up to five names from the title of a chat or an email, "Priya Raghunathan | Microsoft Teams", and the user's `own`. For one dictation, and never kept."""
    title = "" if _SILENT.search(program) else title
    if _CLOSED.search(title):
        return []
    words = [re.sub(r"[’']s?$", "", w) for w in WORD.findall(re.sub(r"\S+@\S+|\S+://\S+|\b[\w-]+(?:\.[\w-]+)*\.[a-z]{2,4}\b", " ", f"{own} | {title}"))]
    return list(dict.fromkeys(w for w in words if 3 <= len(w) <= 24 and w[0].isupper() and not w.isupper() and not re.search(r"[\d.]", w) and not ordinary(w) and w.lower() not in _APPS))[:5]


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
        known = english(body[:20000])  # in other languages, only words that are written like no other
        body = re.sub(r"(?s)```.*?```|`[^`\n]*`|https?://\S+|\S+@\S+|<[^>\n]+>|\[\[|\]\]", " ", body)
        here = Counter(w for w in WORD.findall(body) if (known or re.search(r"\w[A-Z]", w)) and 3 <= len(w) <= 24 and not ordinary(w) and not re.search(r"\d.*\d.*\d|^\d|\.\w{2,4}$|['’]", w))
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
