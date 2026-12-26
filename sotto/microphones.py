"""Which microphones there are, what they are called, and noticing on macOS and Windows when that changes.

There, sound comes in through PortAudio, which looks for microphones once, when it starts, and also settles then which one is the system's default. So
a headset that is connected later isn't there for it, until it is started again. That takes a moment and ends every recording. So it is only done when
the system says that something has changed, in the background, and never while something is being recorded. Linux is asked anew each time."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from collections.abc import Callable

from .system import LINUX, MAC, WINDOWS

LOOK_S = 2  # between two looks at whether something has changed. One takes about as long as reading a small file
SETTINGS = "ms-settings:privacy-microphone"
CUT = 31    # Windows hands PortAudio no more of a name than this
DEFAULT = {"value": "", "label": "System default"}

_lock = threading.RLock()  # held while PortAudio is started again, while a microphone is opened, and while the list is read
_open: list = []           # the microphones in use
_ready = None              # what keeps one of them open between two dictations: audio.Awake
_whole: dict[tuple, list[str]] = {}  # names in full, because asking Windows for them takes longer than opening a microphone may


def begin(open_: Callable):
    """Open a microphone. If that fails, it may have gone since PortAudio looked: start that again and try once more."""
    with _lock:
        try:
            source = open_()
        except Exception:
            if not renew():
                raise
            source = open_()
        _open.append(source)
    return source


def end(source) -> None:
    """It has been closed. Nobody waits for the lock here: the next microphone may just be opening, and what was said is wanted now."""
    _open.remove(source)


def kept_by(awake) -> None:
    global _ready
    _ready = awake


def _resting() -> bool:
    """Is what's open only being kept ready, and nobody is talking?"""
    return bool(_ready and _ready.resting) and len(_open) == 1


def renew() -> bool:
    """Have PortAudio look again. False if it can't be done now."""
    import sounddevice as sd
    with _lock:
        if _open:
            return False
        try:
            while sd._initialized:
                sd._terminate()
            sd._initialize()
        except sd.PortAudioError:
            return False
        _whole.clear()
        return True


def state():
    """Something that is different as soon as a microphone comes or goes, or another one is the default."""
    if WINDOWS:
        from .playing.windows import microphones
        return microphones()
    if MAC:
        from .desktop.macos import microphones
        return microphones()
    return None


def watch(changed: Callable[[], None], every: float = LOOK_S) -> threading.Event:
    """Calls changed() from a thread of its own, once PortAudio knows about it too. Until the event that it returns is set."""
    over = threading.Event()
    if LINUX:
        return over

    def work() -> None:
        found()  # this starts PortAudio, which takes a moment. Better now than with the first dictation
        known, meanwhile = state(), None
        while not over.wait(every):
            if _open:  # what is recorded with can show up as a device of its own, so this is compared with nothing from before
                if not _resting():
                    meanwhile = None
                elif meanwhile is None:
                    meanwhile = state()
                elif state() != meanwhile:  # a headset was connected, for example: let go of the other one, so that it's found
                    meanwhile = None
                    _ready.close(unused=True)
                continue
            meanwhile = None
            now = state()
            if now != known and renew():
                known = now
                changed()
    threading.Thread(target=work, name="sotto-microphones", daemon=True).start()
    return over


def found() -> list[dict]:
    """[{"value": how it is remembered in the settings, "label": what it is called}], the default first."""
    try:
        if LINUX:
            return [DEFAULT] + [{"value": s["name"], "label": s.get("description") or s["name"]} for s in _sources() if not s["name"].endswith(".monitor")]
        with _lock:
            import sounddevice as sd
            names = [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0 and d["hostapi"] == sd.default.hostapi]
        whole = in_full(names)
        # The short name is what older versions remembered. Two microphones with the same one can only be told apart by the whole name.
        return [DEFAULT] + [{"value": n if names.count(n) == 1 else full, "label": full} for n, full in zip(names, whole)]
    except Exception:  # no audio system at all: the default entry still makes sense
        return [DEFAULT]


def in_full(names: list[str]) -> list[str]:
    """The same names, those that Windows has cut off with the rest of them."""
    if not WINDOWS or not any(len(n) >= CUT for n in names):
        return names
    if (known := _whole.get(tuple(names))) is None:
        from .playing.windows import microphone_names
        rest, known = microphone_names(), []
        for n in names:
            full = next((f for f in rest if len(n) >= CUT and f.startswith(n)), "")
            if full:
                rest.remove(full)  # the next one with the same beginning is another
            known.append(full or n)
        _whole[tuple(names)] = known
    return known


def number(mic: str) -> tuple[int | None, str]:
    """PortAudio's number for a microphone, None for the default one, and its whole name. By number, because the same name is listed once for every Windows
    audio system, and a name that matches twice is an error."""
    import sounddevice as sd
    here = [(i, d["name"]) for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0 and d["hostapi"] == sd.default.hostapi]
    whole = in_full([name for _, name in here])
    if mic:
        for (i, name), full in zip(here, whole):
            if mic in (name, full):
                return i, full
    return None, next((full for (i, _), full in zip(here, whole) if i == sd.default.device["input"]), "")


def _sources() -> list[dict]:
    r = subprocess.run(["pactl", "-f", "json", "list", "sources"], capture_output=True, text=True, timeout=3)
    return json.loads(r.stdout)


def called(mic: str) -> str:
    """What the microphone is called that Linux records with, "" if it can't say."""
    try:
        mic = mic or subprocess.run(["pactl", "get-default-source"], capture_output=True, text=True, timeout=3).stdout.strip()
        return next((s.get("description") or s["name"] for s in _sources() if s["name"] == mic), "")
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return ""


def shared() -> bool:
    """Can one stay open between dictations? With PulseAudio and PipeWire that keeps nothing from anybody, and neither does it on macOS and Windows."""
    return not LINUX or bool(shutil.which("parecord"))


def wireless(mic: str) -> bool:
    """Headphones sound like a telephone for as long as their microphone is open, and a telephone that serves as one runs down. If it can't be known: yes."""
    try:
        if MAC:
            from .desktop.macos import microphone_goes_by
            return microphone_goes_by(mic) not in ("bltn", "usb ", "pci ", "thun", "fire")  # what is in the computer, or has a cable
        if WINDOWS:
            from .playing.windows import microphone_goes_by
            return (by := microphone_goes_by(mic).upper()) == "" or by.startswith("BTH") or "HANDS-FREE" in mic.upper()
        return "bluez" in mic + subprocess.run(["pactl", "info"], capture_output=True, text=True, timeout=3).stdout
    except Exception:  # an odd device, or none at all
        return True


def forbidden() -> bool:
    """Do the settings of Windows keep the microphone from programs like this one?"""
    if not WINDOWS:
        return False
    from .playing.windows import microphone_allowed
    return not microphone_allowed()


def open_settings() -> None:
    """The page of the system's settings where that is changed."""
    if WINDOWS:
        os.startfile(SETTINGS)
