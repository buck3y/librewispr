"""End to end on a nested display: real key events, real server, real paste.
usage: nested.sh python e2e.py SCENARIO PCM_FILE   (needs ~/.config/sotto/config.json)"""
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

here = Path(__file__).parent
scenario, pcm = sys.argv[1], os.path.abspath(sys.argv[2])
real = json.loads((Path.home() / ".config/sotto/config.json").read_text())
tmp = Path(tempfile.mkdtemp(prefix="sotto-e2e-"))
cfg = {**real, "sound": "off", "mic_command": f"{sys.executable} {here}/fake_mic.py {pcm}", "hotkey": "Control_R"}
if scenario in ("offline", "down"):  # the speech server is gone; "offline" still has a built-in model to fall back on
    cfg.update(stt_source="server", stt_url="http://127.0.0.1:9/v1", offline_command="", cleanup=False)
models = tmp if scenario == "down" else os.environ.get("SOTTO_MODELS", Path.home() / ".local/share/sotto/models")
env = {**os.environ, "SOTTO_MODELS": str(models), "SOTTO_DEBUG": "1", **{f"XDG_{v}_HOME": str(tmp / v.lower()) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_HOME": str(tmp / "home")}
(tmp / "config/sotto").mkdir(parents=True)
(tmp / "config/sotto/config.json").write_text(json.dumps(cfg))
box = tmp / "box.txt"
box.write_text("")
d = display.Display()


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def tap(name):
    key(name, True)
    time.sleep(0.06)
    key(name, False)


def wait(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def shot(name):
    subprocess.run(["import", "-window", "root", f"/tmp/sotto-shots/e2e-{scenario}-{name}.png"])


failures = []


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + f"[{scenario}] {what}")
    ok or failures.append(what)


clip = subprocess.Popen(["xclip", "-selection", "clipboard", "-quiet"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
clip.stdin.write(b"ORIGINAL")
clip.stdin.close()
if os.environ.get("SOTTO_TEST_TERMINAL"):  # e.g. "ghostty --gtk-single-instance=false -e"
    textbox = subprocess.Popen([*shlex.split(os.environ["SOTTO_TEST_TERMINAL"]), sys.executable, here / "ttybox.py", box], env=env)
else:
    textbox = subprocess.Popen([sys.executable, here / "textbox.py", box], env=env)
app = subprocess.Popen([Path(sys.executable).parent / "sotto", "run", "--hidden"], env=env)
time.sleep(2.2)
speech = os.path.getsize(pcm) / 32000 / float(os.environ.get("SOTTO_MIC_SPEED", 1))


def paste_of(cmd=("xclip", "-selection", "clipboard", "-o")):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout


try:
    if scenario in ("hold", "offline"):
        key("Control_R", True)
        time.sleep(speech / 2)
        shot("recording")
        time.sleep(speech / 2 + 0.1)
        t = time.monotonic()
        key("Control_R", False)
        got = wait(lambda: box.read_text(), 15)
        ms = round((time.monotonic() - t) * 1000)
        expect(got, f"text arrived {ms} ms after key release: {box.read_text()!r}")
        expect("report" in box.read_text(), "content is right")
        if scenario == "hold":
            expect("Thursday" in box.read_text() and "Friday" not in box.read_text(), "self-correction applied")
        expect(wait(lambda: paste_of() == "ORIGINAL", 4), "previous clipboard restored")
    if scenario == "hold":  # straight on to a second dictation: needs a space between
        first = box.read_text()
        key("Control_R", True)
        time.sleep(speech + 0.1)
        key("Control_R", False)
        wait(lambda: len(box.read_text()) > len(first), 8)
        expect(re.match(re.escape(first) + r" \S", box.read_text()), "second dictation is separated by one space")
    if scenario == "handsfree":
        tap("Control_R")
        time.sleep(0.12)
        tap("Control_R")
        time.sleep(speech / 2)
        shot("recording")
        time.sleep(speech / 2 + 0.3)
        t = time.monotonic()
        tap("Control_R")
        got = wait(lambda: box.read_text(), 15)
        expect(got, f"{speech:.0f} s of speech arrived {round((time.monotonic() - t) * 1000)} ms after stopping: {box.read_text()!r}")
        expect("bearings" in box.read_text() and "table saw" in box.read_text(), "start and end both present")
    if scenario == "cancel":
        tap("Control_R")
        time.sleep(1)
        expect(box.read_text() == "", "a single tap does nothing")
        key("Control_R", True)
        time.sleep(0.4)
        tap("a")
        time.sleep(0.5)
        key("Control_R", False)
        time.sleep(1.5)
        expect("report" not in box.read_text(), "key combinations are not dictation")
        subprocess.run([sys.executable, "-c", ""])
        key("Control_R", True)
        time.sleep(speech + 0.1)
        tap("Escape")
        time.sleep(0.3)
        key("Control_R", False)
        time.sleep(1.2)
        shot("cancelled")
        expect("report" not in box.read_text(), "Escape cancels")
        geo = d.screen()
        xtest.fake_input(d, X.MotionNotify, x=geo.width_in_pixels // 2 + 35, y=geo.height_in_pixels - 55)
        xtest.fake_input(d, X.ButtonPress, 1)
        xtest.fake_input(d, X.ButtonRelease, 1)
        d.sync()
        expect(wait(lambda: "report" in box.read_text(), 8), f"Undo brings it back: {box.read_text()!r}")
    if scenario == "down":
        key("Control_R", True)
        time.sleep(2)
        key("Control_R", False)
        time.sleep(1.5)
        shot("error")
        expect(box.read_text() == "" and app.poll() is None, "server down: nothing typed, app still alive")
    con = sqlite3.connect(tmp / "data/sotto/index.db")
    for r in con.execute("SELECT latency_ms, polished, speech_s FROM history"):
        print(f"     [{scenario}] latency {r[0]} ms, polished={r[1]}, speech {r[2]:.1f} s")
    expect(app.poll() is None, "app still running")
finally:
    for p in (app, textbox, clip):
        p.terminate()
    app.wait(5)
sys.exit(bool(failures))
