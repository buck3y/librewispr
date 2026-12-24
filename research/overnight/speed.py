"""How long does clean-up take, plain and with three earlier dictations in the request? One after the other, so that both meet the same computer.

  speed.py HEARD.json RATE [ENGINE OPTIONS]      stores as for evals/month.py"""
import statistics
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[2] / "evals")]
import month  # noqa: E402
import people  # noqa: E402

from sotto.config import DEFAULTS  # noqa: E402
from sotto.store import Store  # noqa: E402

ears, rate = month.heard(sys.argv[1]), sys.argv[2]
c = month.Cached()
c.local_llm.extra = sys.argv[3:]
took: dict[str, list[float]] = {"plain": [], "examples": []}
for who in ("developer", "nurse", "lawyer"):
    store = Store(month.STORES / f"{who}-{rate}.db")
    p, rows = store.personal(), store._all("SELECT raw, text, kind FROM history WHERE edited<>'' ORDER BY ts, id")
    for n, x in enumerate(month.week4(who)[:22]):
        raw = ears[f"{who}-{x.n}"]
        for way in ("plain", "examples") if n % 2 else ("examples", "plain"):
            c.like = month.nearest(raw, x.kind, rows, 3) if way == "examples" else None
            c.memory.execute("CREATE TEMP TABLE IF NOT EXISTS answers(k TEXT PRIMARY KEY, v TEXT)")  # hides the real one: nothing is remembered
            c.memory.execute("DELETE FROM temp.answers")
            t = time.monotonic()
            c.clean(raw, x.kind, DEFAULTS["styles"][x.kind], p)
            took[way].append(time.monotonic() - t)
for way, ts in took.items():
    ts = sorted(ts[4:])
    print(way, f"half within {statistics.median(ts):.2f} s, nine in ten within {ts[int(len(ts) * 0.9)]:.2f} s")
