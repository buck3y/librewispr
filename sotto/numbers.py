"""Spoken numbers as people write them, by rule: "eighty dollars" -> "$80", "three thirty pm" -> "3:30 PM", "four oh three" -> "403".

Large models do this well. Small ones, and Sotto without any model, need the help. English only, and careful: one to nine stay words
unless something says that they are figures, and whatever can be read in two ways stays as it was said."""
import re

_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_BIG = {"thousand": 1000, "million": 10**6, "billion": 10**9}
_FIRST = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth".split(), 1)}
_FIRST |= {"twentieth": 20, "thirtieth": 30}
_MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"}
_LABEL = {"port", "error", "code", "status", "room", "extension", "pin", "version", "page", "step", "chapter", "section", "gate", "route", "exit", "apartment", "suite", "unit", "flight", "http", "node"}
_CODES = {"port", "error", "code", "status", "room", "extension", "pin", "number", "flight", "http", "a", "returns", "returned"}  # no comma, and digits read one by one
_CLOCK = {"at", "around", "by", "until", "till", "before", "after", "about", "it's", "its", "is"}
_THINGS = {"pixels", "pixel", "px", "errors", "error", "requests", "dollars", "euros", "percent", "people", "users", "rows", "lines", "words", "miles", "pages"}
_TOKEN = re.compile(r"[A-Za-z]+(?:['’][a-z]+)?|\d[\d,]*(?:\.\d+)?|[^\sA-Za-z\d]+|\s+")


class _Words:
    """The words of a text, each knowing whether it follows the one before directly (only a space or a hyphen between them)."""

    def __init__(self, text: str):
        self.at = [(m[0], m.start(), m.end()) for m in _TOKEN.finditer(text) if m[0][0].isalnum()]
        self.low = [w.lower().replace("’", "'") for w, _, _ in self.at]
        self.near = [i > 0 and text[self.at[i - 1][2]:self.at[i][1]] in (" ", "-") for i in range(len(self.at))]

    def __len__(self):
        return len(self.at)

    def get(self, i: int, near: bool = True) -> str:
        return self.low[i] if 0 <= i < len(self.at) and (not near or self.near[i]) else ""


def _under_100(w: _Words, i: int, near=True) -> tuple[int, int] | None:
    a = w.get(i, near)
    if a in _TENS:
        b = _ONES.get(w.get(i + 1), 0)
        return (_TENS[a] + b, i + 2) if 0 < b < 10 else (_TENS[a], i + 1)
    return (_ONES[a], i + 1) if a in _ONES else None


def _cardinal(w: _Words, i: int, near=False) -> tuple[int, int] | None:
    """The whole number that starts at word i, and the word after it."""
    total, end, scale = 0, i, 10**12
    while part := _under_100(w, end, near or end > i):
        value, j = part
        if w.get(j) == "hundred" and 0 < value < 100 and value % 10:
            value, j = value * 100, j + 1
            k = j + 1 if w.get(j) == "and" else j
            if (rest := _under_100(w, k)) and rest[0] > 0 and w.get(rest[1]) != "hundred" and not (k > j and w.get(i - 1, False) in ("between", "from")):
                value, j = value + rest[0], rest[1]
        size = _BIG.get(w.get(j), 1)
        if size >= scale or value == 0 and size > 1:
            break
        total, end, scale = total + value * size, j + (size > 1), size
        if size == 1:
            break
        if w.get(end) == "and" and (more := _under_100(w, end + 1)) and w.get(more[1]) not in ("hundred", *_BIG) and w.get(i - 1, False) not in ("between", "from"):
            total, end = total + more[0], more[1]
            break
    return (total, end) if end > i else None


def _pieces(w: _Words, i: int) -> tuple[list[tuple[int, bool]], int]:
    """Numbers said right after each other: "seven sixty eight" -> 7, 68. True marks a digit said by itself."""
    out, j = [], i
    while True:
        if out and w.get(j) in ("oh", "o"):
            out.append((0, True))
            j += 1
        elif got := _cardinal(w, j, near=bool(out)):
            out.append((got[0], got[0] < 10))
            j = got[1]
        else:
            return out, j


def _comma(n: int) -> str:
    return f"{n:,}"


