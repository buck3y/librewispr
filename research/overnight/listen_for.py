"""Speech recognition that knows which words this person uses, without training anything.

Cohere's decoder writes a text piece by piece. Wherever one of the person's own words could be starting, this follows that possibility as well, gives
it a little credit for every letter that fits, and takes the credit back if the word isn't finished. Nothing happens where no such word could be."""
from __future__ import annotations

import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[2]))
from sotto.cohere import _END, LANGUAGES, Cohere, features  # noqa: E402


@dataclass
class _Path:
    score: float
    ids: list[int]
    k: np.ndarray
    v: np.ndarray
    logits: np.ndarray
    open: tuple = ()          # the person's words this may be in the middle of: (word, letters so far)
    credit: float = 0.0       # given for them, not earned yet
    fresh: bool = True        # a new word may start here
    done: bool = False
    marks: list = field(default_factory=list)


class Listener(Cohere):
    def __init__(self, folder: Path, threads: int):
        super().__init__(folder, threads)
        self._piece = {i: t.replace("\u2581", " ").lower() for i, t in self._tokens.items() if not t.startswith("<")}
        self._starts: dict[str, list[int]] = defaultdict(list)
        for i, t in self._piece.items():
            if t.strip():
                self._starts[t[:2]].append(i)

    def listen_for(self, words: list[str]) -> None:
        self._words = [" " + w.lower() for w in dict.fromkeys(words) if len(w) >= 4]
        self._next: dict[tuple[int, int], list[int]] = {}

    def _continues(self, w: int, at: int) -> list[int]:
        """Pieces that carry on word number w from letter `at`."""
        key = (w, at)
        if key not in self._next:
            rest = self._words[w][at:]
            options = self._starts.get(rest[:2], []) + (self._starts.get(rest[:1], []) if len(rest) > 1 else [])
            self._next[key] = [i for i in options if rest.startswith(self._piece[i])]
        return self._next[key]

    def _step(self, ids, k, v, at, ck, cv):
        logits, k, v = self._dec.run(None, {"tokens": np.array([ids], np.int64), "in_n_layer_self_k_cache": k, "in_n_layer_self_v_cache": v,
                                            "n_layer_cross_k": ck, "n_layer_cross_v": cv, "offset": np.array(at, np.int64)})
        x = logits[0, -1].astype(np.float32)
        x = x - x.max()
        return x - np.log(np.exp(x).sum()), k, v

    def transcribe(self, samples: np.ndarray, language: str = "", clean: bool = False, per_letter: float = 0.6, reach: float = 6.0, keep: float = 4.0, most: int = 4) -> str:
        lang = language if language in LANGUAGES else "unklang"
        prompt = [self._ids[t] for t in ("\u2581", "<|startofcontext|>", "<|startoftranscript|>", "<|pnc|>", "<|clean|>" if clean else "<|verbatim|>", f"<|{lang}|>")]
        ck, cv = self._enc.run(None, {"mel": features(samples)[None]})
        zero = np.zeros(self._cache, np.float32)
        logits, k, v = self._step(prompt, zero, zero, 0, ck, cv)
        limit = min(max(32, int(len(samples) / 16000 * 12)), self._cache[3] - len(prompt))
        paths, self.runs = [_Path(0.0, [], k, v, logits)], 1
        for n in range(limit):
            new: list[tuple[float, _Path, int, tuple, float]] = []
            for p in paths:
                if p.done:
                    new.append((p.score + p.credit, p, -1, (), 0.0))
                    continue
                best = int(p.logits.argmax())
                tries = {best}
                live = [(w, at) for w, at in p.open] + [(w, 0) for w in range(len(self._words))]
                for w, at in live:
                    for i in self._continues(w, at):
                        if p.logits[i] > p.logits[best] - reach:
                            tries.add(i)
                for i in tries:
                    piece = self._piece.get(i, "")
                    opened, credit = [], 0.0
                    for w, at in live:
                        rest = self._words[w][at:]
                        if piece and rest.startswith(piece):
                            opened.append((w, at + len(piece)))
                            credit = max(credit, per_letter * (at + len(piece) - 1))
                    earned = 0.0
                    if p.open and (i == _END or not piece[:1].isalnum()) and any(at == len(self._words[w]) for w, at in p.open):
                        earned = p.credit  # the word is complete, and nothing was glued to it
                    score = p.score + float(p.logits[i]) + earned
                    new.append((score + credit, p, i, tuple(opened), credit))
            new.sort(key=lambda t: -t[0])
            top, seen, paths = new[0][0], set(), []
            for total, p, i, opened, credit in new:
                if total < top - keep or len(paths) == most:
                    break
                if i == -1:
                    paths.append(p)
                    continue
                key = tuple(p.ids + [i])
                if key in seen:
                    continue
                seen.add(key)
                q = _Path(total - credit, [*p.ids, i], p.k, p.v, p.logits, opened, credit, done=i == _END)
                paths.append(q)
            if paths[0].done:
                break
            for q in paths:
                if not q.done:
                    q.logits, q.k, q.v = self._step([q.ids[-1]], q.k, q.v, len(prompt) + len(q.ids) - 1, ck, cv)
                    self.runs += 1
        out = [i for i in max(paths, key=lambda p: p.score + (p.credit if any(at == len(self._words[w]) for w, at in p.open) else 0)).ids if i != _END]
        return self.text(out)

    def text(self, out: list[int]) -> str:
        import re
        text = "".join(t for t in (self._tokens[i] for i in out) if not (t.startswith("<|") and t.endswith("|>")))
        raw = b"".join(bytes([int(p[3:5], 16)]) if re.fullmatch(r"<0x[0-9A-Fa-f]{2}>", p) else p.encode() for p in re.split(r"(<0x[0-9A-Fa-f]{2}>)", text))
        return raw.decode("utf-8", "replace").replace("\u2581", " ").strip()
