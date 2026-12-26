"""What this computer is playing, as sound to write down: the captured app alone where that can be told apart, otherwise everything.

Every system provides the same names:

  available()               can what the computer plays be recorded here?
  Playing(pid, name, window)   the sound of that app, or without one, of everything. start(lane), stop(), and `alone`: is it only that app right now?
                            Until the app itself has been heard, everything is recorded: a call whose sound comes from an unexpected
                            place must not end as an empty page.
  mic_in_use()              is another app using a microphone? That is how a call is told from a window that is only open
  permission() / ask_permission()   what the user still has to allow, if anything
"""
from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable

import numpy as np

RATE, CHUNK = 16000, 640  # as in audio.py: 20 ms of 16-bit mono
_READY, _MOST = CHUNK * 5, RATE * 2  # start after 100 ms, so that small delays don't tear holes; never lag more than a second

if sys.platform == "darwin":
    from .macos import Playing, ask_permission, available, mic_in_use, permission
elif sys.platform == "win32":
    from .windows import Playing, ask_permission, available, mic_in_use, permission
else:
    from .linux import Playing, ask_permission, available, mic_in_use, permission

__all__ = ["Mixed", "Playing", "WithMicrophone", "ask_permission", "available", "echo", "mic_in_use", "permission", "spoken"]


class Lane:
    """Sound that arrives in its own time, waiting to be mixed."""

    def __init__(self):
        self._data, self._lock, self._flowing = bytearray(), threading.Lock(), False
        self.over = False  # nothing more will come

    def put(self, pcm: bytes) -> None:
        with self._lock:
            self._data += pcm
            if len(self._data) > _MOST:
                del self._data[:len(self._data) - _READY]

    def take(self) -> bytes | None:
        with self._lock:
            self._flowing = len(self._data) >= (CHUNK if self._flowing or self.over else _READY)
            if not self._flowing:
                return None
            out = bytes(self._data[:CHUNK])
            del self._data[:CHUNK]
            return out


class Mixed:
    """What the computer plays and the microphone as one source for a Recorder. Either can be switched while it runs.

    It keeps time by itself: a paused video and a muted call send nothing at all, and the times in the transcript have to stay right."""

    def __init__(self, on_trouble: Callable[[str], None] = lambda why: None, aside: Callable[[], bool] = lambda: False):
        self.on_trouble = on_trouble  # the microphone stopped by itself; the rest goes on
        self.aside = aside            # is what the microphone hears right now meant for somebody else? Then there's silence instead
        self.playing = self.mic = None
        self._lanes: dict[str, list[Lane]] = {"playing": [], "mic": []}
        self._lock, self._stopped, self._next = threading.Lock(), threading.Event(), 0.0

    def _lane(self, of: str) -> Lane:
        lane = Lane()
        with self._lock:
            self._lanes[of].append(lane)
        return lane

    def hear_computer(self, playing) -> None:
        """Take this instead of what was heard so far. None: nothing."""
        old, self.playing = self.playing, playing
        if old:
            old.stop()
        with self._lock:
            self._lanes["playing"] = []
        if playing:
            playing.start(lambda: self._lane("playing"))

    def hear_mic(self, source) -> None:
        old, self.mic = self.mic, source
        if old:
            old.stop()
        with self._lock:
            self._lanes["mic"] = []
        if source:
            threading.Thread(target=self._pump, args=(source, self._lane("mic")), name="sotto-voice", daemon=True).start()

    def _pump(self, source, lane: Lane) -> None:
        heard = False
        while chunk := source.read():
            lane.put(bytes(len(chunk)) if self.aside() else chunk)
            heard = True
        source.close()
        if source is self.mic and not self._stopped.is_set():
            self.mic = None
            self.on_trouble("The microphone stopped" if heard else "Can't open the microphone")

    def read(self) -> bytes:
        now = time.monotonic()
        if now - self._next > 2:  # the first time, or the computer slept
            self._next = now
        self._next += CHUNK / 2 / RATE
        if self._stopped.wait(max(0.0, self._next - now)):
            return b""
        heard = []
        with self._lock:
            for lanes in self._lanes.values():
                for lane in list(lanes):
                    if chunk := lane.take():
                        heard.append(np.frombuffer(chunk, "<i2"))
                    elif lane.over:
                        lanes.remove(lane)
        if not heard:
            return bytes(CHUNK)
        return heard[0].tobytes() if len(heard) == 1 else np.clip(np.sum(heard, axis=0, dtype=np.int32), -32768, 32767).astype("<i2").tobytes()

    def stop(self) -> None:
        self._stopped.set()
        for source in (self.playing, self.mic):
            if source:
                source.stop()

    def close(self) -> None:
        pass


class WithMicrophone(Mixed):
    """A long recording that also hears what the computer plays. Without its microphone, it ends."""

    def __init__(self, mic):
        super().__init__(lambda why: self._stopped.set())
        self.hear_mic(mic)
        self.hear_computer(Playing())


def spoken(pcm: bytes) -> bool:
    """Is there more in it than silence or a quiet room? Speech models make up words when there's nothing to hear."""
    x = np.frombuffer(pcm[:len(pcm) // CHUNK * CHUNK], "<i2").astype(np.float32).reshape(-1, CHUNK // 2)
    if not len(x):
        return False
    db = 20 * np.log10(np.sqrt((x * x).mean(1)) / 32768 + 1e-9)
    return bool((db > max(-60.0, float(np.percentile(db, 10)) + 9)).sum() >= 8 or np.percentile(db, 10) > -35)


def echo(mic: np.ndarray, call: np.ndarray) -> bool:
    """Is what the microphone heard only the call coming out of the speakers? Both as loudness for each 20 ms. An echo rises and falls with
    the original, up to half a second later. Somebody who answers does so in the pauses."""
    if len(mic) < 50 or call.max(initial=-90) < -55:
        return False
    mic = np.maximum(mic, -70)
    best = 0.0
    for late in range(0, 26):
        a, b = mic[late:], np.maximum(call[:len(mic) - late], -70)
        n = min(len(a), len(b))
        if n >= 50 and (sa := a[:n].std()) > 0.5 and (sb := b[:n].std()) > 0.5:
            best = max(best, float(((a[:n] - a[:n].mean()) * (b[:n] - b[:n].mean())).mean() / (sa * sb)))
    return best > 0.6
