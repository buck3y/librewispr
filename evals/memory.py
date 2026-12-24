"""Does LibreWispr find what somebody said, and answer from it? A made-up half year with questions whose answers are known, in evals/memory.

  uv run python evals/memory.py find                      only finding: is the right moment among those found? No model needed
  uv run python evals/memory.py builtin                   answers from the notes model of the Models page
  uv run python evals/memory.py http://localhost:11434/v1 MODEL    answers from any server (SOTTO_KEY for its key)
  SET=tune …                                              the questions that may be looked at while changing things: "tune", "seen", "final", "last" and "end". The result comes from "fresh"
  -v shows every answer, not only the wrong ones
"""
from __future__ import annotations

import os
import random
import re
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent / "memory"
NOW = datetime(2026, 12, 21, 10).timestamp()
DICTIONARY = [("Priya", "pria, freya"), ("Hetzner", "hats ner, hertz ner"), ("Ishii", "e she, ishy"), ("Tidepool", "tide pool"), ("Okafor", "oak a for"), ("Reyes", "rays"), ("Jonas", "jonah's"), ("Stripe", "")]
# What the rest of a working day sounds like: nothing in here answers a question, and much of it looks as if it could.
EVERYDAY = {
    "code": ("Rename {a} to {b} and run the tests again.", "Why is {a} so slow? Measure it first and don't change anything.", "Add a test for {a}.", "Move {a} into a file of its own.", "Explain what {a} does in three sentences.", "Undo the last change to {a}, it broke {b}.",
             "The page with {a} looks odd on a small screen.", "Write a comment above {a}, it's not obvious.", "Commit this with a short message.", "Look for other places where {a} and {b} do the same thing.", "Stop. That's not what I meant, only change {a}.",
             "Continue where you left off.", "Yes, do that.", "Show me the difference before you commit.", "Is there a simpler way to write {a}?", "Remove the debug output from {a}.", "Handle the case where {a} is empty.", "Check whether {a} is still used anywhere."),
    "chat": ("Running ten minutes late, sorry!", "Can we talk at {t}?", "Thanks, that was quick.", "I'm at the {p}, back in an hour.", "Do we still have {f} at home?", "Did you see my message about the {p}?", "Lunch at {t}?", "I'll bring {f}.", "Sounds good, see you at {t}.",
             "The train is late again.", "Can you call me when you're free?", "I left my keys at the {p}, great start to the day.", "Let's do that next week.", "Nice, thank you!", "How was the {p}?"),
}
FILL = {"a": "the booking form|the week view|the mail template|the login page|the class card|the invoice list|the settings page|the search index|the import job|the calendar store|the user menu|the date helper".split("|"),
        "b": "the preview|the header|the old version|the export|the summary|the footer|the sidebar".split("|"), "t": "nine|half past ten|one|quarter to three|six|eight".split("|"),
        "p": "office|bakery|library|pharmacy|gym|market|station".split("|"), "f": "bread|coffee|tomatoes|rice|apples|cheese".split("|")}
ROOT = "/home/maya/code/"


def live(path: Path) -> None:
    """Put the half year into a database of its own."""
    from sotto.store import Store
    s, rnd = Store(path), random.Random(7)
    for word, sounds in DICTIONARY:
        s.add_word(word, sounds)

    def said(when: datetime, where: str, text: str) -> None:
        app, folder = ("ghostty", ROOT + where) if where[0] != "@" else (where[1:], "")
        s.db.execute("INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms,folder) VALUES(?,?,?,?,?,?,?,?)", (when.timestamp(), text, text, app, len(text.split()), 3, 600, folder))
    for line in (HERE / "dictations.txt").read_text(encoding="utf-8").splitlines():
        if line and line[0] != "#":
            day, at, rest = line.split(" ", 2)
            said(datetime.fromisoformat(f"{day} {at}"), *rest.split(": ", 1))
    for _ in range(260):
        when = datetime.fromtimestamp(rnd.uniform(datetime(2026, 6, 22, 8).timestamp(), datetime(2026, 12, 18, 18).timestamp())).replace(hour=rnd.randint(8, 18))
        kind = rnd.choice(["code", "code", "chat"])
        said(when, rnd.choice(["tidepool-api", "tidepool-web", "homelab", "ledger"]) if kind == "code" else rnd.choice(["@Slack", "@WhatsApp"]),
             rnd.choice(EVERYDAY[kind]).format(**{k: rnd.choice(v) for k, v in FILL.items()}))
    for block in (HERE / "recordings.txt").read_text(encoding="utf-8").split("\n== ")[1:]:
        head, body = block.split("\n", 1)
        spoken, written = body.split("\n--\n")
        (day, at, kind, length), title = head.split(" | ")[0].split(), head.split(" | ")[1]
        clock = lambda t: sum(int(x) * 60 ** i for i, x in enumerate(reversed(t.split(":"))))
        id_ = s.db.execute("INSERT INTO notes(started,title,seconds,kind,written) VALUES(?,?,?,?,?)", (datetime.fromisoformat(f"{day} {at}").timestamp(), title, clock(length), kind, written.strip())).lastrowid
        for n, line in enumerate(spoken.strip().splitlines()):
            t, words = line.split(" ", 1)
            s.db.execute("INSERT INTO parts(note,n,start,raw,text) VALUES(?,?,?,?,?)", (id_, n, clock(t), words, words))
    s.db.commit()


