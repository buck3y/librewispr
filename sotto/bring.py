"""Words and snippets from somewhere else: a list out of another dictation app, a spreadsheet, or typed by hand. And back out again, because they are yours.

People have these in every shape: a CSV with or without headings, "btw -> by the way", one name per line, or the two files that Wispr Flow imports. What each line means is worked out here."""
from __future__ import annotations

import csv
import difflib
import io
import json
import re
from typing import NamedTuple

_ARROW = re.compile(r"[ ]{0,9}(?:->|=>|\u2192|\u21d2|\t)[ ]{0,9}|[ ]{1,9}=[ ]{1,9}")
_OURS = ["heard", "typed", "kind"]  # the headings that write() uses: nothing has to be guessed then
_BULLET = re.compile(r"^\s*(?:[-*\u2022]\s+|\d+[.)]\s+)")
_HEARD = {"heard", "misheard", "misheard as", "sounds", "sounds like", "from", "original", "phrase", "trigger", "shortcut", "say", "find", "incorrect"}
_TYPED = {"word", "words", "term", "replacement", "replace", "replace with", "to", "typed", "text", "snippet", "expansion", "correct", "value", "content", "dictionary"}
MOST = 5000  # lines; nobody has more words than this, but someone will choose the wrong file


class Found(NamedTuple):
    words: list[tuple[str, str]]     # word, what it is misheard as (comma separated)
    snippets: list[tuple[str, str]]  # what is said, what is typed

    def __str__(self) -> str:
        said = [f"{len(x)} {name}{'' if len(x) == 1 else 's'}" for x, name in ((self.words, "word"), (self.snippets, "snippet")) if x]
        return " and ".join(said) or "nothing"


def decode(data: bytes) -> str:
    """A file from anywhere: Excel on Windows still writes lists the way it did before there was UTF-8, and Müller must not become M\ufffdller."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _alike(a: str, b: str) -> bool:
    """Could b be what a was misheard as? Then they belong together as a word and not as a snippet."""
    if len(b.split()) > 1 and a.lower() == "".join(w[0] for w in b.lower().split()):  # "omw" is short for "on my way"
        return False
    x, y = (re.sub(r"\W", "", t).lower() for t in (a, b))
    return bool(x and y) and (x == y or difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.55)


def _table(text: str, comma: str = ",") -> list[list[str]]:
    try:
        return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text.replace("\r\n", "\n").replace("\r", "\n")), delimiter=comma) if any(c.strip() for c in row)]
    except csv.Error:
        return []


def _rows(text: str) -> list[list[str]]:
    lines = [ln[:5000] for ln in text.splitlines() if ln.strip()]
    mark = re.sub(r'["\s]', "", lines[0].lower()) if lines else ""
    if mark in (",".join(_OURS), ";".join(_OURS)):  # our own, perhaps saved by a spreadsheet since
        return _table(text, mark[len(_OURS[0])])
    if lines and lines[0].count('"') >= 4 and not re.search(r'"\s*(?:->|=>|\u2192)\s*"', lines[0]) and (rows := _table(text)) and len(rows[0]) > 1:  # quoted from the first line on: a table, whatever is in it
        return rows
    if any(_ARROW.search(_BULLET.sub("", ln).strip()) for ln in lines):
        return [[c.strip().strip('"') for c in _ARROW.split(_BULLET.sub("", ln).strip(), maxsplit=1)] for ln in lines]
    if len(lines) > 1 and "," not in text and len(counts := {ln.count(";") for ln in lines}) == 1 and counts != {0}:  # a spreadsheet in most of Europe
        return _table(text, ";")
    quoted = '"' in text
    commas = [ln.strip(", ").count(",") for ln in lines]
    table = quoted or len(lines) > 1 and (min(commas) == max(commas) > 0 or max(commas) == 1)  # Flow has words alone and "misspelling,correction" in one file
    if not table:
        if len(lines) == 1 and "," in text:  # "Priya, Kubernetes, Framework"
            return [[w.strip()] for w in text.split(",") if w.strip()]
        return [[_BULLET.sub("", ln).strip()] for ln in lines]
    return _table(text)


def _json(text: str) -> Found | None:
    """The file that Flow takes for snippets: [{"name": "signature", "text": "Alex"}]. None if it isn't JSON."""
    try:
        rows = json.loads(text) if text.lstrip()[:1] in ("[", "{") else None
    except (ValueError, RecursionError):
        return None
    if not isinstance(rows, list):
        return None if rows is None else Found([], [])
    words: dict[str, tuple[str, str]] = {}
    snippets: dict[str, tuple[str, str]] = {}
    for row in rows[:MOST]:
        name, value = (row.get("name"), row.get("text")) if isinstance(row, dict) else (row, "")
        if not isinstance(name, str) or not isinstance(value, str) or not re.search(r"\w", name) or len(name) > 200:
            continue
        name = name.strip()
        if value.strip():
            snippets.setdefault(name.lower(), (name, value.strip()))
        elif not isinstance(row, dict):
            words.setdefault(name.lower(), (name, ""))
    return Found(list(words.values()), list(snippets.values()))


def read(text: str) -> Found:
    """Everything usable in a pasted list or a file."""
    text = text.lstrip("\ufeff").replace("\0", "")
    if (found := _json(text)) is not None:
        return found
    rows, arrows = _rows(text)[:MOST], bool(_ARROW.search(text))
    words: dict[str, tuple[str, str]] = {}
    snippets: dict[str, tuple[str, str]] = {}
    heard, typed = 0, 1
    ours = bool(rows) and [c.lower() for c in rows[0]] == _OURS
    if rows and (head := [c.lower() for c in rows[0]]) and all(c in _HEARD | _TYPED or not c for c in head[:2]):
        if len(head) > 1 and head[0] in _TYPED and head[1] in _HEARD:
            heard, typed = 1, 0
        rows = rows[1:]
    for row in rows:
        a, b = (row[heard] if len(row) > heard else "", row[typed] if len(row) > typed else "")
        a, b = (a, b) if a else (b, "")
        if not ours and b.lower() in ("true", "false", "yes", "no") or not ours and not arrows and re.fullmatch(r"(?:\d{1,4}|\d{4}-\d\d-\d\d[\dT:.Z +-]*|\d{1,2}[/.]\d{1,2}[/.]\d{2,4}[\d: APMapm]*)", b):  # some other column: a star, a count, a date
            b = ""
        if not re.search(r"\w", a) or len(a) > 200 or "\ufffd" in a + b:
            continue
        if ours and row[-1] == "snippet":
            snippets[a.lower()] = (a, b)
        elif not b or a == b:
            if ours or len(a.split()) <= 6:
                words.setdefault(a.lower(), (a, ""))
        elif ours or len(b.split()) <= 4 and "\n" not in b and not re.search(r"[@/]", b) and _alike(a, b):
            had = words.get(b.lower(), (b, ""))[1]
            words[b.lower()] = (b, ", ".join(filter(None, [had, "" if a.lower() == b.lower() else a.replace(",", " ")])))
        else:
            snippets[a.lower()] = (a, b.replace("\\n", "\n"))
    return Found(list(words.values()), list(snippets.values()))


def write(words: list[dict], snippets: list[dict]) -> str:
    """All of it as one CSV that read() and every spreadsheet understand."""
    out = io.StringIO()
    table = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\n")
    table.writerow(_OURS)
    for w in words:
        for s in [s.strip() for s in w["sounds"].split(",") if s.strip()] or [w["word"]]:
            table.writerow([s, w["word"], "word"])
    for s in snippets:
        table.writerow([s["trigger"], s["text"], "snippet"])
    return out.getvalue()
