"""Microphone capture: 16 kHz mono PCM kept in memory, plus level bands and pause detection."""
from __future__ import annotations

import io
import shlex
import shutil
import subprocess
import threading
import wave
from collections.abc import Callable

import numpy as np

RATE = 16000
CHUNK = 640  # bytes: 20 ms
BANDS = 7
_EDGES = np.geomspace(110, 5200, BANDS + 1)
_WINDOW = np.hanning(640)
_FREQS = np.fft.rfftfreq(640, 1 / RATE)
_BINS = [np.flatnonzero((_FREQS >= lo) & (_FREQS < hi)) for lo, hi in zip(_EDGES, _EDGES[1:])]
_BINS = [b if len(b) else np.array([int(np.argmin(abs(_FREQS - (lo + hi) / 2)))])
         for b, lo, hi in zip(_BINS, _EDGES, _EDGES[1:])]


def wav_bytes(pcm: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return out.getvalue()


def record_command(mic: str = "", override: str = "") -> list[str]:
    if override:
        return shlex.split(override)
    if shutil.which("parecord"):  # starts in ~50 ms; pw-record takes ~150 ms and clips the first syllable
        cmd = ["parecord", "--raw", f"--rate={RATE}", "--channels=1", "--format=s16le", "--latency-msec=20",
               "--client-name=Sotto"]
        return cmd + ([f"--device={mic}"] if mic else [])
    if shutil.which("pw-record"):
        return ["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16"] + (["--target", mic] if mic else []) + ["-"]
    raise RuntimeError("Install pulseaudio-utils (parecord) to record audio")


class PauseDetector:
    """Decides, chunk by chunk, whether someone is talking, relative to the room's own noise."""

    def __init__(self):
        self.floor = None
        self.quiet_ms = 0
        self.spoke = False
        self.peak = -90.0

    def feed(self, db: float) -> None:
        self.floor = db if self.floor is None else max(-75.0, min(db, self.floor + 0.05))
        self.peak = max(self.peak, db)
        if db > self.floor + 10 and db > -58:
            self.spoke = True
            self.quiet_ms = 0
        else:
            self.quiet_ms += 20


class Recorder:
    """Runs the capture command. `on_segment(pcm)` receives finished stretches of speech, cut at
    pauses, so long dictations are transcribed while the speaker is still talking."""

    MIN_SEGMENT_S = 12

    def __init__(self, command: list[str], on_segment: Callable[[bytes], None], on_level: Callable[[list], None],
                 on_error: Callable[[str], None]):
        self.command, self.on_segment, self.on_level, self.on_error = command, on_segment, on_level, on_error
        self.vad = PauseDetector()
        self.total = 0  # bytes captured
        self._buf = bytearray()
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._stopping = False
        self._ref = 1.0  # loudest band seen recently, for scaling the waveform

    @classmethod
    def pause_needed(cls, seconds: float) -> float:
        """How long a pause (ms) ends a segment. Fussy at first, then less so as the segment grows."""
        if seconds < cls.MIN_SEGMENT_S:
            return float("inf")
        return 600 if seconds < 15 else 400 if seconds < 25 else 240

    def start(self) -> None:
        self._proc = subprocess.Popen(self.command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self._thread = threading.Thread(target=self._run, name="sotto-mic", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        assert self._proc and self._proc.stdout
        recent = np.zeros(640, dtype=np.float32)
        n = 0
        while True:
            chunk = self._proc.stdout.read(CHUNK)
            if len(chunk) < CHUNK:
                break
            self._buf += chunk
            self.total += CHUNK
            x = np.frombuffer(chunk, dtype="<i2").astype(np.float32)
            db = float(20 * np.log10(np.sqrt(np.mean(x * x)) / 32768 + 1e-9))
            if self.total > RATE * 2 * 0.1:  # ignore the microphone's switch-on pop
                self.vad.feed(db)
            recent = np.concatenate([recent[320:], x])
            n += 1
            if n % 2 == 0:
                self.on_level(self._bands(recent))
            if self.vad.quiet_ms >= self.pause_needed(len(self._buf) / (RATE * 2)):
                # Leave half the pause on each side so no word loses its edge.
                keep = self.vad.quiet_ms // 40 * CHUNK
                seg, self._buf = bytes(self._buf[:-keep]), self._buf[-keep:]
                self.on_segment(seg)
        if not self._stopping:
            self.on_error("The microphone stopped" if self.total else "Can't open the microphone")

    def _bands(self, x: np.ndarray) -> list[float]:
        mag = np.abs(np.fft.rfft(x * _WINDOW)) / 640
        vals = np.array([np.sqrt(np.mean(mag[b] ** 2)) for b in _BINS]) * np.linspace(1, 3.2, BANDS)  # speech tilts down
        self._ref = max(float(vals.max()), self._ref * 0.995, 12.0)
        return [float(v) for v in np.clip((vals / self._ref) ** 0.6, 0, 1)]

    def stop(self) -> bytes:
        """Stop and return whatever hasn't been handed to on_segment yet."""
        self._stopping = True
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
        if self._thread:
            self._thread.join(2)
        if self._proc and self._proc.poll() is None:
            self._proc.kill()
        if self._proc:
            self._proc.wait()
        return bytes(self._buf)

    @property
    def seconds(self) -> float:
        return self.total / (RATE * 2)

    @property
    def muted(self) -> bool:
        return self.total > RATE and self.vad.peak <= -85
