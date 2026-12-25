"""Quiet sounds for starting and stopping, made to be heard hundreds of times a day: low, soft at the start, and gone quickly.

They are synthesised once into the cache folder."""
from __future__ import annotations

import wave

import numpy as np

from .config import CACHE_DIR
from .system import play as _play

CHOICES = {"felt": "Felt piano", "drop": "Water drop", "wood": "Wood", "off": "None"}
_RATE, _VERSION = 48000, 3


def _note(hz, seconds: float, fade: float, attack: float = 0.016, warmth: float = 0.07) -> np.ndarray:
    """One rounded tone. hz may be a number, or an array for a tone that glides."""
    t = np.arange(int(_RATE * seconds)) / _RATE
    phase = 2 * np.pi * np.cumsum(np.broadcast_to(hz, t.shape)) / _RATE
    rise = 0.5 - 0.5 * np.cos(np.pi * np.minimum(1, t / attack))  # no click
    end = np.minimum(1, (seconds - t) / 0.03)
    return (np.sin(phase) + warmth * np.sin(2 * phase)) * rise * np.exp(-t / fade) * end


def _mix(*parts: tuple[float, float, np.ndarray]) -> np.ndarray:
    """[(starts at, loudness, tone)]"""
    out = np.zeros(max(int(at * _RATE) + len(x) for at, _, x in parts))
    for at, loud, x in parts:
        i = int(at * _RATE)
        out[i:i + len(x)] += loud * x
    return out


def _glide(a: float, b: float, seconds: float, within: float = 0.07) -> np.ndarray:
    t = np.arange(int(_RATE * seconds)) / _RATE
    return b + (a - b) * np.exp(-t / within * 3)


def render(style: str, name: str) -> np.ndarray:
    start = name == "start"
    if style == "drop":
        x = _note(_glide(310, 430, 0.26) if start else _glide(400, 290, 0.24), 0.26 if start else 0.24, 0.06, 0.010, 0.03)
    elif style == "wood":
        body = 233 if start else 196
        x = _mix((0, 1, _note(body, 0.14, 0.028, 0.004, 0.12)), (0, 0.18, _note(body * 2.7, 0.08, 0.012, 0.003, 0)))
    else:  # an open fifth that settles, then its lower note alone
        x = _mix((0, 1, _note(294, 0.34, 0.085)), (0.05, 0.62, _note(440, 0.32, 0.075))) if start else _mix((0, 0.85, _note(294, 0.32, 0.08)))
    return x / np.abs(x).max() * (0.085 if start else 0.065)


# The notes above, as (lowest, highest) in Hz, how many overtones a small speaker adds that matter, and how far a microphone smears them.
_NOTES = {"felt": (((294, 294), (440, 440)), 4, 45), "drop": (((290, 430),), 3, 60), "wood": (((196, 233), (529, 629)), 3, 60)}


def bands(style: str) -> list[tuple[int, int]]:
    """Where these sounds are to be found, in Hz. The microphone of a laptop hears them as well, and they have a pitch like a voice."""
    notes, times, wide = _NOTES.get(style, ((), 0, 0))
    return [(low * n - wide, high * n + wide) for low, high in notes for n in range(1, times + 1)]


def play(name: str, style: str = "felt") -> None:
    if style not in CHOICES or style == "off":
        return
    path = CACHE_DIR / f"{style}-{name}-{_VERSION}.wav"
    try:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")  # it gets its name once it's whole: a sound cut short by a full disk would stay so for good
            try:
                with wave.open(str(part), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(_RATE)
                    w.writeframes((render(style, name) * 32767).astype("<i2").tobytes())
                part.replace(path)
            finally:
                part.unlink(missing_ok=True)
        _play(path)
    except OSError:
        pass
