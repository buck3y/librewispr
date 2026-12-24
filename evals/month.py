"""A month with LibreWispr for each of the invented people: weeks 1 to 3 are lived through and learned from, week 4 is the test.

  month.py HEARD.json live RATE        three weeks of dictating; RATE of the wrong ones get corrected (0.4)
  month.py HEARD.json pairs RATE       what a clean-up model would be trained on, CACHE/pairs-PERSON-RATE.json
  month.py HEARD.json test RATE WAY…   week 4 with: none, today, habits, nights, first10 (habits from the first ten corrections), 3like (that many earlier dictations in the request),
                                       3like+habits, 3like+nights (all of it, as in the app)

Clean-up runs on the built-in model. Every answer is kept in CACHE, so that a second run costs nothing."""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import people  # noqa: E402

from sotto import text  # noqa: E402
from sotto.client import Client  # noqa: E402
from sotto.config import DEFAULTS, Config  # noqa: E402
from sotto.habits import Earlier, Habits, learn  # noqa: E402
from sotto.learn import Personal  # noqa: E402
from sotto.overnight import study  # noqa: E402
from sotto.store import Store  # noqa: E402

CACHE = Path(os.environ.get("CACHE", Path.home() / ".cache/sotto-overnight"))
MODEL = os.environ.get("CLEANER", "text-edit-2b")  # or text-edit-0.8b, qwen3.5-4b, none
STORES = Path(os.environ.get("STORES", CACHE / f"month-{MODEL}"))
DAY = 86400


class Cached(Client):
    """The app's own client, remembering what the model answered."""

    def __init__(self, model: str = MODEL):
        c = Config(Path(tempfile.mkdtemp()) / "config.json")
        c.data |= {"llm_local": model, "stt_local": "cohere", "cleanup": model != "none"}
        super().__init__(c)
        self.model, self.asked = model, 0
        self._built_in = lambda: model
        adapter = os.environ.get("ADAPTER", "")  # one trained by research/overnight/textedit.py, and how much of it to use
        if adapter:
            self.local_llm.extra = ["--lora-scaled", f"{adapter}:{os.environ.get('SCALE', '1.0')}"]
        name = model + (f"-{Path(adapter).parent.name}-{os.environ.get('SCALE', '1.0')}" if adapter else "")
        self.memory = sqlite3.connect(str(CACHE / f"answers-{name}.db"))
        self.memory.execute("CREATE TABLE IF NOT EXISTS answers(k TEXT PRIMARY KEY, v TEXT)")

    def _stream(self, body, limit, first=60, builtin=False, pace=25, local=None):
        k = hashlib.sha256(json.dumps([body["messages"], limit], ensure_ascii=False).encode()).hexdigest()
        if row := self.memory.execute("SELECT v FROM answers WHERE k=?", (k,)).fetchone():
            return 200, json.loads(row[0])
        if not self.local_llm.ensure(self.model):
            raise SystemExit("the clean-up model didn't start")
        self.asked += 1
        status, out = super()._stream(body, limit, 60, builtin, 5, local)
        if status == 200:
            with self.memory:
                self.memory.execute("INSERT OR REPLACE INTO answers VALUES(?,?)", (k, json.dumps(out)))
        return status, out

    def polish(self, *a, **kw):
        self.local_llm.ready = lambda *_: True  # the server only starts when an answer isn't known yet
        return super().polish(*a, **kw)


def heard(path: str) -> dict[str, str]:
    return {k: v["raw"] for k, v in json.loads(Path(path).read_text()).items()}


def live(who: str, ears: dict, client: Client, rate: float, to: Path) -> Store:
    """Weeks 1 to 3, one dictation after another, learning the way LibreWispr does today."""
    to.unlink(missing_ok=True)
    store, dice = Store(to), random.Random(f"{who}{rate}")
    lines = [x for x in people.lines(who) if x.week < 4]
    for i, x in enumerate(lines):
        raw = ears[f"{who}-{x.n}"]
        out, polished = client.clean(raw, x.kind, DEFAULTS["styles"][x.kind], store.personal())
        store.add(raw, out, "", 5, 500, polished, True, kind=x.kind, plain=out)
        store.db.execute("UPDATE history SET ts=? WHERE id=(SELECT max(id) FROM history)", (1e9 + i / len(lines) * 21 * DAY,))
        store.learn_use(out)
        if people.edits(out, x.wanted) and dice.random() < rate:
            store.edit_history(store.history(limit=1)[0]["id"], x.wanted)
    store.db.commit()
    return store


