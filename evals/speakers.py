"""How well are speakers told apart? Meetings from the AMI corpus (CC BY 4.0), cut into pieces as while recording.

  uv run python evals/speakers.py FOLDER ES2004a IS1009a …

FOLDER has, for each meeting: ES2004a.wav (the headset mix, from groups.inf.ed.ac.uk/ami/download), ES2004a.rttm (who speaks when, from
github.com/nttcslab-sp/diar-forced-alignment, which NVIDIA uses as well) and ES2004a.A.words.xml and so on (from AMI's manual annotations).
Prints the diarization error rate, with everything counted and with a quarter of a second of leeway around each change, and how many of the words
that were said end up with the right person when only one can have the word at a time. SOTTO_MODELS is where the model is, if it isn't LibreWispr's own folder."""
import itertools
import re
import sys
import time
from pathlib import Path

import numpy as np

from sotto import audio, localstt, speakers

FILLERS = {"um", "uh", "hmm", "mm", "mm-hmm", "mhm", "hm", "ah", "eh", "er"}


def matched(count: np.ndarray) -> np.ndarray:
    """Which real person each of our voices is, so that the most is right: count[person, voice] -> person for each voice, or -1."""
    people, voices = count.shape
    best = max(itertools.permutations(range(voices), people), key=lambda p: count[range(people), p].sum())
    out = np.full(voices, -1)
    out[list(best)] = range(people)
    return out


def errors(real: np.ndarray, ours: np.ndarray, leeway: float) -> float:
    who, keep = matched(real.astype(np.float32).T @ ours.astype(np.float32)), np.ones(len(real), bool)
    for i in np.flatnonzero((real[1:] != real[:-1]).any(1)) + 1 if leeway else ():
        keep[max(0, i - int(leeway * 100)):i + int(leeway * 100)] = False
    real, ours = real[keep], ours[keep]
    right = sum((real[:, p] & ours[:, v]).sum() for v, p in enumerate(who) if p >= 0)
    return 100 * (np.maximum(real.sum(1), ours.sum(1)).sum() - right) / real.sum()


def main() -> None:
    folder, total = Path(sys.argv[1]), np.zeros(2)
    ear = speakers.Speakers(localstt.folder("speakers"), 8)
    for name in sys.argv[2:]:
        lines = [x.split() for x in (folder / f"{name}.rttm").read_text().splitlines()]
        people = sorted({x[7] for x in lines})
        source = audio.FileSource(str(folder / f"{name}.wav"))
        memory, last, heard, turns, begun = speakers.Memory(), 0, [], [], time.monotonic()
        for at, pcm in audio.pieces(source):
            x = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
            probs = ear.hear(x, memory)
            heard.append((round(at * 100), probs > 0.5))
            turns += [(at + b / audio.RATE, who) for _, b, who in speakers.cut(x, probs, last)]
            last = turns[-1][1]
        took, n = time.monotonic() - begun, round(turns[-1][0] * 100)
        real, ours = np.zeros((n, len(people)), bool), np.zeros((n, speakers.VOICES), bool)
        for x in lines:
            real[round(float(x[3]) * 100):round((float(x[3]) + float(x[4])) * 100), people.index(x[7])] = True
        for i, p in heard:
            ours[i:i + len(p)] = p[:n - i]
        count, ends = np.zeros((len(people), speakers.VOICES), int), np.array([end for end, _ in turns])
        for f in folder.glob(f"{name}.*.words.xml"):
            for a, word in re.findall(r"<w ([^>]*)>([^<]*)</w>", f.read_text("latin1")):
                begin, end = (re.search(rf'{k}time="([\d.]+)"', a) for k in ("start", "end"))
                if begin and end and 'punc="true"' not in a and word.lower() not in FILLERS and f.name[:-10] in people:
                    middle = (float(begin[1]) + float(end[1])) / 2
                    count[people.index(f.name[:-10]), turns[min(len(turns) - 1, np.searchsorted(ends, middle))][1]] += 1
        right = sum(count[p, v] for v, p in enumerate(matched(count)) if p >= 0)
        total += right, count.sum()
        print(f"{name}: error rate {errors(real, ours, 0):.1f}%, with leeway {errors(real, ours, 0.25):.1f}%, words with the right speaker {100 * right / count.sum():.1f}%, "
              f"{len(people)} people, {(ours.sum(0) > 100).sum()} heard, {len(turns)} stretches, {turns[-1][0] / took:.0f} times as fast as listening", flush=True)
    print(f"words with the right speaker: {100 * total[0] / total[1]:.1f}%")


if __name__ == "__main__":
    main()
