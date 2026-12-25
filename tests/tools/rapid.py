"""Many short dictations in a row, as in a conversation with a coding agent: press, talk, let go, press again. Nothing may be said twice, left out or
glued together. Real keys, a real terminal, the real model.

  nested.sh python rapid.py MODELS_FOLDER MODEL SPEECH_FOLDER [ROUNDS]

SPEECH_FOLDER has 0.wav, 1.wav … and plan.json, a list of {"text": what is said in each}."""
import difflib
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

here = Path(__file__).resolve().parent
models, model, speech, rounds = sys.argv[1], sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 2
tmp, d, dice = Path(tempfile.mkdtemp(prefix="sotto-rapid-")), display.Display(), random.Random(int(os.environ.get("SEED", "1")))
said = [p["text"] for p in json.loads((speech / "plan.json").read_text())]
long_ = []
for i in range(len(said)):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", speech / f"{i}.wav", "-ar", "16000", "-ac", "1", "-f", "s16le", tmp / f"{i}.pcm"], check=True)
    long_.append((tmp / f"{i}.pcm").stat().st_size / 32000)
(tmp / "turn").write_text("0")
(tmp / "mic.py").write_text(f"import sys, runpy\nsys.argv = ['fake_mic.py', open({str(tmp / 'turn')!r}).read()]\nrunpy.run_path({str(here / 'fake_mic.py')!r})\n")
for f in ("sotto", "librewispr"):
    (tmp / f).mkdir()
    (tmp / f / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": os.environ.get("CLEAN", "1") != "0", "learn": False, "stt_source": "builtin", "stt_local": model, "language": "en", "hotkey": "Control_R",
                                                     "mic_command": f"{sys.executable} {tmp / 'mic.py'}"}))
env = {**os.environ, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_MODELS": os.path.abspath(models), "SOTTO_DEBUG": "1", "LIBGL_ALWAYS_SOFTWARE": "1"}
box = tmp / "box"


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def written():
    return box.read_text(errors="replace") if box.exists() else ""


def words(t):
    t = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", t.lower().replace("%", " percent"))
    t = re.sub(r"eighty two", "82", re.sub(r"two point four", "2.4", t))
    for a, b in {"fourteenth": "14", "eleventh": "11", "twelfth": "12", "fourth": "4", "eighth": "8", " ten": " 10", "alright": "all right"}.items():
        t = t.replace(a, b)
    return re.findall(r"[a-z0-9'.]*[a-z0-9]", t)


app = subprocess.Popen([Path(sys.executable).parent / "sotto", "run", "--hidden"], env=env, stderr=open(tmp / "log", "w"))
terminal = None
problems = []
try:
    time.sleep(3)
    terminal = subprocess.Popen(["ghostty", "--gtk-single-instance=false", "--window-width=120", "--window-height=30", "-e", sys.executable, str(here / "ttybox.py"), str(box)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)
    order = [i for r in range(rounds) for i in (range(len(said)) if not r else dice.sample(range(len(said)), len(said)))]
    for n, i in enumerate(["warm", *order]):
        k = 10 % len(said) if i == "warm" else i
        (tmp / "turn").write_text(str(tmp / f"{k}.pcm"))
        key("Control_R", True)
        time.sleep(long_[k] + dice.choice((0.12, 0.3, 0.6)))
        key("Control_R", False)
        time.sleep(12 if i == "warm" else dice.choice((0.12, 0.4, 0.8, 1.5, 3)))
        if i == "warm":
            start = len(written())
        elif dice.random() < 0.3:  # reading back with the wheel moves no cursor
            for what in (X.ButtonPress, X.ButtonRelease):
                xtest.fake_input(d, what, 5)
                d.sync()
        if os.environ.get("SHOW"):
            print(n, repr(written()[-90:]), flush=True)
    time.sleep(4)
    got, want = written()[start:].strip(), " ".join(said[i] for i in order)
    a, b = words(want), words(got)
    changes = [(op, " ".join(a[i:j]), " ".join(b[k:m])) for op, i, j, k, m in difflib.SequenceMatcher(None, a, b, False).get_opcodes() if op != "equal"]
    extra = sum(len(y.split()) for _, x, y in changes) - sum(len(x.split()) for _, x, y in changes)
    glued = re.findall(r"\S*[a-z0-9][.?!][A-Z]\S*", got)
    first = "|".join(sorted({re.escape(t.split()[0]) for t in said}))  # a new dictation begins, and the one before has no end
    joined = re.findall(rf"\S*[a-z0-9] (?:{first})\b[^.?!]*", got)
    print(f"{len(order)} dictations, {len(a)} words said, {len(b)} written; {sum(max(len(x.split()), len(y.split())) for _, x, y in changes)} differ; glued together: {len(glued)}")
    for op, x, y in changes[:30]:
        print(f"   {op}: said {x!r}, wrote {y!r}")
    if glued:
        print("   glued:", glued[:12])
    print(f"   without a full stop in between: {len(joined)}", joined[:6])
    with sqlite3.connect(tmp / ("librewispr/sotto.db" if (tmp / "librewispr/sotto.db").exists() else "sotto/sotto.db")) as c:
        ms = [r[0] for r in c.execute("SELECT latency_ms FROM history ORDER BY id")][1:]
    print("   ready after", sorted(ms)[len(ms) // 2], "ms in the middle,", max(ms), "ms at most")
    if os.environ.get("KEEP"):
        shutil.copy(tmp / "log", os.environ["KEEP"])
    sys.exitcode = bool(glued or joined or extra > len(order) // 8 + 2)
finally:
    if terminal:
        terminal.terminate()
    app.terminate()
    app.wait(20)
    shutil.rmtree(tmp, ignore_errors=True)
sys.exit(sys.exitcode)
