"""A terminal that is too busy to paste at once: three dictations in a row, and a long one that is pasted in parts. Nothing may be lost, and nothing may come twice.
nested.sh python busy.py [MILLISECONDS]..."""
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[1]))
tmp, failures = Path(tempfile.mkdtemp(prefix="sotto-busy-")), []
os.environ.update({f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", LIBGL_ALWAYS_SOFTWARE="1")
from PySide6.QtCore import QTimer  # noqa: E402

from sotto import app, config  # noqa: E402

config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
(config.CONFIG_DIR / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server"}))
a = app.App(sys.argv[:1], hidden=True)
a.hub.poll.stop()
e, box = a.engine, tmp / "box"


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.003)
    return bool(until())


def say(words):
    s = e._new_session(e.desktop.focused())
    e.pending.append(s)
    s.released = time.monotonic()
    e._on_done(s, {"raw": words, "text": words, "polished": False})


def written():
    return re.sub(r"\x1b\[20[01]~", "", box.read_text(errors="replace")) if box.exists() else ""


p = subprocess.Popen([shutil.which("ghostty"), "--gtk-single-instance=false", "-e", sys.executable, str(here / "ttybox.py"), str(box)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
pump(8, lambda: (e.desktop.focused() or {}).get("terminal"))
pump(2)
send = e.desktop.paste
for ms in [int(n) for n in sys.argv[1:]] or [0, 300, 1500]:
    def paste(target, ms=ms):
        if ms:
            os.kill(p.pid, signal.SIGSTOP)
            QTimer.singleShot(ms, lambda: os.kill(p.pid, signal.SIGCONT))
        return send(target)
    e.desktop.paste = paste
    for name, texts in (("three in a row", ["Alpha one.", "Bravo two.", "Charlie three."]), ("a long one", [" ".join(f"Word{n}." for n in range(1, 260))])):
        before = len(written())
        for t in texts:
            say(t)
            pump(0.1)
        pump(4 + ms / 1000 * 6, lambda: not e.working and written()[before:].count(".") >= sum(t.count(".") for t in texts))
        pump(0.6 + ms / 1000)
        want, got = " ".join(texts).split(), written()[before:].split()
        twice, gone = [w for w in dict.fromkeys(got) if got.count(w) > 1], [w for w in want if w not in got]
        ok = got == want
        print(("ok   " if ok else "FAIL ") + f"terminal busy for {ms} ms, {name}: {len(want)} words said, {len(got)} arrived, {len(twice)} of them twice, {len(gone)} missing" + ("" if ok else f" {got[:6]}"), flush=True)
        ok or failures.append(name)
        pump(9, lambda: e._ours is None)
# Frozen at any moment, for any time, while dictations of every length come in, and long ones whose beginning is typed before the end is ready.
e.desktop.paste, dice, before, want = send, random.Random(int(os.environ.get("SEED", "1"))), len(written()), []
stop_at, wake_at = time.monotonic() + 0.3, 0.0


def freeze():
    global stop_at, wake_at
    now = time.monotonic()
    if os.environ.get("SELF") and dice.random() < 0.02:  # LibreWispr itself doesn't get the processor for a while
        time.sleep(dice.choice((0.1, 0.25, 0.6)))
    if os.environ.get("SELF") == "only":
        return False
    if stop_at and now > stop_at:
        os.kill(p.pid, signal.SIGSTOP)
        stop_at, wake_at = 0.0, now + dice.choice((0.05, 0.2, 0.5, 1.2, 2.2))
    elif wake_at and now > wake_at:
        os.kill(p.pid, signal.SIGCONT)
        stop_at, wake_at = now + dice.uniform(0.02, 0.7), 0.0
    return False


for n in range(24):
    words = " ".join(f"N{n}w{i}." for i in range(dice.choice((2, 6, 30, 170))))
    want += words.split()
    if len(words) > 400 and dice.random() < 0.7:
        s = e._new_session(e.desktop.focused())
        s.may_begin, cut = True, words.index(" ", len(words) * 2 // 3)
        s._blocks = [(words[:cut],) * 2 + (False, words[:cut], 0.0), ("", "", False, "", 0.0)]
        pump(12, lambda: freeze() or not e.working)
        e.pending.append(s)
        s.released = time.monotonic()
        e._begin(s)
        pump(dice.uniform(0.05, 0.6), freeze)
        e._on_done(s, {"raw": words, "text": words, "polished": False})
    else:
        say(words)
    pump(dice.uniform(0.02, 0.5), freeze)
pump(60, lambda: freeze() or not e.working)
os.kill(p.pid, signal.SIGCONT)
pump(2)
got = written()[before:].split()
twice, gone = [w for w in dict.fromkeys(got) if got.count(w) > 1], [w for w in want if w not in got]
ok = got == want
print(("ok   " if ok else "FAIL ") + f"frozen at random: 24 dictations, {len(want)} words said, {len(got)} arrived, {len(twice)} of them twice, {len(gone)} missing {twice[:3]} {gone[:3]}", flush=True)
ok or failures.append("random")
os.kill(p.pid, signal.SIGCONT)
p.terminate()
p.wait(10)
shutil.rmtree(tmp, ignore_errors=True)
print("all good" if not failures else f"{len(failures)} failed")
os._exit(bool(failures))
