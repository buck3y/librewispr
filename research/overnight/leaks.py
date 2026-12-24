"""Do words from earlier dictations turn up in new ones? Looks at every answer to week 4 with three examples in the request.

  leaks.py HEARD.json RATE      after evals/month.py HEARD.json test RATE 3like"""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[2] / "evals")]
import month  # noqa: E402
import people  # noqa: E402

from sotto.config import DEFAULTS  # noqa: E402
from sotto.habits import Earlier  # noqa: E402
from sotto.store import Store  # noqa: E402


def words(t: str) -> list[str]:
    return [w.lower() for w in people.tokens(t)]


ears, rate = month.heard(sys.argv[1]), sys.argv[2]
c, n, bad, again = month.Cached(), 0, 0, 0
polish = type(c).polish


def count(self, *a, **kw):
    global again
    again += len(a) == 6  # the second try, without examples
    return polish(self, *a, **kw)


type(c).polish = count
for who in people.NAMES:
    store = Store(month.STORES / f"{who}-{rate}.db")
    p, earlier = store.personal(), Earlier(store.examples()[0])
    for x in month.week4(who):
        raw, style = ears[f"{who}-{x.n}"], DEFAULTS["styles"][x.kind]
        out, plain = c.clean(raw, x.kind, style, p, earlier=earlier)[0], c.clean(raw, x.kind, style, p)[0]
        shown = {w for _, t in earlier.like(raw, x.kind) for w in words(t)}
        strange = [w for w in words(out) if w in shown and w not in words(raw) + words(plain) + words(x.wanted)]
        n += 1
        if strange:
            bad += 1
            print(f"{who} | {raw}\n    {out!r}\n    from earlier dictations: {strange}")
print(f"{bad} of {n} dictations with something from another one; {again - 0} asked again")
c.local_llm.stop()
