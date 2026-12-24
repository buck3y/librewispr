"""Saying what Sotto is doing, in a small file that the marks in coding agents read. What is in it, and why, is in sotto_cli/presence.py, which reads it."""
from __future__ import annotations

import os

from sotto_cli.presence import FILE, MARK

_WORDS = {"recording": "listening", "processing": "tidying up"}
_said = _door = ""


def tell(state: str, door: str = "", shown: str = "") -> None:
    """`shown` is what the mark shows, word for word."""
    global _said, _door
    _door = door or _door
    word = _WORDS.get(state, "ready")
    shown = "".join(c for c in shown if c.isprintable()) or (MARK if word == "ready" else f"{MARK} {word}")
    _write(f"{os.getpid()} {word}\n{_door}\n{shown}\n")


def _write(text: str) -> None:
    global _said
    if text == _said:
        return
    _said = text
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        new = FILE.with_name(f"state-{os.getpid()}")
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:  # it can show a few words of what was said
            f.write(text)
        os.replace(new, FILE)
    except OSError:  # only ever a bonus
        pass


def alive() -> None:
    """Called now and then. Where the process can't be checked, a file that nobody has touched for a while means that Sotto crashed."""
    global _said
    try:
        os.utime(FILE)
    except OSError:
        text, _said = _said, ""
        if text:
            _write(text)


def gone() -> None:
    global _said
    _said = ""
    try:
        if FILE.read_text(encoding="utf-8").startswith(f"{os.getpid()} "):
            FILE.unlink()
    except OSError:
        pass
