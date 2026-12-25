"""The sentences in sentences.txt: how many come out as they should, and how many right words does it change?
  python evals/sentences.py            with the clean-up model that is set up
  python evals/sentences.py rules      with the rules alone, as when there is no model.   -v shows every sentence"""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from people import edits, tokens  # noqa: E402

from sotto.config import DEFAULTS, Config  # noqa: E402


def rows() -> list[tuple[str, str, str]]:
    """(kind of app, heard, what should be typed)"""
    out = []
    for line in (Path(__file__).parent / "sentences.txt").read_text(encoding="utf-8").splitlines():
        if m := re.match(r"(\w+) \| (.+)", line):
            heard, _, typed = m[2].partition(" => ")
            out.append((m[1], heard, (typed or heard).replace("\\n", "\n")))
    return out


def level(t: str) -> str:
    """The casual styles may write "the shop's closed", which is neither better nor worse here."""
    return re.sub(r" is\b", "'s", t)


def right(out: str, wanted: str) -> bool:
    """The same words, figures and signs on the same lines. Punctuation around a word is the model's own business."""
    return [tokens(line) for line in level(out).split("\n")] == [tokens(line) for line in level(wanted).split("\n")]


if __name__ == "__main__":
    from sotto.client import Client
    from sotto.learn import Personal
    client = Client(Config(Path(tempfile.mkdtemp(prefix="sotto-sentences-")) / "config.json"))
    client.config.data["cleanup"] = "rules" not in sys.argv
    client.wake()
    good, wrong, harmed, late, total = {True: 0, False: 0}, 0, 0, 0, {True: 0, False: 0}
    for kind, heard, wanted in rows():
        out, polished = client.clean(heard, kind, DEFAULTS["styles"][kind], Personal())
        ok, change, off = right(out, wanted), heard != wanted, edits(level(out), level(wanted))
        good[change] += ok
        total[change] += 1
        wrong += off
        harmed += off * (not change)
        late += bool(client.polisher) and not polished
        if not ok or "-v" in sys.argv:
            print(f"{'ok  ' if ok else 'NOT '} {kind:8} {out!r}" + ("" if ok else f"\n       wanted: {wanted!r}"))
    client.local_llm.stop()
    print(f"{client.polisher or 'rules'}: {good[True]} of {total[True]} put right, {good[False]} of {total[False]} left as they were. {harmed} right words changed in those, {wrong} words to fix in all"
          + (f". For {late} the model was too slow or its answer was refused, so the rules did it" if late else ""))
