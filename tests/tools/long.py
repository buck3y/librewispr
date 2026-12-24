"""Long recordings typed into the terminal they were started in, on a hidden display: nested.sh python long.py MODELS_FOLDER"""
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PySide6.QtGui import QImage
from Xlib import XK, X, display
from Xlib.ext import xtest

here = Path(__file__).resolve().parent
SOTTO = os.environ.get("SOTTO_TEST_APP") or Path(sys.executable).parent / "sotto"
tmp = Path(tempfile.mkdtemp(prefix="sotto-long-"))
env = {**os.environ, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_HOME": str(tmp / "home"), "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1", "PYTHONFAULTHANDLER": "1"}
(tmp / "speech.pcm").write_bytes((here.parent / "data/code.wav").read_bytes()[44:])
seconds = (tmp / "speech.pcm").stat().st_size / 32000
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "builtin", "stt_local": "parakeet-small",
                                                   "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"}))
repo = tmp / "repo"
repo.mkdir()
(repo / "engine.py").write_text("def read_selection():\n    pass\n")
subprocess.run(["git", "init", "-q", str(repo)], check=True)
d, failures = display.Display(), []


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def shortcut():
    key("Control_R", True)
    time.sleep(0.15)
    key("space", True)
    key("space", False)
    time.sleep(0.05)
    key("Control_R", False)


def wait(cond, within):
    end = time.monotonic() + within
    while time.monotonic() < end and not cond():
        time.sleep(0.03)
    return cond()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def red_button():
    """Where the pill's stop button is."""
    shot = str(tmp / "screen.png")
    subprocess.run(["import", "-window", "root", shot])
    im = QImage(shot)
    spots = [(x, y) for y in range(im.height() - 120, im.height(), 2) for x in range(0, im.width(), 2)
             if (c := im.pixelColor(x, y)).red() > 195 and 60 < c.green() < 105 and c.blue() < 85]
    return (sum(s[0] for s in spots) // len(spots), sum(s[1] for s in spots) // len(spots)) if spots else None


app = subprocess.Popen([SOTTO, "run", "--hidden"], env=env, stderr=open(tmp / "log", "w"))
time.sleep(3)
box = tmp / "box.txt"
box.write_text("")
term = subprocess.Popen([*shlex.split(os.environ.get("SOTTO_TEST_TERMINAL", "ghostty --gtk-single-instance=false -e")), "bash", "-c",
                         f"cd {repo} && exec {sys.executable} {here / 'ttybox.py'} {box}"], env=env, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
wait(lambda: Path(f"{box}.ready").exists(), 40)  # its window can be there well before its program
time.sleep(1)

shortcut()
time.sleep(seconds + 0.5)
expect(box.read_text() == "", "nothing is typed while it records")
shortcut()
stopped = time.monotonic()
expect(wait(lambda: "read_selection" in box.read_text(), 10), f"after stopping, the text is in the terminal, with the project's names: {box.read_text()!r}")
print(f"     {time.monotonic() - stopped:.1f} s after stopping")

box.write_text("")
n = len(box.read_text())
time.sleep(1.5)
shortcut()
time.sleep(seconds + 0.5)
spot = red_button()
expect(spot is not None, f"the pill has a stop button: {spot}")
if spot:
    xtest.fake_input(d, X.MotionNotify, x=spot[0], y=spot[1])
    xtest.fake_input(d, X.ButtonPress, 1)
    xtest.fake_input(d, X.ButtonRelease, 1)
    d.sync()
expect(wait(lambda: box.read_text().count("read_selection") == 2, 10), "stopping with the pill's button types it too")

# any file, from the command line: a minute and a half of it as compressed sound
import av  # noqa: E402

with av.open(str(tmp / "talk.m4a"), "w") as f:
    stream, pcm = f.add_stream("aac", rate=16000, layout="mono"), (tmp / "speech.pcm").read_bytes() * 14
    frame = av.AudioFrame.from_ndarray(np.frombuffer(pcm[:len(pcm) // 2 * 2], dtype="<i2").reshape(1, -1), format="s16", layout="mono")
    frame.rate = 16000
    f.mux([*stream.encode(frame), *stream.encode(None)])
got = subprocess.run([SOTTO, "transcribe", "--times", str(tmp / "talk.m4a")], env=env, capture_output=True, text=True, timeout=90)
rows = got.stdout.strip().splitlines()
expect(got.returncode == 0 and len(rows) >= 2 and rows[0].startswith("[0:00] ") and got.stdout.lower().count("selection") >= 12, f"a compressed file is read in {len(rows)} pieces: {got.stdout[:160]!r} {got.stderr}")
got = subprocess.run([SOTTO, "transcribe", str(box)], env=env, capture_output=True, text=True, timeout=30)
expect(got.returncode == 1 and "no sound" in got.stderr, f"a file without sound says so: {got.stderr.strip()!r}")

other = tmp / "other.txt"
other.write_text("")
time.sleep(1.5)
shortcut()
time.sleep(seconds + 0.5)
second = subprocess.Popen([sys.executable, here / "textbox.py", other], env=env)
time.sleep(1.5)
shortcut()
expect(wait(lambda: "Saved to Recordings" in (tmp / "log").read_text(), 10), "with another window in front, it asks first")
time.sleep(1)
expect(other.read_text() == "" and box.read_text().count("read_selection") == 2, "and types nothing by itself")
second.terminate()
term.terminate()
app.terminate()
try:
    app.wait(5)
except subprocess.TimeoutExpired:
    expect(False, "it quits when asked")
    app.send_signal(signal.SIGABRT)  # says in the log where every thread is
    app.wait(5)
print(f"{len(failures)} failures" if failures else "all good")
if failures:
    print((tmp / "log").read_text()[-6000:])
sys.exit(bool(failures))
