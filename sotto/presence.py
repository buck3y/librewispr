"""What Sotto is doing right now, as one line in a small file.

A mark in a terminal's status line has to be instant and can't start a program to ask. So the app writes "PROCESS ready", "PROCESS listening" or
"PROCESS tidying up" whenever that changes, and takes the file away when it closes. It never says what was heard."""
from __future__ import annotations

import os

from .config import CACHE_DIR
from .system import WINDOWS

FILE = CACHE_DIR / "state"
MARK = "▂▄▆▃▁"  # the five bars of the icon
_WORDS = {"recording": "listening", "processing": "tidying up"}
_said = ""


def tell(state: str) -> None:
    global _said
    line = f"{os.getpid()} {_WORDS.get(state, 'ready')}\n"
    if line == _said:
        return
    _said = line
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        new = FILE.with_name(f"state-{os.getpid()}")
        new.write_text(line)
        os.replace(new, FILE)
    except OSError:  # only ever a bonus
        pass


def alive() -> None:
    """Called now and then. Where the process can't be checked, a file that nobody has touched for a while means that Sotto crashed."""
    try:
        os.utime(FILE)
    except OSError:
        _again()


def _again() -> None:
    global _said
    if _said:
        state = next((k for k, v in _WORDS.items() if _said.endswith(f" {v}\n")), "")
        _said = ""
        tell(state)


def gone() -> None:
    global _said
    _said = ""
    try:
        if FILE.read_text().startswith(f"{os.getpid()} "):
            FILE.unlink()
    except OSError:
        pass


def now() -> str:
    """"ready", "listening", "tidying up", or nothing when Sotto isn't running."""
    try:
        pid, _, word = FILE.read_text().strip().partition(" ")
        if not WINDOWS:
            os.kill(int(pid), 0)
    except (OSError, ValueError):
        return ""
    return word if word in ("ready", *_WORDS.values()) else ""
