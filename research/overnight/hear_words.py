"""Week 4 heard again by the same speech model, listening for the words each person was known to use after week 3.

  hear_words.py SOUND STORES RATE OUT.json [PER_LETTER]       STORES/<person>-RATE.db come from evals/month.py
  hear_words.py standard ROWS.json STORES RATE [PER_LETTER]   the standard recordings, listening for all five people's words: does it start to imagine them?"""
import json
import os
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).parents[2]), str(Path(__file__).parents[2] / "evals")]
import people  # noqa: E402
import listen_for  # noqa: E402

from sotto import localstt  # noqa: E402
from sotto.store import Store  # noqa: E402


def samples(path) -> np.ndarray:
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


ear = listen_for.Listener(localstt.folder("cohere"), 8)
if sys.argv[1] == "standard":
    rows, stores, rate = json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3]), sys.argv[4]
    each = listen_for.CREDIT = float(sys.argv[5]) if len(sys.argv) > 5 else 0.6
    words = [t.word for who in people.NAMES for t in Store(stores / f"{who}-{rate}.db").personal().terms]
    t, before, after = time.time(), [], []
    for r in rows:
        x = samples(r["wav"])
        after.append((r["text"], ear.transcribe(x, "en", words=words)))
    Path(sys.argv[2]).with_suffix(f".listening-{each}.json").write_text(json.dumps(after))
    print("listened for", len(words), "words,", f"{time.time() - t:.0f} s. Now: voice.py errors")
else:
    sound, stores, rate, to = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
    out: dict = {}
    listen_for.CREDIT = float(sys.argv[5]) if len(sys.argv) > 5 else 0.6
    was = json.loads((sound / "heard-cohere.json").read_text())
    for who in os.environ.get("WHO", " ".join(people.NAMES)).split():
        words = [t.word for t in Store(stores / f"{who}-{rate}.db").personal().terms]
        lines, t, changed = [x for x in people.lines(who) if x.week == 4], time.time(), 0
        for x in lines:
            key = f"{who}-{x.n}"
            raw = " ".join(ear.transcribe(samples(sound / f"{key}.wav"), words=words).split())
            out[key] = {"said": x.said, "raw": raw}
            if raw != was[key]["raw"]:
                changed += 1
                if "-v" in sys.argv:
                    print("   ", was[key]["raw"], "\n     =>", raw)
        print(who, len(words), "words;", changed, "of", len(lines), "changed;", f"{(time.time() - t) / len(lines):.2f} s each", flush=True)
    to.write_text(json.dumps(out, ensure_ascii=False, indent=0))
