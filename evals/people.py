"""Invented people and a month of their dictations: what each of them said, and what they wanted to have written.

evals/people/*.txt holds one dictation a line: the kind of app, then the words, with {spoken|written} where the two differ.
Weeks 1 to 3 are for learning. Week 4 is the test, and nothing may be learned from it."""
from __future__ import annotations

import random
import re
from dataclasses import dataclass
from pathlib import Path

NAMES = ("developer", "nurse", "luthier", "lawyer", "bilingual")
ASIDE = ("teacher", "accountant")  # written before the last changes to the method and measured once, at the very end


@dataclass(frozen=True)
class Line:
    who: str
    week: int
    n: int
    kind: str    # chat, work, email, prompts, other
    said: str
    wanted: str


def lines(who: str) -> list[Line]:
    out, week = [], 0
    for row in (Path(__file__).parent / "people" / f"{who}.txt").read_text(encoding="utf-8").splitlines():
        if m := re.match(r"== week (\d)", row):
            week = int(m[1])
        elif m := re.match(r"(\w+) \| (.+)", row):
            said, wanted = (" ".join(re.sub(r"\{([^{}|]*)\|([^{}|]*)\}", rf"\{i}", m[2]).split()) for i in (1, 2))
            assert not set("{|}") & set(said + wanted), row
            out.append((week, m[1], said, wanted))
    out.sort(key=lambda r: r[0])  # stable: a week may be written in several pieces
    return [Line(who, w, i, k, s, t[:1].upper() + t[1:] if s[:1].isupper() and not re.match(r"(kubectl|mangrove|p9|s4)", t) else t) for i, (w, k, s, t) in enumerate(out)]


# --- how much is still wrong? ---------------------------------------------------------------------------------

def tokens(text: str) -> list[str]:
    """Words as they count for the score: punctuation around a word doesn't, nor does a capital that only starts a sentence.
    Capitals inside a sentence, signs and digits do."""
    out, start = [], True
    text = text.replace("’", "'").replace("\u00a0", " ").replace("\u202f", " ")
    for w in text.split():
        core = w.strip(".,;:!\"'()[]*“”„-") if w not in ("&", "?") else w
        core = core.rstrip("?") if core != "?" else core
        if start and core[1:] == core[1:].lower():
            core = core.lower()
        start = bool(re.search(r"[.!?:]$", w)) and not re.fullmatch(r"(z|ggf|usw|z\. ?B|Dr|Mr|Mrs|Ms)\.", w)
        if core:
            out.append(core)
    return out


def edits(got: str, wanted: str) -> int:
    """Words to change, add or delete until it is right."""
    a, b = tokens(got), tokens(wanted)
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            new.append(min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (x != y)))
        row = new
    return row[-1]


def score(pairs: list[tuple[str, str]]) -> dict:
    """pairs of (what came out, what was wanted)"""
    wrong = [edits(g, w) for g, w in pairs]
    words = sum(len(tokens(w)) for _, w in pairs)
    return {"n": len(pairs), "right": round(100 * sum(e == 0 for e in wrong) / max(1, len(pairs)), 1), "per100": round(100 * sum(wrong) / max(1, words), 1)}


def surely(before: list[tuple[str, str]], after: list[tuple[str, str]], times: int = 2000) -> tuple[float, float]:
    """Between which two values the change in words to fix per 100 lies, 95 times out of 100, if other dictations of the same people had been the test."""
    rows = [(edits(a, w), edits(b, w), len(tokens(w))) for (a, w), (b, _) in zip(before, after)]
    dice, found = random.Random(1), []
    for _ in range(times):
        some = dice.choices(rows, k=len(rows))
        found.append(100 * (sum(r[1] for r in some) - sum(r[0] for r in some)) / sum(r[2] for r in some))
    found.sort()
    return round(found[int(times * 0.025)], 1), round(found[int(times * 0.975)], 1)


if __name__ == "__main__":
    for who in NAMES + ASIDE:
        ls = lines(who)
        print(who, len(ls), "dictations,", sum(x.week == 4 for x in ls), "of them in week 4,", sum(len(x.wanted.split()) for x in ls), "words")
        for x in ls[:2] + ls[-2:]:
            print("   ", x.week, x.kind, "|", x.said, "->", x.wanted)
