"""Who speaks when: NVIDIA's Nemotron 3 Diarization (Streaming Sortformer) on ONNX Runtime.

The model hears a stretch of sound together with a small memory: some of the clearest moments of everyone who has spoken so far (the
speaker cache), and the last few seconds (the FIFO). So a recording can have any length, and a voice keeps its number from start to end.
The memory follows NVIDIA's design as published in Hugging Face Transformers (modular_nemotron3_diarization.py, Apache-2.0). It lives only
as long as the recording runs, and is never written to disk.
"""
from __future__ import annotations

import base64
import io
from pathlib import Path

import numpy as np

from .cohere import log_mel

VOICES = 8
STEP = 8             # spectrogram frames (10 ms) in one frame of the model (80 ms)
CHUNK, AHEAD = 340, 40  # at most this much at a time, and this much more to look ahead at. All of these in frames of the model
CACHE, FIFO = 264, 40
_BUDGET = CACHE // VOICES - 1  # places for each speaker, besides one of silence
SHORTEST = 0.6  # seconds: less than this in the middle of somebody else's words doesn't get a paragraph of its own


class Memory:
    """What the model remembers of the sound before. It travels between the app and the helper process as text."""

    def __init__(self, packed: str = ""):
        self.cache = np.zeros((0, 512), np.float32)
        self.heard = np.zeros((0, VOICES), np.float32)  # who spoke in each frame of the cache
        self.fifo = np.zeros((0, 512), np.float32)
        self.full = False  # the cache has been boiled down, and is no longer in the order of time
        if packed:
            got = np.load(io.BytesIO(base64.b64decode(packed)))
            self.cache, self.heard, self.fifo, self.full = got["cache"], got["heard"], got["fifo"], bool(got["full"])

    def pack(self) -> str:
        out = io.BytesIO()
        np.savez(out, cache=self.cache, heard=self.heard, fifo=self.fifo, full=self.full)
        return base64.b64encode(out.getvalue()).decode()

    def add(self, embeds: np.ndarray, probs: np.ndarray, silence: np.ndarray) -> None:
        """A chunk was heard. `probs` also has the frames of the memory, which come before it."""
        old = len(self.cache)
        if not self.full:
            self.heard = probs[:old]
        fifo = np.concatenate([self.fifo, embeds])
        out = max(0, len(fifo) - FIFO)
        cache, heard = np.concatenate([self.cache, fifo[:out]]), np.concatenate([self.heard, probs[old:old + out]])
        self.fifo = fifo[out:]
        if len(cache) > CACHE:
            keep = _best(heard)
            cache, heard = np.concatenate([cache, silence[None]])[keep], np.concatenate([heard, np.zeros((1, VOICES), np.float32)])[keep]
            self.full = True
        self.cache, self.heard = cache, heard


