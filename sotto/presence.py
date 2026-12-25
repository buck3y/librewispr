"""What LibreWispr is doing right now, as one line in a small file.

A mark in a terminal's status line has to be instant and can't start a program to ask. So the app writes "PROCESS ready", "PROCESS listening" or
"PROCESS tidying up" whenever that changes, and takes the file away when it closes. It never says what was heard.

The second line is where the app's socket is. Coding agents start programs with another temporary folder, or without DISPLAY, and those can't work it out.
The third is there while it listens: thirteen bars, as high as those in the pill, about ten times a second."""
from __future__ import annotations

import os
import threading
from contextlib import suppress

from .config import CACHE_DIR
from .system import WINDOWS

FILE = CACHE_DIR / "state"
MARK = "▂▄▆▃▁"  # the five bars of the icon
_WORDS = {"recording": "listening", "processing": "tidying up"}
_BLOCKS = "▁▂▃▄▅▆▇█"
_said = _door = ""
_change, _due, _writer, _busy = threading.Condition(), {}, None, False


def bars(bands: list[float]) -> str:
    """The pill's bars as text: low voices in the middle, consonants at the edges. The same sum as in ui/Sotto/Bars.qml."""
    return "".join(_BLOCKS[round(max(0.0, min(1.0, bands[band] * (1 - band * 0.055))) * 7)] for band in (abs(i - 6) for i in range(13)))


def tell(state: str, door: str = "", shown: str = "") -> None:
    global _said, _door
    _door = door or _door
    line = f"{os.getpid()} {_WORDS.get(state, 'ready')}\n{_door}\n" + (f"{shown}\n" if shown else "")
    if line != _said:
        _said = line
        _soon(line)


def alive() -> None:
    """Called now and then. Where the process can't be checked, a file that nobody has touched for a while means that LibreWispr crashed."""
    _soon()


def gone() -> None:
    global _said
    _said = ""
    _soon("")
    settled()


def _soon(line: str | None = None) -> None:
    """Leave it for a thread to write. On a busy disk that can take a second, and whoever calls this is about to open the microphone, or to type. Only the newest line
    counts. None: only say that we are still here."""
    global _writer
    with _change:
        if line is not None:
            _due["line"] = line
        elif "line" not in _due:
            _due["touch"] = ""
        if not (_writer and _writer.is_alive()):
            _writer = threading.Thread(target=_write, name="sotto-presence", daemon=True)
            _writer.start()
        _change.notify_all()


def settled(limit: float = 1.0) -> bool:
    """Wait until all of it is written."""
    with _change:
        return _change.wait_for(lambda: not _due and not _busy, limit)


def _write() -> None:
    global _busy
    while True:
        with _change:
            _busy = False
            _change.notify_all()
            _change.wait_for(lambda: _due)
            line, _busy = _due.get("line"), True
            _due.clear()
        with suppress(OSError):  # only ever a bonus
            if line == "":
                if FILE.read_text(encoding="utf-8").startswith(f"{os.getpid()} "):
                    FILE.unlink()
            elif line or not FILE.exists():
                _put(line or _said)
            else:
                os.utime(FILE)


def _put(line: str) -> None:
    if line:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        new = FILE.with_name(f"state-{os.getpid()}")
        new.write_text(line, encoding="utf-8")
        os.replace(new, FILE)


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
