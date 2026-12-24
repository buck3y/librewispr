"""One night after three weeks, for each invented person: what does it decide, and how long does it take?   night.py RATE"""
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[2] / "evals")]
import month  # noqa: E402
import people  # noqa: E402

from sotto import overnight  # noqa: E402
from sotto.config import DEFAULTS  # noqa: E402
from sotto.habits import Habits  # noqa: E402
from sotto.store import Store  # noqa: E402

client = month.Cached()
for who in people.NAMES:
    store = Store(month.STORES / f"{who}-{sys.argv[1]}.db")
    examples, personal, t = store.examples()[0], store.personal(), time.time()
    night = overnight.study(examples, 0, [], set())
    learned = time.time() - t
    habits = Habits(night.habits if night.better else [])
    got = overnight.try_showing(examples, habits, lambda e, earlier: client.clean(e.raw, e.kind, DEFAULTS["styles"][e.kind], personal, earlier=earlier)[0])
    print(f"{who}: habits {len(habits.all)}, words to fix in {night.tested} unseen dictations {night.before} -> {night.after}, {learned:.1f} s |"
          f" showing earlier ones: {got[1]} -> {got[2]} in {got[0]}, {time.time() - t - learned:.0f} s", flush=True)
client.local_llm.stop()
