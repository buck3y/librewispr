"""Writes core/src/sharedTest/resources/sotto/parity.tsv: what the desktop app's own code answers, for the Kotlin tests to match.

Run it from the repository's root after changing sotto/text.py, learn.py, audio.py or localstt.py:

    uv run python android/tools/parity.py
"""
import hashlib
import random
import wave
from pathlib import Path

import numpy as np

from sotto import audio, learn, localstt, text
from sotto.learn import Personal, Term

HERE = Path(__file__).resolve().parents[1]
OUT = HERE / "core/src/sharedTest/resources/sotto/parity.tsv"
rows: list[tuple] = []

PERSON = [Term("llama-swap", uses=6), Term("Ghostty", uses=9), Term("Qwen", uses=12), Term("SilverBullet", uses=4), Term("Cloudflare", ["cloud flair", "club flare"], uses=8),
          Term("Jellyfin", uses=5), Term("Claude Code", uses=20, near={"ask": 6, "terminal": 4, "refactor": 3, "tell": 4}), Term("Kubernetes", uses=2),
          Term("Anoushka", uses=3), Term("Parakeet", uses=3), Term("Tailscale", uses=3, trusted=False), Term("GUI", uses=1), Term("Siobhán", uses=2)]
CONFUSIONS = {("gooey", "GUI"): 2, ("lama swap", "llama-swap"): -2, ("chevron", "Siobhán"): 1}

SAID = """Um so I uh I think the the plan, um, works
I know that that is very very good
Summer umbrellas hum
uh
um, uh, hmm
Er, well, erm, no no no, that is what I I I meant
so so so we we went to the the the shop. Uh, and then, um, we left
The number is 5 5 5 1 1 2 and and that is it
Is it is it done , or not ?  I have   no idea
Mhm. Yeah yeah, that's that's fine
Eu tenho um carro
Wir treffen uns um acht, er kommt auch
Nous nous voyons demain
Je vous vous dis
J'ai um rendez-vous à midi
Él dijo que no no quería
Hum, je ne sais pas
um tak
okay
Sounds good
It’s a test, um, of the the quotes
restart Lama swap on the rig and open Ghosty
ask why Quen is slow, and check the cloudflare tunnel for jelly fin
the Cooper Netties cluster is down, tell Anushka hello
is tail scale up, and Quen's logs
There's no silver bullet for this
The clouds were flaring over the lot
I sent the code to the cloud
Can you swap the llama photo
When I went to the queen's house
A ghost of a chance
Open ~/.config/ghostty/config
Go to https://jellyfin.org/docs or mail quen@example.com
Run qwen_serve --qwen, see github.com/ghostty and C:\\qwen\\x
open tilde slash dot config slash ghostty slash config in ghostty
I like ghostty. And qwen, too
put it in silver bullet later
ask cloud code to refactor the terminal
our cloud code runs in Frankfurt
the Club flare and CLOUDFLARE tunnel
the gooey is broken
a Lama swap meet
chevron is late, and Siobhán's early, and Shivaun too
Parakeets are birds, and a parakeet is a model
Kubernetes' logs and kubernetes’s pods""".split("\n")

EDITS = [("Ask cloud code to fix the gooey today", "Ask Claude Code to fix the GUI tomorrow"), ("See you on Tuesday then", "See you on Friday then"),
         ("It was good", "It was absolutely wonderful"), ("restart lama swap now please", "restart llama-swap now please"), ("tell anushka and shivaun", "tell Anoushka and Siobhán"),
         ("the cooper netties cluster", "the Kubernetes cluster"), ("", "new words"), ("same same", "same same"), ("I red the book their", "I read the book there"),
         ("open ghosty and then ghosty again", "open Ghostty and then Ghostty again"), ("one two three four five", "five four three two one")]


def pcm_of(path) -> bytes:
    with wave.open(str(path)) as w:
        return w.readframes(w.getnframes())


