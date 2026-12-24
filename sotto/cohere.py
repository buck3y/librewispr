"""Cohere Transcribe 2.0 Nano on ONNX Runtime: log-mel features, one encoder pass, greedy decoding.

Follows the tensor contract documented by sherpa-onnx's export script (Apache-2.0,
scripts/cohere_transcribe/v2). The model was trained with NeMo-style features, reproduced here in NumPy.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

import numpy as np

LANGUAGES = ("ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh")
_END = 3
_AT_ONCE = 96  # tokens of a draft checked together
_NEAR = 8      # where a draft is wrong, it goes on at the same word at most this much later


@lru_cache(maxsize=1)
def _mel_filters() -> np.ndarray:
    """128 triangular filters on the Slaney mel scale, area-normalised, for a 512-point FFT at 16 kHz."""
    def mel(f):
        f = np.asarray(f, dtype=np.float64)
        return np.where(f < 1000, f * 3 / 200, 15 + np.log(np.maximum(f, 1) / 1000) * 27 / np.log(6.4))

    def hz(m):
        return np.where(m < 15, m * 200 / 3, 1000 * np.exp((m - 15) * np.log(6.4) / 27))
    edges = hz(np.linspace(mel(0), mel(8000), 130))
    freqs = np.linspace(0, 8000, 257)
    up = (freqs[None] - edges[:-2, None]) / (edges[1:-1] - edges[:-2])[:, None]
    down = (edges[2:, None] - freqs[None]) / (edges[2:] - edges[1:-1])[:, None]
    return (np.maximum(0, np.minimum(up, down)) * (2 / (edges[2:] - edges[:-2]))[:, None]).astype(np.float32)


def log_mel(x: np.ndarray) -> np.ndarray:
    """(frames, 128), a frame every 10 ms."""
    x = np.concatenate([x[:1], x[1:] - 0.97 * x[:-1]])
    frames = max(2, len(x) // 160)
    x = np.pad(x, 256)
    window = np.zeros(512, np.float32)
    window[56:456] = np.hanning(400)
    cut = np.lib.stride_tricks.sliding_window_view(x, 512)[::160][:frames] * window
    power = np.abs(np.fft.rfft(cut, axis=1)).astype(np.float32) ** 2
    return np.log(power @ _mel_filters().T + 2 ** -24)


def features(x: np.ndarray) -> np.ndarray:
    """(128, frames), each band normalised over the clip."""
    out = log_mel(x)
    out = out - out.mean(axis=0)
    return (out / (np.sqrt((out ** 2).sum(axis=0) / (len(out) - 1)) + 1e-5)).T.astype(np.float32)


class Halt:
    """Stops the model in the middle of its work: somebody is waiting for something more important."""

    def __init__(self):
        import onnxruntime as ort
        self.options, self.over = ort.RunOptions(), False

    def now(self) -> None:
        self.over = self.options.terminate = True


def _follows(draft: Sequence[int], place: int, out: list[int]) -> int | None:
    """Where the draft goes on after what has been written. `place`: up to there, it is used up."""
    if not out:
        return 0 if draft else None
    return next((i + 1 for i in range(max(0, place - 1), min(len(draft) - 1, place + _NEAR)) if draft[i] == out[-1]), None)


class Cohere:
    def __init__(self, folder: Path, threads: int):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads = threads
        o.log_severity_level = 3
        self._enc, self._dec = (ort.InferenceSession(str(next(iter(sorted(folder.glob(f"*{part}*.onnx"))))), o, providers=["CPUExecutionProvider"])
                                for part in ("encoder", "decoder"))
        rows = [line.rsplit(" ", 1) for line in (folder / "tokens.txt").read_text(encoding="utf-8").split("\n") if line]
        self._ids = {t: int(i) for t, i in rows}
        self._tokens = {i: t for t, i in self._ids.items()}
        self._cache = tuple(d if isinstance(d, int) else 1 for d in self._dec.get_inputs()[1].shape)

    def transcribe(self, samples: np.ndarray, language: str = "", clean: bool = False, draft: Sequence[int] = (), halt: Halt | None = None) -> str:
        """`draft`: the tokens heard in an earlier, shorter part of the same sound. The words are what they would be without it, but writing them
        one by one takes most of the time, while checking a whole draft takes about as long as three of them. What was heard is in `tokens`,
        also when it was halted."""
        self.tokens: list[int] = []
        if len(samples) < 1600:
            return ""
        lang = language if language in LANGUAGES else "unklang"
        prompt = [self._ids[t] for t in ("\u2581", "<|startofcontext|>", "<|startoftranscript|>", "<|pnc|>", "<|clean|>" if clean else "<|verbatim|>", f"<|{lang}|>")]
        ck, cv = self._enc.run(None, {"mel": features(samples)[None]}, halt and halt.options)
        k = v = np.zeros(self._cache, np.float32)
        step, at, out, place = prompt, 0, self.tokens, 0
        limit = min(max(32, int(len(samples) / 16000 * 12)), self._cache[3] - len(prompt))  # no speaker says more; stops runaway repeats
        while len(out) < limit:
            start = _follows(draft, place, out)
            guess = list(draft[start:start + min(_AT_ONCE, limit - len(out) - 1)]) if start is not None else []
            logits, k, v = self._dec.run(None, {"tokens": np.array([step + guess], np.int64), "in_n_layer_self_k_cache": k, "in_n_layer_self_v_cache": v,
                                                "n_layer_cross_k": ck, "n_layer_cross_v": cv, "offset": np.array(at, np.int64)}, halt and halt.options)
            best = logits[0, len(step) - 1:].argmax(1).tolist()
            right = next((i for i, g in enumerate(guess) if g != best[i]), len(guess))
            if right:
                place = start + right
            at += len(step) + right  # what comes after that is written over
            new = [*guess[:right], best[right]]
            if new[-1] == _END:
                out += new[:-1]
                break
            out += new
            step = new[-1:]
        text = "".join(t for t in (self._tokens[i] for i in out) if not (t.startswith("<|") and t.endswith("|>")))
        # Rare characters are spelled out in bytes: <0xE4><0xBD>...
        raw = b"".join(bytes([int(p[3:5], 16)]) if re.fullmatch(r"<0x[0-9A-Fa-f]{2}>", p) else p.encode() for p in re.split(r"(<0x[0-9A-Fa-f]{2}>)", text))
        return raw.decode("utf-8", "replace").replace("\u2581", " ").strip()
