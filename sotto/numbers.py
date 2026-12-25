"""Spoken numbers as people write them, by rule: "eighty dollars" -> "$80", "three thirty pm" -> "3:30 PM", "port eight zero eighty" -> "port 8080".

Large models do this well. Small ones, and LibreWispr without any model, need the help. English only.

A wrong number is the worst mistake there is, because it looks right: "two eighty milligram pills" must never become 280. So a rule only acts
where nothing else can be meant, and everything else stays in words, which is never wrong. tests/test_numbers.py has the sentences that taught this."""
import re

_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_BIG = {"thousand": 1000, "million": 10**6, "billion": 10**9}
_FIRST = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth".split(), 1)}
_FIRST |= {"twentieth": 20, "thirtieth": 30}
_ORDINALS = {*_FIRST, *"fortieth fiftieth sixtieth seventieth eightieth ninetieth hundredth thousandth millionth".split()}
_PLURALS = set("ones twos threes fours fives sixes sevens eights nines tens twenties thirties forties fifties sixties seventies eighties nineties hundreds thousands teens somethings something odd".split())
_MONTHS = set("january february march april may june july august september october november december".split())
_LABEL = set("port error code room extension version page step chapter section gate route apartment".split())
_CODES = _LABEL | set("status pin number flight http suite zip".split())  # no comma in the number that follows
_SPELLED = set("port error code status pin number extension http zip password id".split())  # and it may be read digit by digit
_PHONE = set("phone call text reach cell mobile dial fax ring".split())
_YEAR = set("in since by until from during before after early late mid year spring summer fall autumn winter".split()) | _MONTHS
_CLOCK = set("at by until till".split())
_BEFORE_NOON = _CLOCK | set("around about before after and to or from between".split())
_MEET = set("meet meeting call appointment lands landing leaves arrive arrives starts lesson standup session class interview lunch dinner breakfast tomorrow today tonight monday tuesday wednesday thursday friday saturday sunday".split())
_PRICED = set("pay paid pays price priced cost costs buy bought sell sold bid bidding sugar pressure rate average weight weighs weighed degrees stock stocks shares points score scored tip budget dollars dollar euros pounds worth "
              "temperature oven bake heart pulse dose infusion pin room page".split())
# Words that can follow a finished number. Anything else may belong to it: "the twenty third party", "in twenty thirty minutes".
_LITTLE = set("of at and or to through for is was will would we i he she they it you in on with the from by as if because but so than then when that which who are were has had should can could may might must before after until "
              "not no please thanks instead right okay sorry wait".split())
# After a day with its month, more is safe: "June seventeenth due to delays". Not "June third quarter" or "June tenth anniversary".
_AFTER_DAY = frozenset(("weekend morning afternoon evening night deadline due this these those just like about what there their its his her my your our how why where also now into here while since between during without against near via per except "
                        "does did do don't doesn't didn't can't won't isn't wasn't i'm i'll i've i'd we're we'll we've it's it'll that's there's he's she's they're they'll you're you'll let let's make makes need needs work works sounds looks seems means gives "
                        "falls came comes went goes going starting beginning ending sharp latest actually maybe probably hopefully ideally unless whether although though either already even still only too everyone everybody someone somebody nobody all").split())
# "Nineteen ninety nine a month" is $19.99 for an app, and 1,999 for a flat or a salary. So only after words that name a price, and never near these.
_COSTS = set("is are was were be it's that's they're at for only just to from than costs cost pay pays paid charge charges want wants about around now currently still".split()) | {""}
_LARGE = set("rent rents rental renting apartment apartments flat house home condo room rooms office lease leases leased leasing mortgage loan salary salaries wage wages earn earns earned earning income revenue retainer agency enterprise "
             "tuition school college nursery daycare childcare car truck van landlord tenant tenants hire hired visits visitors users customers orders sales downloads calories steps euro euros pound pounds quid francs".split())
_DOLLAR_THINGS = set("store stores tree general menu bill bills sign signs amount value figure figures".split())
_TOKEN = re.compile(r"[A-Za-z]+(?:['’][a-z]+)?|\d+(?:,\d+)*(?:\.\d+)?|[^\sA-Za-z\d]+|\s+")