def nights(store: Store) -> list:
    """Three weeks of nights, each one kept only if it helps with dictations it hasn't seen."""
    every, habits, seen = store.examples()[0], [], 0
    for day in range(1, 22):
        until = len(every) * day // 21
        if (n := study(every[:until], seen, habits, set())) and n.better:
            habits, seen = n.habits, until
    return habits


def week4(who: str) -> list[people.Line]:
    return [x for x in people.lines(who) if x.week == 4]


if __name__ == "__main__":
    ears, rate = heard(sys.argv[1]), sys.argv[3]
    STORES.mkdir(parents=True, exist_ok=True)
    client = Cached()
    names = os.environ.get("WHO", " ".join(people.NAMES)).split()
    if sys.argv[2] == "pairs":  # what a clean-up model would be trained on: every correction, and as many dictations that were fine
        for who in names:
            store = Store(STORES / f"{who}-{rate}.db")
            p, out, rows = store.personal(), [], store._all("SELECT raw, text, kind, edited FROM history ORDER BY ts, id")
            wrong = [r for r in rows if r["edited"]][:int(os.environ.get("FIRST", 10**6))]
            fine = [r for r in rows if not r["edited"]] if float(rate) == 1 else []  # with fewer corrections, "not corrected" doesn't mean "fine"
            for r in wrong + fine[:len(wrong)]:
                fixed, hints = p.fix(r["raw"])
                out.append({"messages": text.tuned_messages(fixed, r["kind"], DEFAULTS["styles"][r["kind"]], p.relevant(fixed), hints), "answer": r["text"]})
            to = CACHE / f"pairs-{who}-{rate}{'-' + os.environ['FIRST'] if 'FIRST' in os.environ else ''}.json"
            to.write_text(json.dumps(out, ensure_ascii=False))
            print(to.name, len(wrong), "corrections,", len(out), "in all")
    elif sys.argv[2] == "live":
        for who in names:
            s = live(who, ears, client, float(rate), STORES / f"{who}-{rate}.db")
            fixed = s.db.execute("SELECT count(*) FROM history WHERE edited<>''").fetchone()[0]
            print(who, "corrections:", fixed, "words:", len(s.words()), "confusions:", s.db.execute("SELECT count(*) FROM confusions").fetchone()[0], "asked:", client.asked, flush=True)
    else:
        first: list = []
        for way in [w for w in sys.argv[4:] if not w.startswith('-')]:
            total, row, fell = [], [], 0
            for who in names:
                store = Store(STORES / f"{who}-{rate}.db")
                p, habits, earlier = Personal([], {}) if way == "none" else store.personal(), [], None
                if way == "habits":      # learned from everything there is
                    habits = learn(store.examples()[0])
                elif n := re.fullmatch(r"first(\d+)", way):  # how many corrections does it take?
                    every = store.examples()[0]
                    corrected = [i for i, e in enumerate(every) if e.corrected][:int(n[1])]
                    habits = learn(every[:corrected[-1] + 1])
                elif way == "nights":    # the way the app does it: every night, and only what passes the check
                    habits = nights(store)
                use = Habits(habits)
                if "-v" in sys.argv and habits:
                    for h in habits:
                        print("   ", who, h)
                if m := re.fullmatch(r"(\d+)like(\+habits|\+nights)?", way):
                    earlier = Earlier(store.examples()[0])
                    earlier.like = lambda raw, kind, me=earlier, n=int(m[1]): Earlier.like(me, raw, kind, n)
                    if m[2]:  # the habits are for what is left after that; this is the quick way, learned without the examples
                        use = Habits(nights(store) if m[2] == "+nights" else learn(store.examples()[0]))
                pairs = []
                for x in week4(who):
                    raw = ears[f"{who}-{x.n}"]
                    out, polished = client.clean(raw, x.kind, DEFAULTS["styles"][x.kind], p, earlier=earlier)
                    fell += not polished
                    pairs.append((use.apply(out, x.kind), x.wanted))
                if "-w" in sys.argv:
                    for (g, w), x in zip(pairs, week4(who)):
                        if people.edits(g, w):
                            print(f"    {x.said}\n      heard  {ears[f'{who}-{x.n}']}\n      wrote  {g!r}\n      wanted {w!r}")
                total += pairs
                s = people.score(pairs)
                row.append(f"{who} {s['per100']:.1f} ({s['right']:.0f}%)" + (f" with {len(habits)}" if habits else ""))
            s = people.score(total)
            first = first or total
            low, high = people.surely(first, total)
            print(f"{way:8} all {s['per100']:.1f} per 100 words, {s['right']:.1f}% right, {fell} by rules only, compared with the first {low:+} to {high:+} |", ", ".join(row), flush=True)
    client.local_llm.stop()