def _best(probs: np.ndarray) -> np.ndarray:
    """The CACHE frames worth remembering, by speaker: those where one voice is clear and alone, with a fair share for everybody."""
    n = len(probs)
    log, rest = np.log(np.maximum(probs, 0.25)), np.log(np.maximum(1 - probs, 0.25))
    score = log - rest + rest.sum(1, keepdims=True) + np.log(2)
    speech = probs > 0.5
    score[~speech] = -np.inf
    score[speech & (score <= 0) & ((score > 0).sum(0) >= _BUDGET // 2)] = -np.inf
    score[CACHE:] += 0.05  # a little ahead for what is new
    for share, boost in ((0.75, 2), (1.5, 1)):
        top = np.argsort(-score, axis=0, kind="stable")[:int(_BUDGET * share)]
        np.put_along_axis(score, top, np.take_along_axis(score, top, 0) + boost * np.log(2), 0)
    score = np.concatenate([score, np.full((1, VOICES), np.inf)]).T.ravel()  # and one place of silence for each
    top = np.sort(np.argsort(-score, kind="stable")[:CACHE])
    return np.where(np.isneginf(score[top]), n, top % (n + 1))[np.argsort(np.isneginf(score[top]), kind="stable")]


class Speakers:
    def __init__(self, folder: Path, threads: int):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads
        o.log_severity_level = 3
        self._net = ort.InferenceSession(str(next(iter(sorted(folder.glob("*.onnx"))))), o, providers=["CPUExecutionProvider"])

    def hear(self, samples: np.ndarray, memory: Memory) -> np.ndarray:
        """How sure it is that each voice speaks, every 10 ms: (frames, VOICES). NVIDIA lets it look 3 seconds ahead, but at the end of a piece,
        which is a pause, that makes no difference (error rates on three AMI meetings: 9.8, 17.4 and 8.8% instead of 9.6, 19.0 and 8.9%)."""
        mel = log_mel(samples)
        mel, out, at = mel[:len(mel) // STEP * STEP], [], 0
        while at < len(mel):
            n = CHUNK * STEP if len(mel) - at > (CHUNK + AHEAD) * STEP else len(mel) - at
            old = np.concatenate([memory.cache, memory.fifo])
            now = mel[at:at + n + AHEAD * STEP]
            logits, embeds, silence = self._net.run(None, {"input_features": now[None], "cached_embeds": old[None],
                                                           "attention_mask": np.ones((1, len(old) + len(now) // STEP), np.int64)})
            probs = 1 / (1 + np.exp(-np.clip(logits[0], -50, 50)))
            memory.add(embeds[0, -(len(now) // STEP):][:n // STEP], probs.reshape(-1, STEP, VOICES).mean(1), silence)
            out.append(probs[len(old) * STEP:][:n])
            at += n
        return np.concatenate(out) if out else np.zeros((0, VOICES), np.float32)

    def tell(self, samples: np.ndarray, memory: str = "", last: int = 0, pauses: bool = False) -> list:
        """What the helper process answers: [(from, to, voice) in samples, the memory for the next piece]. `pauses`: see paused()."""
        m = Memory(memory)
        probs = self.hear(samples, m)
        found = cut(samples, probs, last)
        return [paused(found, probs.max(1) > 0.3, 160) if pauses else found, m.pack()]


def turns(probs: np.ndarray, last: int = 0) -> list[tuple[int, int, int]]:
    """One voice at a time: (from, to, voice) in frames of 10 ms, without gaps. `last` is who spoke before, and keeps the word in silence.

    The cheapest way through: going against what the model heard costs something for every moment, and so does each change of speaker. So
    somebody who gets a word in while another talks on doesn't cut them off, and where two talk at once it stays with whoever has it."""
    p = probs[:len(probs) // 4 * 4].reshape(-1, 4, VOICES).mean(1)
    if not len(p):
        return [(0, len(probs), last)]
    gain = np.log(np.clip(p, 0.05, 0.95))
    price, everyone = SHORTEST * 25 * np.log(19) / 2, np.arange(VOICES)
    best, came = gain[0] + 0.1 * (everyone == last), []
    for g in gain[1:]:
        top = best.argmax()
        came.append(np.where(best >= best[top] - price, everyone, top))
        best = np.maximum(best, best[top] - price) + g
    path = [int(best.argmax())]
    for c in reversed(came):
        path.append(int(c[path[-1]]))
    path = np.array(path[::-1])
    ends = [*(np.flatnonzero(np.diff(path)) + 1).tolist(), len(path)]
    return [(a * 4, b * 4 if b < len(path) else len(probs), int(path[a])) for a, b in zip([0, *ends], ends)]


def cut(samples: np.ndarray, probs: np.ndarray, last: int = 0) -> list[tuple[int, int, int]]:
    """The same in samples, with every change of speaker at a quiet moment."""
    out, said = turns(probs, last), probs > 0.5
    edges = [0]
    for (a, b, one), (_, c, other) in zip(out, out[1:]):
        before, after = np.flatnonzero(said[a:b, one]), np.flatnonzero(said[b:c, other])
        lo, hi = a + int(before[-1]) + 1 if len(before) else b, b + int(after[0]) if len(after) else b
        first = edges[-1] // 160 + 5
        lo, hi = (max(lo, first), hi) if hi - max(lo, first) > 5 else (max(first, b - 20), min(c - 5, b + 20))  # between the two, or near the change if there is no gap
        x = samples[lo * 160:hi * 160]
        loud = np.convolve(np.square(x[:len(x) // 160 * 160]).reshape(-1, 160).sum(1), np.ones(5), "same")
        edges.append((lo + int(loud[2:-2].argmin()) + 2) * 160 + 80 if len(loud) > 5 else b * 160)
    return [(a, b, who) for a, b, (_, _, who) in zip(edges, [*edges[1:], len(samples)], out)]


def paused(turns: list[tuple[int, int, int]], on: np.ndarray, step: int) -> list[tuple[int, int, int]]:
    """The same turns, with a new one after every second of silence. For calls where the microphone is a sound of its own: what one side says while the
    other is quiet finds its place in between. `on`: is somebody talking, every `step` samples. Only silence at the very beginning is left out."""
    second, starts = 16000 // step, []
    if not len(on):
        return turns
    on = on & (np.convolve(on, np.ones(second), "same")[:len(on)] >= second / 10)  # a click isn't a word. What is shorter than a second comes back a second long
    for a, b, who in turns:
        at = np.flatnonzero(on[a // step:b // step])
        starts += [(max(a, a + (int(i) - second // 3) * step), who) for i in at[np.diff(at, prepend=-second - 1) > second]]
    return [(a, b, who) for (a, who), (b, _) in zip(starts, [*starts[1:], (turns[-1][1], 0)])] or turns


def loud(samples: np.ndarray) -> np.ndarray:
    """Is there more than the noise of the room, every 20 ms?"""
    x = samples[:len(samples) // 320 * 320].reshape(-1, 320)
    db = 20 * np.log10(np.sqrt((x * x).mean(1)) + 1e-9)
    return db > max(-60.0, min(-35.0, float(np.percentile(db, 10))) + 9) if len(x) else np.zeros(0, bool)


class Voices:
    """Tells the voices of one recording apart, piece by piece as it comes in."""

    def __init__(self, ear=None):
        self._ear = ear  # a localstt.Recognizer. Without one, only the streams are told apart
        self._memory, self._last = "", 0  # who spoke last
        self._numbers: dict[int, str] = {}

    def split(self, pcm: bytes, stream: str = "") -> list[tuple[int, int, str]]:
        """The next piece of a recording, cut into stretches of one voice: (from, to, who) in bytes. In a call, the microphone is a stream of its own called
        "you" and needs no telling apart. Everything else, such as the stream called "call", can have several people in it, who become s1, s2 and so on."""
        if stream == "you" or not self._ear:
            x = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
            return [(a * 2, b * 2, stream) for a, b, _ in paused([(0, len(x), 0)], loud(x), 320)]
        found, self._memory = self._ear.tell(pcm, self._memory, self._last, stream == "call")
        self._last = found[-1][2]
        return [(a * 2, b * 2, self._numbers.setdefault(voice, f"s{len(self._numbers) + 1}")) for a, b, voice in found]