class _Words:
    """The words of a text, each knowing whether it follows the one before directly (only a space or a hyphen between them)."""

    def __init__(self, text: str):
        self.text = text
        self.at = [(m[0], m.start(), m.end()) for m in _TOKEN.finditer(text) if m[0][0].isalnum()]
        self.low = [w.lower().replace("’", "'") for w, _, _ in self.at]
        self.near = [i > 0 and text[self.at[i - 1][2]:self.at[i][1]] in (" ", "-") for i in range(len(self.at))]

    def __len__(self):
        return len(self.at)

    def get(self, i: int, near: bool = True) -> str:
        return self.low[i] if 0 <= i < len(self.at) and (not near or self.near[i]) else ""

    def prev(self, i: int) -> str:
        return self.low[i - 1] if i > 0 and self.near[i] else ""

    def free(self, i: int, more: frozenset = frozenset()) -> bool:
        """Does nothing follow at word i that could belong to the number before it?"""
        return self.get(i) in _LITTLE | more | {""}

    def around(self, i: int, before: int, after: int = 0) -> set[str]:
        return set(self.low[max(0, i - before):i + after])


def _under_100(w: _Words, i: int, near=True) -> tuple[int, int] | None:
    a = w.get(i, near)
    if a in _TENS:
        b = _ONES.get(w.get(i + 1), 0)
        return (_TENS[a] + b, i + 2) if 0 < b < 10 else (_TENS[a], i + 1)
    return (_ONES[a], i + 1) if a in _ONES else None


def _cardinal(w: _Words, i: int, near=False) -> tuple[int, int] | None:
    """The whole number that starts at word i, and the word after it."""
    total, end, scale = 0, i, 10**12
    while True:
        if end == i and w.get(i, near) == "a" and w.get(i + 1) in ("hundred", *_BIG):  # "a hundred and fifty"
            value, j = 1, i + 1
        elif part := _under_100(w, end, near or end > i):
            value, j = part
        else:
            break
        if w.get(j) == "hundred" and 0 < value < 100 and value % 10:
            value, j = value * 100, j + 1
            k = j + 1 if w.get(j) == "and" else j
            if (rest := _under_100(w, k)) and rest[0] > 0 and w.get(rest[1]) != "hundred":
                value, j = value + rest[0], rest[1]
        size = _BIG.get(w.get(j), 1)
        if size >= scale or value == 0 and size > 1:
            return None if end > i else (value, j) if size == 1 else None
        total, end, scale = total + value * size, j + (size > 1), size
        if size == 1:
            break
        if w.get(end) == "and" and (more := _under_100(w, end + 1)) and w.get(more[1]) not in ("hundred", *_BIG):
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
        elif (not out or w.get(j) != "a") and (got := _cardinal(w, j, near=bool(out))):
            out.append((got[0], got[0] < 10))
            j = got[1]
        else:
            return out, j


def _join(pieces) -> str:
    return "".join(str(p[0]) for p in pieces)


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
    """A day: "May twenty second", "the fifteenth". Not "twenty third parties", "the tenth floor" or "you may first want"."""
    month = w.near[i] and w.get(i - 1, False) in _MONTHS and (w.at[i - 1][0][0].isupper() or w.get(i - 1, False) not in ("may", "march"))
    a, b = w.get(i, False), w.get(i + 1)
    day = _AFTER_DAY if month else frozenset(("weekend", "morning", "afternoon", "evening", "night", "deadline"))
    if a in _TENS and b in _FIRST and _FIRST[b] < 10 and (month or w.prev(i) == "the") and w.free(i + 2, day):
        return _suffix(_TENS[a] + _FIRST[b]), i + 2
    if a in _FIRST and (month and not (a == "first" and b in ("of", "and")) or w.prev(i) == "the" and _FIRST[a] >= 10) and w.free(i + 1, day):  # "in May first of all"
        return _suffix(_FIRST[a]), i + 1
    return None


