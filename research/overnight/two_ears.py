"""What does the small speech model mishear from this voice? A larger one listens to the same sound at night, and no corrections are needed.

  two_ears.py SOUND [TIMES]     SOUND/heard-cohere.json and heard-cohere-2b.json come from speak.py hear. TIMES: how often it has to happen (2)

Learns from weeks 1 to 3 which words the small model gets wrong where the larger one hears something else, and tries that list on week 4. Speech only: what was
said against what was heard, so that clean-up doesn't blur the picture."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[2]), str(Path(__file__).parents[2] / "evals")]
import people  # noqa: E402

from sotto.habits import Example, Habits, learn  # noqa: E402
from sotto.learn import Personal, Term, corrections, ordinary  # noqa: E402


def words(t: str) -> list[str]:
    return [w.lower() for w in people.tokens(t)]


def wrong(pairs) -> float:
    """Words misheard per 100. "blood pressure" for "BP" is no mistake of the ear, so the reference is what was said."""
    from whisper_normalizer.english import EnglishTextNormalizer
    import jiwer
    n = EnglishTextNormalizer()
    return 100 * jiwer.wer([n(a) for a, _ in pairs], [n(b) for _, b in pairs])


sound, times = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 2
small, big = (json.loads((sound / f"heard-{m}.json").read_text()) for m in ("cohere", "cohere-2b"))
total: dict[str, list] = {}
for who in people.NAMES:
    lines = people.lines(who)
    found: Counter = Counter()
    for x in lines:
        if x.week < 4:
            k = f"{who}-{x.n}"
            found.update(set(corrections(small[k]["raw"], big[k]["raw"])))
    pairs = {p: n for p, n in found.items() if n >= times and not all(ordinary(w) for w in p[1].split())}
    names = Personal([Term(w, uses=n) for (_, w), n in pairs.items()], pairs)
    rows = [Example("", small[f"{who}-{x.n}"]["raw"], big[f"{who}-{x.n}"]["raw"], True) for x in lines if x.week < 4]
    habits = Habits(learn(rows))
    test = [x for x in lines if x.week == 4]
    ways = {"small": lambda r, k: r, "+names": lambda r, k: names.fix(r)[0], "+habits": lambda r, k: habits.apply(r, ""), "big": lambda r, k: big[k]["raw"]}
    row = []
    for name, way in ways.items():
        got = [(x.said, way(small[f"{who}-{x.n}"]["raw"], f"{who}-{x.n}")) for x in test]
        total.setdefault(name, []).extend(got)
        row.append(f"{name} {wrong(got):.1f}")
    print(f"{who:10}", ", ".join(row), "| learned", [f"{a} -> {b}" for a, b in list(pairs)[:8]], [f"{h.said} -> {h.typed}" for h in habits.all[:12]])
print("all       ", ", ".join(f"{k} {wrong(v):.1f}" for k, v in total.items()))