def digest(lines) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def main() -> None:
    dice = random.Random(7)
    everyday = list(learn.common())[:3000]
    names = "Ghosty ghostty Quen qwen cloudflare Jellyfin jelly fin lama swap Kubernetes anushka tailscale tail scale cloud code gooey parakeet silver bullet Zorblax Mikkelsen".split()
    said = list(SAID)
    for _ in range(260):
        words = []
        for _ in range(dice.randint(3, 22)):
            words.append(dice.choice(everyday) if dice.random() < 0.8 else dice.choice(names + ["um", "uh", "the", "I", "Um,", "7", "erm"]))
            if dice.random() < 0.1:
                words.append(words[-1])
            if dice.random() < 0.12:
                words[-1] += dice.choice(".,?")
        said.append(" ".join(words))
    p = Personal(PERSON, CONFUSIONS)
    for s in said:
        rows.append(("clean", s, text.quick_clean(s)))
        fixed, hints = p.fix(s)
        rows.append(("fix", s, fixed, "|".join(f"{h.heard}={h.word}={h.sure:.2f}" for h in hints)))
        rows.append(("unusual", s, "|".join(learn.unusual(s))))
    for a, b in EDITS:
        rows.append(("corrections", a, b, "|".join(f"{h}={t}" for h, t in learn.corrections(a, b))))
    words = list(learn.common())
    for w in ["Quen", "Qwen", "Ghostty", "xylophone", "knight", "Siobhán", "psychology", "wrought iron", "tchotchke", "queue", "Łódź"]:
        rows.append(("sound", w, learn.sound(w)))
    rows.append(("all-sounds", digest(learn.sound(w) for w in words)))
    pairs = [(words[i], words[(i * 7919 + 13) % len(words)]) for i in range(0, len(words), 3)] + [(a, b) for a in names for b in names]
    rows.append(("all-alike", digest(f"{learn.alike(learn.sound(a), learn.sound(b)):.6f}" for a, b in pairs)))
    rows.append(("all-everyday", digest(f"{learn.everydayness(w):.6f}" for w in words)))

    # A minute and a half of speech with pauses of different lengths, and how it is cut.
    speech = pcm_of(HERE.parent / "tests/data/speech.wav")
    speech = speech[:len(speech) // 1280 * 1280]
    long = b"".join(speech + b"\0" * (32 * ms) for ms in (100, 700, 260, 0, 400, 80, 1500, 300, 640, 20))
    rows.append(("split", "100,700,260,0,400,80,1500,300,640,20", ",".join(str(len(s)) for s in audio.split(long))))
    levels: list = []

    class Once:
        at = 0

        def read(self):
            self.at += audio.CHUNK
            return speech[self.at - audio.CHUNK:self.at]

        def stop(self):
            pass
        close = stop
    r = audio.Recorder(Once(), lambda _: None, levels.append, lambda _: None)
    r.start()
    r._thread.join()
    for i in range(0, len(levels), 9):
        rows.append(("levels", i, ",".join(f"{v:.4f}" for v in levels[i])))
    for s in (0, 5, 12, 14.9, 15, 24.9, 25, 39.9, 40, 59.9, 60, 90):
        rows.append(("pause", s, audio.Recorder.pause_needed(s)))

    for name, m in localstt.MODELS.items():
        for f, sha in m.get("files", {}).items():
            rows.append(("model", name, m["folder"], m["mb"], m["base"] + f, sha))
        if "archive" in m:
            rows.append(("model", name, m["folder"], m["mb"], m["archive"], m["sha256"]))

    def cell(v) -> str:
        return str(v).replace("\\", "\\\\").replace("\n", "\\n").replace("\t", "\\t")
    OUT.write_text("".join("\t".join(map(cell, r)) + "\n" for r in rows), encoding="utf-8")
    print(len(rows), "answers written")


if __name__ == "__main__":
    assert np.fft  # the levels need it
    main()