def _address(w: _Words, i: int) -> tuple[str, int] | None:
    """"one ninety two dot one sixty eight dot zero dot one" -> 192.168.0.1"""
    parts, j = [], i
    while len(parts) < 4:
        pieces, k = _pieces(w, j)
        if not pieces or int(_join(pieces)) > 255:
            return None
        parts.append(_join(pieces))
        j = k
        if len(parts) < 4:
            if w.get(j) != "dot":
                return None
            j += 1
    return ".".join(parts), j


def _port(w: _Words, i: int) -> bool:
    return w.prev(i) in ("port", "extension") or w.prev(i) == "colon" and w.get(i - 2, False) == "localhost"


def prev_year(w: _Words, i: int) -> bool:
    """Is a year likely after what comes before word i? "In", "since", "the summer of"."""
    return w.prev(i) in _YEAR or w.prev(i) == "of" and w.get(i - 2, False) in _YEAR | {"end", "beginning", "start", "class", "middle"}


def _range(w: _Words, i: int, first: int, j: int) -> tuple[str, int] | None:
    """"ten to twenty dollars", "three or four pm". Returns ("", end) for one that is better left in words: "two or three hundred dollars"."""
    link = w.get(j)
    if link not in ("to", "or") and not (link == "and" and w.prev(i) == "between"):
        return None
    pieces, k = _pieces(w, j + 1)
    if len(pieces) != 1 or not w.near[j + 1] or w.get(j + 1) == "a":
        return None
    second = pieces[0][0]
    for size in ({"hundred"}, set(_BIG)):
        if size & set(w.low[j + 1:k]) and not size & set(w.low[i:j]) and (size != {"hundred"} or first < 10):
            return "", k  # "two or three hundred", "one hundred to two hundred thousand": is it two, or two hundred?
    if all(1900 <= n < 2040 for n in (first, second)) and prev_year(w, i) and w.free(k):
        return f"{first} {link} {second}", k
    half, after = _half_day(w, k)
    if half and 1 <= first <= 12 and 1 <= second <= 12:
        return f"{first} {link} {second} {half}", after
    if w.get(k) == "percent":
        return f"{first:,} {link} {second:,}%", k + 1
    if w.get(k) in ("dollars", "euros"):
        sign = "$" if w.get(k) == "dollars" else "€"
        return f"{sign}{first:,} {link} {sign}{second:,}", k + 1
    if max(first, second) >= 10 and first < second and w.get(k) not in _PLURALS and w.get(k) not in _FIRST:
        return f"{first:,} {link} {second:,}", k
    return "", k


