"""What LibreWispr is doing right now, as one line in a small file.

A mark in a terminal's status line has to be instant and can't start a program to ask. So the app writes "PROCESS ready", "PROCESS listening" or
"PROCESS tidying up" whenever that changes, and takes the file away when it closes. It never says what was heard.

The second line is where the app's socket is. Coding agents start programs with another temporary folder, or without DISPLAY, and those can't work it out.
The third is there while it listens: thirteen bars, as high as those in the pill, about ten times a second."""
from __future__ import annotations

import os

from .config import CACHE_DIR
from .system import WINDOWS

FILE = CACHE_DIR / "state"
MARK = "▂▄▆▃▁"  # the five bars of the icon
_WORDS = {"recording": "listening", "processing": "tidying up"}
_BLOCKS = "▁▂▃▄▅▆▇█"
_said = _door = ""


def bars(bands: list[float]) -> str:
    """The pill's bars as text: low voices in the middle, consonants at the edges. The same sum as in ui/Sotto/Bars.qml."""
    return "".join(_BLOCKS[round(max(0.0, min(1.0, bands[band] * (1 - band * 0.055))) * 7)] for band in (abs(i - 6) for i in range(13)))


def tell(state: str, door: str = "", shown: str = "") -> None:
    global _said, _door
    _door = door or _door
    line = f"{os.getpid()} {_WORDS.get(state, 'ready')}\n{_door}\n" + (f"{shown}\n" if shown else "")
    if line == _said:
        return
    _said = line
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        new = FILE.with_name(f"state-{os.getpid()}")
        new.write_text(line, encoding="utf-8")
        os.replace(new, FILE)
    except OSError:  # only ever a bonus
        pass


def alive() -> None:
    """Called now and then. Where the process can't be checked, a file that nobody has touched for a while means that LibreWispr crashed."""
    try:
        os.utime(FILE)
    except OSError:
        _again()


def _again() -> None:
    global _said
    if _said:
        state = next((k for k, v in _WORDS.items() if f" {v}\n" in _said), "")
        _said = ""
        tell(state)


def gone() -> None:
    global _said
    _said = ""
    try:
        if FILE.read_text(encoding="utf-8").startswith(f"{os.getpid()} "):
            FILE.unlink()
    except OSError:
        pass


def now() -> str:
    """"ready", "listening", "tidying up", or nothing when LibreWispr isn't running."""
    try:
        pid, _, word = FILE.read_text(encoding="utf-8").split("\n")[0].partition(" ")
        if not WINDOWS:
            os.kill(int(pid), 0)
    except (OSError, ValueError):
        return ""
    return word if word in ("ready", *_WORDS.values()) else ""


def shown() -> str:
    """The mark, or while something is heard, bars as high as those in the pill."""
    try:
        now = FILE.read_text(encoding="utf-8").split("\n")[2]
    except (OSError, IndexError):
        return MARK
    return now if now and set(now) <= set(_BLOCKS) else MARK


def door() -> str:
    try:
        return FILE.read_text(encoding="utf-8").split("\n")[1]
    except (OSError, IndexError):
        return ""
