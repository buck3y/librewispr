"""Two soft chimes, synthesised once into the cache folder."""
from __future__ import annotations

import subprocess
import wave

import numpy as np

from .config import CACHE_DIR

_NOTES = {"start": (587.3, 880.0), "stop": (880.0, 587.3)}
_RATE = 48000


def _render(name: str, path) -> None:
    out = np.zeros(int(_RATE * 0.26))
    for i, f in enumerate(_NOTES[name]):
        t = np.arange(int(_RATE * 0.19)) / _RATE
        tone = (np.sin(2 * np.pi * f * t) + 0.18 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 26) * np.minimum(1, t / 0.006)
        at = int(i * 0.065 * _RATE)
        out[at:at + len(tone)] += tone
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(_RATE)
        w.writeframes((out * 0.13 * 32767).astype("<i2").tobytes())


def play(name: str) -> None:
    path = CACHE_DIR / f"{name}.wav"
    try:
        if not path.exists():
            _render(name, path)
        subprocess.Popen(["paplay", "--client-name=Sotto", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass
