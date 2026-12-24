"""What was said, worked out from what we'd really have: the transcript, and the person's correction.

  labels.py SOUND STORES PERSON RATE OUT.json      training rows for voice.py: only corrected dictations, plus the ones that were right when RATE is 1.0

A correction mixes repairs ("Amber upon" -> "amlodipine") with taste ("milligrams" -> "mg"). Only what sounds alike is a repair. The rest stays as it was heard."""
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[2]), str(Path(__file__).parents[2] / "evals")]
import people  # noqa: E402

from sotto.learn import WORD, alike, sound  # noqa: E402
from sotto.store import Store  # noqa: E402


def said(raw: str, wanted: str) -> str:
    a, b = [(m.start(), m.end(), m[0]) for m in WORD.finditer(raw)], WORD.findall(wanted)
    out, last = [], 0

    def like(xs, ys) -> float:
        return alike(sound(" ".join(x[2] for x in xs)), sound(" ".join(ys)))
    for op, i1, i2, j1, j2 in SequenceMatcher(None, [w[2].lower() for w in a], [w.lower() for w in b], autojunk=False).get_opcodes():
        if op != "replace":
            continue
        # Several words side by side: find the pairs that belong together.
        i = i1
        while i < i2:
            best = max(((like(a[i:i + n], b[j:j + m]), n, j, m) for n in (1, 2, 3) for m in (1, 2) for j in range(j1, j2) if i + n <= i2 and j + m <= j2), default=(0, 1, 0, 0))
            score, n, j, m = best
            new = " ".join(b[j:j + m])
            if score >= 0.62 and not any(c.isdigit() for c in new + raw[a[i][0]:a[i + n - 1][1]]) and new.lower() != " ".join(x[2] for x in a[i:i + n]).lower():
                out += [raw[last:a[i][0]], new]
                last = a[i + n - 1][1]
            i += n if score >= 0.62 else 1
    return "".join(out) + raw[last:]


if __name__ == "__main__":
    folder, stores, who, rate, to = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4], Path(sys.argv[5])
    ears = json.loads((folder / "heard-cohere.json").read_text())
    lines = people.lines(who)
    rows = Store(stores / f"{who}-{rate}.db").examples()[0]
    learn = [x for x in lines if x.week < 4]
    assert len(rows) == len(learn)
    out, right, before, total = [], 0, 0, 0
    for x, e in zip(learn, rows):
        if not e.corrected and rate != "1.0":
            continue
        text = said(e.raw, e.wanted) if e.corrected else e.raw
        out.append({"wav": str(folder / f"{who}-{x.n}.wav"), "text": text, "test": False})
        before, right, total = before + people.edits(e.raw, x.said), right + people.edits(text, x.said), total + len(people.tokens(x.said))
        if "-v" in sys.argv and text != e.raw:
            print(e.raw, "\n   =>", text)
    out += [{"wav": str(folder / f"{who}-{x.n}.wav"), "text": x.said, "test": True} for x in lines if x.week == 4]
    to.write_text(json.dumps(out))
    print(who, sum(not r["test"] for r in out), "dictations; away from what was really said, per 100 words:", round(100 * before / total, 1), "->", round(100 * right / total, 1), "(including how numbers are written)")