def questions(which: str) -> list[dict]:
    out: list[dict] = []
    for line in (HERE / "questions.txt").read_text(encoding="utf-8").splitlines():
        if not line or line[0] == "#":
            continue
        head, q, must, mustnt, days = ([c.strip() for c in re.split(r"\s\|(?=\s|$)", line if line[0] != "+" else "+ |" + line[1:])] + ["", ""])[:5]
        before = out[-1] if head == "+" else None
        set_, kind, *asked = head.split() if not before else (before["set"], "follow-up")
        out.append({"q": q, "must": [] if must == "-" else [m.strip() for m in must.split("&&")], "none": must == "-", "mustnt": mustnt, "days": days.split(), "before": before, "set": set_, "kind": kind,
                    "now": before["now"] if before else datetime.fromisoformat(" ".join(asked)).timestamp() if asked else NOW})
    return [q for q in out if q["set"] == which]


def finding(memory, personal, asked: list[dict], loud: bool, more=lambda q: ()) -> None:
    """How often is a moment from the right day, with the answer in it, among the first 1, 3 and 10?"""
    asked, at, ms = [q for q in asked if q["days"]], {1: 0, 3: 0, 10: 0}, []
    for q in asked:
        got = memory.find(q["q"], personal, 10, q["now"], more(q))
        ms.append(got.ms)
        place = next((i for i, m in enumerate(got.moments, 1) if f"{datetime.fromtimestamp(m.ts):%Y-%m-%d}" in q["days"]), 99)
        for k in at:
            at[k] += place <= k
        if place > 3 or loud:
            print(f"{place if place < 99 else '-':>3}  {q['q']}\n       " + "\n       ".join(f"{m.score:5.1f} {datetime.fromtimestamp(m.ts):%Y-%m-%d} {m.source:7} {m.text[:110]!r}" for m in got.moments[:3]))
    print(f"\n{len(asked)} questions with an answer. The right day is first: {at[1]}, among the first 3: {at[3]}, among the first 10: {at[10]}. {sum(ms) / len(ms):.1f} ms on average, {max(ms):.1f} at most")


def answering(recall, personal, asked: list[dict], loud: bool) -> None:
    """Right, wrong, or "I can't find that", for questions with an answer and for those without."""
    count, ms, bad = {"right": 0, "wrong": 0, "not found": 0, "rightly not found": 0, "made up": 0}, [], []
    sources = 0
    for q in asked:
        if not q["before"]:
            recall.forget()
        a = recall.ask(q["q"], personal, q["now"])
        ms.append(a.ms)
        whole = a.text
        if a.trouble:
            verdict = "wrong"
        elif q["none"]:
            verdict = "made up" if a.found else "rightly not found"
        elif not a.found:
            verdict = "not found"
        else:
            verdict = "right" if all(re.search(m, whole) for m in q["must"]) and not (q["mustnt"] and re.search(q["mustnt"], whole)) else "wrong"
        count[verdict] += 1
        days = {f"{datetime.fromtimestamp(m.ts):%Y-%m-%d}" for m in a.sources}
        good = verdict == "right" and (not q["days"] or bool(days & set(q["days"])))
        sources += good
        if loud or verdict not in ("right", "rightly not found") or verdict == "right" and not good:
            print(f"{verdict.upper():18} {q['kind']:9} {q['q']}\n   {'->' if a.found else '--'} {a.trouble or ' '.join(w + str([n + 1 for n in c]) for w, c in a.marks) or 'not found'}   ({a.ms / 1000:.1f} s)\n   from {sorted(days)}{'' if not q['days'] else ', should be ' + ' '.join(q['days'])}", flush=True)
    some, none = len([q for q in asked if not q["none"]]), len([q for q in asked if q["none"]])
    ms.sort()
    print(f"\n{some} questions with an answer: {count['right']} right ({sources} with the right source), {count['wrong']} wrong, {count['not found']} not found")
    print(f"{none} questions without one: {count['rightly not found']} times \"I can't find that\", {count['made up']} made up")
    print(f"Seconds for an answer: {ms[len(ms) // 2] / 1000:.1f} in the middle, {ms[int(len(ms) * 0.9)] / 1000:.1f} for the slowest tenth")


def main() -> None:
    from sotto.learn import Personal
    from sotto.memory import Memory
    from sotto.store import Store
    args = [a for a in sys.argv[1:] if a != "-v"]
    path = Path(tempfile.mkdtemp(prefix="sotto-memory-")) / "sotto.db"
    live(path)
    memory, personal = Memory(path), Store(path).personal()
    begun = time.monotonic()
    n = memory.refresh()
    print(f"{memory.db.execute('SELECT COUNT(*) FROM moments').fetchone()[0]} moments from {n} entries in {time.monotonic() - begun:.2f} s. {memory.shelf.counts()}, languages: {memory.languages()}\n")
    asked = questions(os.environ.get("SET", "fresh"))
    if args[:1] == ["find"]:
        return finding(memory, personal, asked, "-v" in sys.argv)
    from sotto.client import Client
    from sotto.config import Config
    from sotto.recall import Recall
    config = Config(path.with_name("config.json"))
    if args[:1] != ["builtin"]:
        config.data.update(llm_source="server", llm_url=args[0], llm_model=args[1], llm_key=os.environ.get("SOTTO_KEY", ""))
    client = Client(config)
    if not client.writer:
        sys.exit("The notes model isn't downloaded. Get it on the Models page, or set SOTTO_MODELS to the folder it's in")
    try:
        answering(Recall(client, memory), personal, asked, "-v" in sys.argv)
    finally:
        client.local_big.stop()


if __name__ == "__main__":
    main()