def _join(pieces) -> str:
    return "".join(str(p[0]) for p in pieces)


def _phone(d: str) -> str:
    return {7: f"{d[:3]}-{d[3:]}", 10: f"{d[:3]}-{d[3:6]}-{d[6:]}", 11: f"{d[0]}-{d[1:4]}-{d[4:7]}-{d[7:]}"}.get(len(d), d)


def _suffix(n: int) -> str:
    return f"{n}{'th' if n % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _half_day(w: _Words, j: int) -> tuple[str, int]:
    """"pm", "p.m." or "p m" at word j."""
    if w.get(j) in ("am", "pm") and w.get(j + 1) not in ("i", "not"):
        return w.get(j).upper(), j + 1
    if w.get(j) in ("a", "p") and w.get(j + 1, False) == "m":
        return w.get(j).upper() + "M", j + 2
    return "", j


def _minutes(pieces) -> str:
    """:15 for "fifteen" and :05 for "oh five", or nothing when these can't be minutes."""
    if len(pieces) == 1 and 10 <= pieces[0][0] < 60:
        return f":{pieces[0][0]}"
    return f":0{pieces[1][0]}" if len(pieces) == 2 and pieces[0] == (0, True) and 0 < pieces[1][0] < 10 else ""


def _ordinal(w: _Words, i: int) -> tuple[str, int] | None:
    month = w.near[i] and w.get(i - 1, False) in _MONTHS and (w.at[i - 1][0][0].isupper() or w.get(i - 1) not in ("may", "march"))
    a, b = w.get(i, False), w.get(i + 1)
    if a in _TENS and b in _FIRST and _FIRST[b] < 10:
        dated = month or w.get(i - 1) == "the" and not w.get(i + 2) or w.get(i + 2) == "of"
        return (_suffix(_TENS[a] + _FIRST[b]), i + 2) if b != "second" or dated else None  # "a twenty second clip"
    if a in _FIRST and (month or _FIRST[a] >= 10):
        return _suffix(_FIRST[a]), i + 1
    return None


def _read(w: _Words, i: int) -> tuple[str, int] | None:
    """How to write what is said at word i, and the word that comes after it. None: leave this as it is."""
    if got := _ordinal(w, i):
        return got
    prev = w.get(i - 1, False)
    if w.low[i][0].isdigit():  # already in figures: only what belongs to them is missing
        figure, j = w.at[i][0], i + 1
        return _with_unit(w, figure, j)
    pieces, j = _pieces(w, i)
    if not pieces:
        return None
    first = pieces[0][0]
    # 24/7, 50/50
    if [p[0] for p in pieces] in ([24, 7], [50, 50]):
        return "/".join(str(p[0]) for p in pieces), j
    # a decimal: "forty seven point three"
    if len(pieces) == 1 and w.get(j) == "point":
        k, digits = j + 1, ""
        while (d := w.get(k)) in ("oh", "o") or d in _ONES and _ONES[d] < 10:
            digits, k = digits + str(_ONES.get(d, 0)), k + 1
        if not digits and (more := _under_100(w, k)):
            digits, k = str(more[0]), more[1]
        if digits:
            return _with_unit(w, f"{first}.{digits}", k) or (f"{first}.{digits}", k)
    # the time of day
    half, after = _half_day(w, j)
    minutes = _minutes(pieces[1:])
    if 1 <= first <= 12 and (minutes or len(pieces) == 1):
        if half and (first > 1 or minutes or prev in _CLOCK | {"and", "to", "or", "from"}):
            return f"{first}{minutes} {half}", after
        if minutes and prev in _CLOCK and w.get(j) not in _THINGS and w.get(j) != "point":
            return f"{first}{minutes}", j
    if len(pieces) == 1:
        if first < 10 and prev in _LABEL and w.near[i]:
            return str(first), j
        if first < 5 and prev == "q" and w.near[i]:
            return str(first), j
        plain = str(first) if prev in _LABEL | {"number"} and w.near[i] else _large(w, i, j, first)
        if unit := _with_unit(w, plain, j):
            return unit
        if w.get(j) in _FIRST:  # "a twenty second clip"
            return None
        return (plain, j) if first >= 10 else None
    digits = _join(pieces)
    if prev == "python" and len(pieces) == 2 and first in (2, 3):
        return f"{first}.{pieces[1][0]}", j
    singles = all(p[1] for p in pieces)
    counting = singles and digits in "123456789"
    if singles and len(pieces) >= 3:
        if w.get(j) == "dash" and len((more := _pieces(w, j + 1))[0]) >= 3 and all(p[1] for p in more[0]):
            return f"{digits}-{_join(more[0])}", more[1]
        if prev in _CODES or not counting and ("0" in digits or len(pieces) >= 4):
            return _phone(digits), j
    if len(pieces) == 2 and first in (19, 20) and (10 <= pieces[1][0] < 100):  # a year
        return digits, j
    if len(pieces) == 2 and 1 <= first <= 9 and 10 <= pieces[1][0] < 100 and (pieces[1][0] >= 60 or prev in _CODES or w.get(j) in _THINGS):
        return _with_unit(w, digits, j) or (digits, j)
    if len(pieces) >= 3 and 0 in [p[0] for p in pieces] and len(digits) <= 5:  # "eight zero eighty"
        return digits, j
    return None


