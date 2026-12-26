"""The changes of mind in changes.txt: is what was taken back gone, and does everything else stay?
  python evals/changes.py            with the clean-up model that is set up
  python evals/changes.py rules      with the rules alone, as when there is no model
-v shows every line.   2: the second part of the file.   long: in the middle of a longer message.   prompts, chat, work: for that kind of app"""
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from people import tokens  # noqa: E402

from sotto import text  # noqa: E402
from sotto.config import DEFAULTS, Config  # noqa: E402
from sotto.engine import stop_left_out  # noqa: E402

BEFORE = "I had a look at the new version this morning and most of it works well."  # around every line, with "long"
AFTER = "After that we should talk about the plan for next week, because nobody has written anything down yet."
SMALL = set("you know what oh so and well hmm um uh okay hey just".split())  # with or without these, nothing is lost


def rows(part: int) -> list[tuple[str, list[str]]]:
    """(heard, everything that may be typed). Nothing in the list: all of it has to stay."""
    out = []
    for line in re.split(r"\n={10,}.*\n", (Path(__file__).parent / "changes.txt").read_text(encoding="utf-8"))[part].splitlines():
        if line.strip() and line[0] not in "#=":
            heard, _, typed = line.partition(" => ")
            out.append((heard, [t.strip() for t in typed.split(" / ")] if typed else []))
    return out


def words(t: str) -> list[str]:
    t = re.sub(r"(?<=\w)( is| would|['’]d)\b", lambda m: "'s" if m[1] == " is" else "'d", t)  # casual texts say "the shop's closed", which is neither better nor worse here
    return [w.lower() for w in tokens(text.figures(t)) if re.search(r"\w", w)]


def verdict(heard: str, out: str, wanted: list[str]) -> str:
    """ok, "kept" (what was taken back is still there) or "lost" (something is gone that should have stayed)."""
    if not wanted:
        return "ok" if [w for w in words(out) if w not in SMALL] == [w for w in words(heard) if w not in SMALL] else "lost"
    if any(words(out) == words(w) for w in wanted):
        return "ok"
    return "lost" if any(w not in words(out) for w in min((words(w) for w in wanted), key=lambda ws: sum(w not in words(out) for w in ws))) else "kept"


if __name__ == "__main__":
    from sotto.client import Client
    from sotto.learn import Personal
    client = Client(Config(Path(tempfile.mkdtemp(prefix="sotto-changes-")) / "config.json"))
    client.config.data["cleanup"] = "rules" not in sys.argv
    if name := next((a for a in sys.argv if a.startswith("text-edit")), ""):
        client.config.data.update(llm_source="builtin", llm_local=name)
        client.local_llm.ensure(name)
    client.wake()
    count: dict[tuple[bool, str], int] = {}
    kind = next((k for k in DEFAULTS["styles"] if k in sys.argv), "other")
    for heard, wanted in rows(1 if "2" in sys.argv else 0):
        if "long" in sys.argv:
            heard, *wanted = (f"{BEFORE} {t[:1].upper()}{t[1:]}{'' if t[-1] in '.?!' else '.'} {AFTER}" for t in (heard, *wanted))
        begun = time.monotonic()
        done: list[tuple[str, bool]] = []
        groups = text.in_groups(heard)  # as the engine does it
        for i, group in enumerate(groups):
            typed, by = client.clean(group, kind, DEFAULTS["styles"][kind], Personal(), " ".join(t for t, _ in done))
            done.append((typed + "." * (i < len(groups) - 1 and stop_left_out(group, typed)), by))
        out, polished = text.join([t for t, _ in done], kind=kind), all(by for _, by in done)
        how = verdict(heard, out, wanted)
        count[bool(wanted), how] = count.get((bool(wanted), how), 0) + 1
        if how != "ok" or "-v" in sys.argv:
            print(f"{how:5} {(time.monotonic() - begun) * 1000:5.0f} ms {'' if polished else '(rules) '}{heard!r}\n               {out!r}")
    client.local_llm.stop()
    for taken in (True, False):
        print("taken back:" if taken else "nothing taken back:", ", ".join(f"{n} {how}" for (t, how), n in sorted(count.items(), key=lambda x: x[0][1] != "ok") if t == taken))
