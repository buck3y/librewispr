"""Speech recognition that listens for the words a person uses, without training anything. An experiment: it hears more of them (61% -> 66% to 68%), but the
dictionary already repairs most of the same ones afterwards, so that little is left in the finished text (17.5 -> 17.4 words to fix per 100). See README.md."""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[2]))
from sotto.cohere import _END, LANGUAGES, Cohere, features  # noqa: E402

# Listening for the words someone is known to use. Wherever one of them could be starting, that possibility is followed as well as the model's own first
# choice. It gets a little credit for every letter that fits, and loses it if the word isn't finished. Nothing happens where no such word could be.
CREDIT = 0.6   # for a letter, in the model's own currency: the logarithm of a probability
REACH = 6.0    # how much less likely than the first choice a piece of such a word may be
KEEP = 4.0     # how far behind the best a possibility may fall
MOST = 4       # possibilities at a time


@dataclass
class _Path:
    """One way of writing down what is said, so far."""
    score: float
    ids: list[int]
    k: np.ndarray
    v: np.ndarray
    odds: np.ndarray           # of every piece coming next
    open: tuple = ()           # the words it may be in the middle of: (which, letters so far)
    credit: float = 0.0        # given for them and not earned yet
    done: bool = False


class Listener(Cohere):
    def __init__(self, folder: Path, threads: int):
        super().__init__(folder, threads)
        self._words: list[str] = []
        self._next: dict[tuple[int, int], list[int]] = {}
        self._pieces = {i: t.replace("\u2581", " ").lower() for i, t in self._tokens.items() if not t.startswith("<")}
        self._starts: dict[str, list[int]] = defaultdict(list)
        for i, t in self._pieces.items():
            if t.strip():
                self._starts[t[:2]].append(i)

    def transcribe(self, samples: np.ndarray, language: str = "", clean: bool = False, words: list[str] = ()) -> str:
        lang = language if language in LANGUAGES else "unklang"
        prompt = [self._ids[t] for t in ("\u2581", "<|startofcontext|>", "<|startoftranscript|>", "<|pnc|>", "<|clean|>" if clean else "<|verbatim|>", f"<|{lang}|>")]
        ck, cv = self._enc.run(None, {"mel": features(samples)[None]})
        limit = min(max(32, int(len(samples) / 16000 * 12)), self._cache[3] - len(prompt))

        def step(ids: list[int], k: np.ndarray, v: np.ndarray, at: int):
            logits, k, v = self._dec.run(None, {"tokens": np.array([ids], np.int64), "in_n_layer_self_k_cache": k, "in_n_layer_self_v_cache": v,
                                                "n_layer_cross_k": ck, "n_layer_cross_v": cv, "offset": np.array(at, np.int64)})
            return logits[0, -1], k, v
        out = self._listen_for([w for w in words if len(w) > 3], prompt, np.zeros(self._cache, np.float32), step, limit)
        text = "".join(t for t in (self._tokens[i] for i in out) if not (t.startswith("<|") and t.endswith("|>")))
        raw = b"".join(bytes([int(p[3:5], 16)]) if re.fullmatch(r"<0x[0-9A-Fa-f]{2}>", p) else p.encode() for p in re.split(r"(<0x[0-9A-Fa-f]{2}>)", text))
        return raw.decode("utf-8", "replace").replace("\u2581", " ").strip()

    def _carry_on(self, word: int, at: int) -> list[int]:
        """The pieces that could come next in a word, from letter `at`."""
        if (word, at) not in self._next:
            rest = self._words[word][at:]
            self._next[word, at] = [i for start in {rest[:2], rest[:1]} for i in self._starts.get(start, ()) if rest.startswith(self._pieces[i])]
        return self._next[word, at]

    def _listen_for(self, words: list[str], prompt: list[int], zero: np.ndarray, step, limit: int) -> list[int]:
        if words := [" " + w.lower() for w in dict.fromkeys(words)]:
            if words != self._words:
                self._words, self._next = words, {}

        def odds(logits: np.ndarray) -> np.ndarray:
            x = logits.astype(np.float32)
            x -= x.max()
            return x - np.log(np.exp(x).sum())
        logits, k, v = step(prompt, zero, zero, 0)
        paths = [_Path(0.0, [], k, v, odds(logits))]
        for _ in range(limit):
            options: list[tuple[float, float, _Path, int, tuple]] = []  # with credit, credit, path, piece, words
            for p in paths:
                if p.done:
                    options.append((p.score, 0.0, p, -1, ()))
                    continue
                best = int(p.odds.argmax())
                live = [*p.open, *((w, 0) for w in range(len(words)))]
                finished = any(at == len(words[w]) for w, at in p.open)
                for i in {best, *(i for w, at in live for i in self._carry_on(w, at) if p.odds[i] > p.odds[best] - REACH)}:
                    piece = self._pieces.get(i, "")
                    into = tuple((w, at + len(piece)) for w, at in live if piece and words[w].startswith(piece, at))
                    credit = CREDIT * max((at - 1 for _, at in into), default=0)
                    earned = p.credit if finished and not piece[:1].isalnum() else 0.0  # the word is complete, and nothing was glued to it
                    options.append((p.score + float(p.odds[i]) + earned + credit, credit, p, i, into))
            options.sort(key=lambda o: -o[0])
            # What the model would have written by itself stays in the race: credit comes early, and mustn't push it out before it has caught up.
            own, top, seen, paths = max(options, key=lambda o: o[0] - o[1]), options[0][0], set(), []
            for o in options:
                total, credit, p, i, into = o
                if o is not own and (total < top - KEEP or len(paths) >= MOST):
                    continue
                if i == -1:
                    paths.append(p)
                elif (key := (*p.ids, i)) not in seen:
                    seen.add(key)
                    paths.append(_Path(total - credit, [*p.ids, i], p.k, p.v, p.odds, into, credit, i == _END))
            if paths[0].done:
                break
            for p in paths:
                if not p.done:
                    logits, p.k, p.v = step(p.ids[-1:], p.k, p.v, len(prompt) + len(p.ids) - 1)
                    p.odds = odds(logits)
        return [i for i in paths[0].ids if i != _END]
