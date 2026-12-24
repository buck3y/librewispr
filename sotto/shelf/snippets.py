"""snippets/NAME.md: the name is what you say, the text is what is typed. Where a name can't be a file's, the file begins with it:

    ---
    say: my "work" address
    ---
    1 Main Street"""
from __future__ import annotations

import re
import unicodedata

from .words import Mistake, lines

_RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)\s*(\.|$)")


def file_name(name: str, longest: int = 100) -> str:
    """The same or nearly the same, as every system takes it for a file or a folder."""
    name = unicodedata.normalize("NFC", re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', " ", name))).strip(" .")
    while len(name.encode()) > longest:
        name = name[:-1].rstrip(" .")
    return f"_{name}" if _RESERVED.match(name) else name or "unnamed"


def front(data: bytes) -> tuple[dict[str, str], str]:
    """The lines between --- and --- at the top of a file, and what comes after them."""
    text = lines(data)
    if text[0].rstrip() != "---":
        return {}, "\n".join(text)
    end = next((i for i, line in enumerate(text[1:], 1) if line.rstrip() == "---"), None)
    if end is None:
        raise Mistake(1, "this begins a part between two --- lines, and the second one is missing")
    said = {}
    for n, line in enumerate(text[1:end], 2):
        key, colon, value = line.partition(":")
        if line.strip() and not colon:
            raise Mistake(n, "up here, each line has to look like this: name: value")
        if line.strip():
            said[key.strip().lower()] = value.strip()
    return said, "\n".join(text[end + 1:])


def parse(stem: str, data: bytes) -> tuple[str, str]:
    said, text = front(data)
    if not text.strip():
        raise Mistake(1, "there's no text. To delete the snippet, delete the file")
    return said.get("say") or unicodedata.normalize("NFC", stem), text.removesuffix("\n")


def render(stem: str, trigger: str, text: str) -> bytes:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    said = trigger != stem or text.startswith("---")
    return (f"---\nsay: {trigger}\n---\n" * said + text + "\n").encode()