def _read(w: _Words, i: int) -> tuple[str, int] | None:
    """How to write what is said at word i, and the word that comes after it. ("", n): words i to n stay as they are. None: this one does."""
    if got := _ordinal(w, i):
        return got
    word, prev = w.low[i], w.prev(i)
    if word[0].isdigit():  # already in figures: only what belongs to them is missing
        return None if prev in _YEAR and re.fullmatch(r"(?:19|20)\d\d", word) else _with_unit(w, w.at[i][0], i + 1)  # "in 1990 dollars"
    if word in ("hundred", *_BIG):  # "a couple hundred and fifty"
        j = i + 1
        while w.get(j) in _ONES or w.get(j) in _TENS or w.get(j) in ("and", "hundred", *_BIG):
            j += 1
        return "", j
    pieces, j = _pieces(w, i)
    if not pieces:
        return None
    if w.at[i][0][0].isupper() and w.text[:w.at[i][1]].rstrip()[-1:].isalnum() and w.at[i][0] != "A":
        return "", j  # a capital in the middle of a sentence: "Ocean's Eleven", "the Forty Niners"
    first, a = pieces[0][0], word == "a"
    if got := _address(w, i):
        return got
    if prev == "point" or re.fullmatch(r"[a-z]+'s", w.get(j)) and w.get(j)[:-2] in {**_ONES, **_TENS, **_BIG, "hundred": 1}:  # "point five percent", "twenty eleven's"
        return "", max(j, i + 1)
    if set(w.low[i:j]) & set(_BIG) and w.text[w.at[j - 1][2]:][:2] == ", " and (more := _pieces(w, j))[0] and {"hundred", *_BIG} & set(w.low[j:more[1]]):
        return "", more[1]  # "eight thousand, four hundred dollars"
    if len(pieces) == 1:
        if a and (j == i + 2 or not (w.free(j) or w.get(j).endswith("s") or w.get(j) in ("percent", "people"))):
            return "", j  # "a hundred", and "a hundred and fifty pound man", who would lose his "a"
        if got := _range(w, i, first, j):
            return got
        if w.get(j) == "point":
            digits, k = _decimal(w, j)
            if digits and (first != 1 or prev in ("is", "version", "about", "around", "to", "of") and w.free(k) or w.get(k) in ("", "percent", "k", *_BIG)):  # not "at one point five people left"
                return _with_unit(w, f"{first}.{digits}", k) or (f"{first}.{digits}", k)
    half, after = _half_day(w, j)
    minutes = _minutes(pieces[1:])
    if 1 <= first <= 12 and half and (minutes or len(pieces) == 1) and (first > 1 or minutes or prev in _BEFORE_NOON):
        return f"{first}{minutes} {half}", after
    if 1 <= first <= 12 and minutes and (minutes[1:] in ("15", "30", "45") or minutes[1] == "0") and prev in _CLOCK and w.free(j) and w.around(i, 10, 6) & _MEET and not w.around(i, 25, 25) & _PRICED:
        return f"{first}{minutes}", j  # "let's meet at three thirty", but not "bake it at four fifteen"
    return _single(w, i, j, first, prev) if len(pieces) == 1 else _several(w, i, j, pieces, prev)


def _decimal(w: _Words, j: int) -> tuple[str, int]:
    """The figures after "point" at word j."""
    k, digits = j + 1, ""
    while (d := w.get(k)) in ("oh", "o") or d in _ONES and _ONES[d] < 10:
        digits, k = digits + str(_ONES.get(d, 0)), k + 1
    if not digits and (more := _under_100(w, k)):
        digits, k = str(more[0]), more[1]
    return digits, k


def _single(w: _Words, i: int, j: int, n: int, prev: str) -> tuple[str, int] | None:
    after = w.get(j)
    if after == "and" and (w.get(j + 1) in _ORDINALS or w.get(j + 1) in _TENS and w.get(j + 2) in _ORDINALS):  # "our one hundred and first try"
        return "", j + 2
    if after in _ORDINALS or after in _PLURALS or after in ("by", "on") and w.get(j + 1) in _PLURALS:  # "a twenty second clip", "the nineteen eighties", "twenty two by fours"
        return "", j
    if n < 10 and prev in _LABEL and (prev != "port" or w.free(j)) or n < 5 and prev == "q":
        return str(n), j
    figure = str(n) if prev in _CODES or _port(w, i) else f"{n:,}"
    if 1000 < n < 1900 and w.get(i + 1) == "hundred" and prev_year(w, i) and (w.free(j) or w.at[j][0][0].isupper()):
        return str(n), j  # "in sixteen hundred the plague came", "in eighteen hundred and five Nelson died"
    if 1000 < n < 2040 and w.low[i:i + 2] == ["one", "thousand"] and prev_year(w, i) and w.free(j):
        return str(n), j  # "in one thousand nine hundred and eleven"
    if 1900 < n < 2040 and n != 2000 and w.low[i:i + 2] in (["two", "thousand"], ["nineteen", "hundred"]) and prev not in _CODES:
        if prev_year(w, i) and w.free(j):
            return str(n), j  # "in two thousand and eight"
        if not (after.endswith("s") or after in ("dollars", "euros", "people", "percent")):
            return "", j  # "the two thousand sixteen election"
    for word in ("billion", "million"):  # round ones keep their word
        if w.get(j - 1) == word and n % _BIG[word] == 0:
            figure = f"{n // _BIG[word]:,} {word}"
            break
    return _with_unit(w, figure, j) or ((figure, j) if n >= 10 else None)


