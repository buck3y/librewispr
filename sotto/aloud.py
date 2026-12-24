"""Reading an answer aloud, with a voice that is already on this computer. Nothing is downloaded, and the words go in through a pipe, where other programs can't see them."""
from __future__ import annotations

import shutil
import subprocess
import threading
from functools import lru_cache

from .system import MAC, WINDOWS

_SAPI = "[Console]::InputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak([Console]::In.ReadToEnd())"
_now: list[subprocess.Popen] = []


@lru_cache(maxsize=1)
def command() -> tuple[str, ...]:
    """What speaks here, or () if there is no voice."""
    if MAC:
        return ("say", "-f", "-")
    if WINDOWS:
        return ("powershell", "-NoProfile", "-NonInteractive", "-Command", _SAPI)
    for name, options in (("espeak-ng", ("--stdin",)), ("espeak", ("--stdin",)), ("spd-say", ("--wait", "--pipe-mode"))):
        if shutil.which(name) and (name != "spd-say" or _voices()):
            return (name, *options)
    return ()


def _voices() -> bool:
    """Speech Dispatcher is on most desktops, often without a single voice."""
    try:
        return len(subprocess.run(["spd-say", "-L"], capture_output=True, text=True, timeout=5).stdout.splitlines()) > 1
    except (OSError, subprocess.TimeoutExpired):
        return False


def say(words: str) -> None:
    """Returns at once."""
    hush()
    if not command():
        return
    quiet = {"creationflags": 0x08000000} if WINDOWS else {}
    try:
        p = subprocess.Popen(command(), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **quiet)
    except OSError:
        return
    _now.append(p)

    def feed() -> None:
        try:
            p.communicate(words.encode())
        except (OSError, ValueError):
            pass
    threading.Thread(target=feed, daemon=True).start()


def hush() -> None:
    """Stop talking, for example because the user starts to."""
    while _now:
        p = _now.pop()
        if p.poll() is None:
            p.kill()
            if p.args[0] == "spd-say":  # the talking is done by a service
                subprocess.Popen(["spd-say", "--stop"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
