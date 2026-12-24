"""words.txt: names and terms, one on each line, with what they are misheard as.

    # Added by you
    Cloudflare: cloud flare, cloud flair
    Kubernetes

A line that begins with # is a remark. The headings say where a word came from; a word under none of them counts as added by the user."""
from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

HEADINGS = {"you": "Added by you", "fixed": "Learned from your corrections", "notes": "Learned from your notes", "used": "Learned from how you talk"}
START = "# The names and terms that Sotto knows, one on each line. After a colon: what they are misheard as, with commas in between.\n"
LONGEST = 200


class Mistake(Exception):
    """Somebody made a slip in a file. It is left alone, and this says where."""

    def __init__(self, line: int, what: str, path: Path | None = None):
        super().__init__(f"line {line}: {what}")
        self.line, self.what, self.path = line, what, path


class Word(NamedTuple):
    word: str
    sounds: str = ""
    source: str = "you"
    named: bool = False  # does the file say where it came from?


def lines(data: bytes) -> list[str]:
    """Text as its lines, whatever system wrote it."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise Mistake(data[:e.start].count(b"\n") + 1, "this isn't UTF-8 text") from None
    if "\x00" in text:
        raise Mistake(text[:text.index("\x00")].count("\n") + 1, "this isn't text")
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _entry(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    m = re.match(r"((?:\\.|[^\\:]|:(?=\S))*?)\s*(?::(?=\s|$)\s*(.*))?$", line) or re.match(r"(.*)()$", line)
    return re.sub(r"\\([\\:#])", r"\1", m[1]).strip(), ", ".join(s.strip() for s in (m[2] or "").split(",") if s.strip())


def _heading(line: str) -> str | None:
    said = line.strip().lstrip("#").strip().rstrip(":").lower() if line.strip().startswith("#") else ""
    return next((k for k, v in HEADINGS.items() if v.lower() == said), None)


def parse(data: bytes) -> list[Word]:
    out: dict[str, Word] = {}
    source, named = "you", False
    for n, line in enumerate(lines(data), 1):
        if (h := _heading(line)) is not None:
            source, named = h, True
        elif e := _entry(line):
            if not e[0]:
                raise Mistake(n, "there's no word before the colon")
            if len(line) > LONGEST:
                raise Mistake(n, "this is too long for a word")
            old = out.get(e[0])
            sounds = ", ".join(dict.fromkeys(s for s in (f"{old.sounds}, {e[1]}" if old else e[1]).split(", ") if s))
            out[e[0]] = Word(e[0], sounds, old.source if old else source, named)
    return list(out.values())


def _line(w: Word) -> str:
    word = w.word.replace("\\", "\\\\").replace("\n", " ")
    word = re.sub(r":(?=\s|$)", r"\\:", word)
    return ("\\" * word.startswith("#") + word) + (f": {w.sounds}" if w.sounds else "")


def render(want: list[Word], now: bytes | None) -> bytes:
    """The file with these words in it. Remarks, order, and lines that say the same already stay as they are."""
    if now is not None and {w.word: (w.sounds, w.source) for w in parse(now)} == {w.word: (w.sounds, w.source) for w in want}:
        return now
    left = {w.word: w for w in want}
    old = lines(now) if now is not None else START.rstrip("\n").split("\n")
    nl = "\r\n" if now and b"\r\n" in now else "\n"
    out: list[str] = []
    source, ends = "you", {}  # after which line a section ends
    for line in old:
        if (h := _heading(line)) is not None:
            source = h
        elif e := _entry(line):
            w = left.get(e[0])
            if not w or w.source != source and w.source in HEADINGS:
                continue  # gone, or it belongs under another heading now
            del left[e[0]]
            if e[1] != w.sounds:
                line = _line(w)
        out.append(line)
        if line.strip():
            ends[source] = len(out)
    while out and not out[-1].strip():
        out.pop()
    for kind in reversed(HEADINGS):
        new = [_line(w) for w in sorted((w for w in left.values() if w.source == kind or kind == "you" and w.source not in HEADINGS), key=lambda w: w.word.lower())]
        if not new:
            continue
        headed = any(_heading(line) == kind for line in out)
        if headed:
            at = min(ends.get(kind, len(out)), len(out))
            out[at:at] = new
        else:  # the headings come in their own order
            later = list(HEADINGS)[list(HEADINGS).index(kind) + 1:]
            at = next((i for i, line in enumerate(out) if _heading(line) in later), len(out))
            out[at:at] = ["", f"# {HEADINGS[kind]}", *new, *[""] * (at < len(out))] if out else [f"# {HEADINGS[kind]}", *new]
        ends = {k: v + (len(new) if v >= at else 0) for k, v in ends.items()}
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)) if now is None else "\n".join(out)
    return (text.rstrip("\n") + "\n").replace("\n", nl).encode()