def _price(w: _Words, i: int, j: int, values: list[int], prev: str) -> bool:
    """"Twenty nine ninety nine per user", "eleven ninety five each". Not "in nineteen ninety nine a month of rain"."""
    if len(values) != 2 or not 10 <= values[0] < 100 or values[1] not in (95, 99) or prev not in _COSTS or w.around(i, 40, 40) & _LARGE or set("€£") & set(w.text):
        return False
    unit = w.get(j + 1)
    return w.get(j) == "each" and w.get(j + 1) in ("", "and", "but", "so", "for", "or", "plus", "now", "which", "if") or w.get(j) == "per" and unit in ("user", "seat", "person", "member", "month", "week") \
        or w.get(j) == "a" and unit in ("month", "week") and w.get(j + 2) not in ("before", "after", "later", "earlier", "ago", "of", "or", "into", "that", "when")


def _several(w: _Words, i: int, j: int, pieces: list, prev: str) -> tuple[str, int]:
    """Numbers one after the other are a code, a year or a phone number, or they have nothing to do with each other: "six ninety year old patients"."""
    values, digits, singles = [p[0] for p in pieces], _join(pieces), all(p[1] for p in pieces)
    first, after = values[0], w.get(j)
    if values in ([24, 7], [50, 50]) and w.free(j):
        return f"{first}/{values[1]}", j
    if _price(w, i, j, values, prev):
        return f"${first}.{values[1]}", j
    if prev == "python" and len(values) == 2 and first in (2, 3):
        return f"{first}.{values[1]}", j
    if singles and not (digits[0] == "1" and digits in "1234567890"):  # not somebody counting
        if w.get(j) == "dash" and len(values) >= 3 and len((more := _pieces(w, j + 1))[0]) >= 3 and all(p[1] for p in more[0]):
            return f"{digits}-{_join(more[0])}", more[1]
        near = w.around(i, 8)
        if "code" in near and "area" not in near:  # "text me the code"
            near |= {"id"}
        if len(values) in (7, 10, 11) and digits[0] not in "0" and not near & {"account", "order", "id", "ticket", "invoice", "serial", "tracking", "confirmation", "case", "pin", "passcode", "password"} and (near & _PHONE or len(values) > 7 or "number" in near):
            d = digits
            return {7: f"{d[:3]}-{d[3:]}", 10: f"{d[:3]}-{d[3:6]}-{d[6:]}", 11: f"{d[0]}-{d[1:4]}-{d[4:7]}-{d[7:]}"}[len(d)], j
        if len(values) >= 7 or len(values) >= 3 and w.free(j) and (prev in _SPELLED or _port(w, i) or prev in ("is", "was", "to") and w.get(i - 2, False) in _SPELLED or prev == "room" and 0 in values):
            return digits, j
        if len(values) == 3 and first in (4, 5) and values[1] == 0 and (prev in ("a", "returns", "returned", "gives", "get", "got") or after.startswith("error")):  # "a four oh three"
            return digits, j
        return "", j
    if (_port(w, i) or prev in ("error", "code", "status", "http", "pin")) and w.free(j):
        return digits, j
    if len(values) == 2 and first in (19, 20) and 10 <= values[1] < 100 and prev_year(w, i) and w.free(j):
        return digits, j
    if len(values) == 2 and 1 <= first <= 9 and (after in ("error", "errors") and 400 <= int(digits) < 600 or after in ("pixels", "pixel", "px") and values[1] > 20 and values[1] % 10):
        return digits, j
    return "", j