def _large(w: _Words, i: int, j: int, n: int) -> str:
    """Round millions keep their word: "40 million"."""
    for word in ("billion", "million"):
        if w.get(j - 1) == word and n % _BIG[word] == 0:
            return f"{_comma(n // _BIG[word])} {word}"
    return _comma(n)


def _with_unit(w: _Words, figure: str, j: int) -> tuple[str, int] | None:
    """Money, per cent and k, which are written with a sign."""
    unit, big = w.get(j), ""
    if unit in _BIG and " " not in figure:  # "2.3 million dollars"
        figure, big, j = f"{figure} {unit}", unit, j + 1
        unit = w.get(j)
    if unit == "percent" and not big:
        return f"{figure}%", j + 1
    if unit == "k" and not big and "," not in figure:
        return f"{figure}k", j + 1
    if unit in ("dollar", "dollars", "euro", "euros"):
        sign, j = "$" if unit[0] == "d" else "€", j + 1
        k = j + 1 if w.get(j) == "and" else j
        cents = _cardinal(w, k, near=True) or (int(w.get(k)), k + 1) if w.get(k).isdigit() or _cardinal(w, k, near=True) else None
        if cents and cents[0] < 100 and w.get(cents[1]) in ("cent", "cents") and "." not in figure:
            return f"{sign}{figure}.{cents[0]:02}", cents[1] + 1
        return f"{sign}{figure}", j
    return (figure, j) if big else None


def said(text: str) -> list[str]:
    """Every number in a text as bare digits, however it was said: "four twenty nine" -> 429."""
    w, out, i = _Words(re.sub(r"['\u2019]s\b", "", text)), [], 0
    while i < len(w):
        pieces, j = _pieces(w, i)
        out.append(_join(pieces) if pieces else re.sub(r"\D", "", w.low[i]))
        i = max(j, i + 1)
    return [d for d in out if d]


def write(text: str, keep=()) -> str:
    """The text with its numbers written the way people type them. Names in `keep` ("Sector Seven") stay as they are."""
    w, out, done, i = _Words(text), [], 0, 0
    names = [m.span() for k in keep if re.search(r"[a-z]", k, re.I) for m in re.finditer(rf"(?<!\w){re.escape(k)}(?!\w)", text, re.I)]
    while i < len(w):
        if any(a <= w.at[i][1] < b for a, b in names):
            i += 1
            continue
        got = _read(w, i)
        if not got:
            # Pass over the whole run, so that no half of something unclear is changed.
            _, j = _pieces(w, i) if not w.low[i][0].isdigit() else (0, i + 1)
            i = max(j, i + 1)
            continue
        figure, j = got
        start, end = w.at[i][1], w.at[j - 1][2]
        if figure[0] in "$€" and text[max(0, start - 1):start] in ("$", "€"):
            figure = figure[1:]
        before = text[done:start]
        if w.near[i] and w.get(i - 1, False) == "q":  # "Q three"
            before = before[:-2] + "Q"
        out += [before, figure]
        done, i = end, j
    return "".join(out) + text[done:]
