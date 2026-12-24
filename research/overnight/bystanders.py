"""Do habits touch text they have nothing to do with? Each person's habits on 240 transcripts of strangers: meetings, podcasts, speeches, readings.

  bystanders.py STORES RATE ROWS.json"""
import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[2]), str(Path(__file__).parents[2] / "evals")]
import people  # noqa: E402

from sotto.habits import Habits, learn  # noqa: E402
from sotto.store import Store  # noqa: E402

texts = [r["text"][:1].upper() + r["text"][1:] for r in json.loads(Path(sys.argv[3]).read_text())]
for who in people.NAMES:
    habits = Habits(learn(Store(Path(sys.argv[1]) / f"{who}-{sys.argv[2]}.db").examples()[0]))
    for kind in ("other", "work", "email"):
        hit = [(t, habits.apply(t, kind)) for t in texts if habits.apply(t, kind) != t]
        print(who, kind, len(hit), "of", len(texts), "changed", [f"{a.said}->{a.typed}" for a in habits.all if any(Habits([a]).apply(t, kind) != t for t in texts)][:12])