def _with_unit(w: _Words, figure: str, j: int) -> tuple[str, int] | None:
    """Money, per cent and k, which are written with a sign."""
    unit, big = w.get(j), ""
    if unit in _BIG and " " not in figure:  # "2.3 million dollars"
        figure, big, j = f"{figure} {unit}", unit, j + 1
        unit = w.get(j)
    if unit == "percent" and not big:
        return f"{figure}%", j + 1
    if unit == "k" and w.text[w.at[j][1] - 1] != "-" and not big and "," not in figure and w.free(j + 1, frozenset(w.low[j + 1:j + 2]) - set(_ONES) - set(_TENS)):  # not "row three, k two together"
        return f"{figure}k", j + 1
    if unit in ("dollar", "euro") and (w.get(j + 1) in _DOLLAR_THINGS or w.get(j + 1).endswith("s")) or unit in ("dollars", "euros") and w.text[w.at[j][2]:][:1] in ("'", "\u2019"):
        return "", j  # "three dollar bills", "forty dollars' worth"
    if unit in ("dollar", "dollars", "euro", "euros"):
        sign, j = "$" if unit[0] == "d" else "€", j + 1
        k = j + 1 if w.get(j) == "and" else j
        cents = _cardinal(w, k, near=True) or (int(w.get(k)), k + 1) if w.get(k).isdigit() or _cardinal(w, k, near=True) else None
        if cents and cents[0] < 100 and w.get(cents[1]) in ("cent", "cents") and "." not in figure and not big and " " not in figure:
            return f"{sign}{figure}.{cents[0]:02}", cents[1] + 1
        if cents and k == j and 10 <= cents[0] < 100 and "." not in figure and not big and " " not in figure and w.free(cents[1]) and w.get(cents[1]) != "of" \
                and not (w.get(cents[1]) in ("or", "to", "and") and _cardinal(w, cents[1] + 1, near=True)):
            return f"{sign}{figure}.{cents[0]}", cents[1]  # "ten euros fifty"
        return f"{sign}{figure}", j
    return (figure, j) if big else None


def spoken(text: str) -> list[tuple[str, str]]:
    """Every number in a text as bare digits, and as it stands there: "four twenty nine" is 429."""
    text = re.sub(r"['\u2019]s\b", "", text)
    w, out, i = _Words(text), [], 0
    while i < len(w):
        pieces, j = _pieces(w, i)
        j = max(j, i + 1)
        out.append((_join(pieces) if pieces else re.sub(r"\D", "", w.low[i]), text[w.at[i][1]:w.at[j - 1][2]]))
        i = j
    return [(d, words) for d, words in out if d]


def said(text: str) -> list[str]:
    return [d for d, _ in spoken(text)]


def days(text: str) -> set[str]:
    """Every "seventeenth" and "twenty first" in a text as digits, whatever it may mean there."""
    w, out = _Words(text), set()
    for i in range(len(w)):
        if n := _FIRST.get(w.get(i, False)):
            out |= {str(n), str(_TENS.get(w.prev(i), 0) + n)}
    return out


def write(text: str, keep=()) -> str:
    """The text with its numbers written the way people type them. Names in `keep` ("Sector Seven") stay as they are."""
    w, out, done, i, left = _Words(text), [], 0, 0, 0
    names = [m.span() for k in keep if re.search(r"[a-z]", k, re.I) for m in re.finditer(rf"(?<!\w){re.escape(k)}(?!\w)", text, re.I)]
    while i < len(w):
        if any(a <= w.at[i][1] < b for a, b in names):
            i += 1
            continue
        got = _read(w, i)
        if got and left and i == left + 1 and w.near[i] and w.get(left) in ("over", "by", "to", "or", "and", "versus"):  # "one forty over ninety": all of it in words, or none
            got = ("", got[1])
        figure, j = got or ("", i + 1)
        if got and not figure:
            left = j
        if figure:
            start, end = w.at[i][1], w.at[j - 1][2]
            if figure[0] in "$€" and text[max(0, start - 1):start] in ("$", "€"):
                figure = figure[1:]
            before = text[done:start]
            if w.prev(i) == "q":  # "Q three"
                before = before[:-2] + "Q"
            if figure.endswith("M") and text[end:end + 2] == ". " and text[end + 2:end + 3].islower():  # "six p.m. and"
                end += 1
            out += [before, figure]
            done = end
        i = max(j, i + 1)
    return re.sub(r"\b(localhost) colon ([\d,]+\b)", lambda m: f"{m[1]}:{m[2].replace(',', '')}", "".join(out) + text[done:], flags=re.I)
