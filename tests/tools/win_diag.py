"""Temporary: why is one of two loopbacks silent when both run?"""
import subprocess, sys, threading, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sotto import playing
win, here = playing.windows, Path(__file__).resolve().parent
P = lambda tone, wait, title: subprocess.Popen([sys.executable, here / "player.py", str(tone), str(wait), title], stdout=subprocess.PIPE, text=True)
other = P(1500, 0, "Music"); other.stdout.readline()
late = P(440, 600, "Quiet"); time.sleep(4)
dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(200)"])
def tone(b):
    x = np.frombuffer(b, "<i2").astype(float)
    return f"{len(x)/16000:.1f}s peak {np.abs(x).max(initial=0):.0f}"
def run(name, *what):
    out = {}
    def one(i, pid, others, delay):
        win._ole.CoInitializeEx(None, 0); time.sleep(delay); got = []; end = time.monotonic() + 5
        try: win._record(win._process_client(pid, others), got.append, lambda: time.monotonic() < end)
        except OSError as e: out[i] = str(e); return
        out[i] = tone(b"".join(got))
    ts = [threading.Thread(target=one, args=(i, *w)) for i, w in enumerate(what)]
    [t.start() for t in ts]; [t.join() for t in ts]; print(name, out, flush=True)
run("others alone", (dummy.pid, True, 0))
run("others + quiet app", (dummy.pid, True, 0), (late.pid, False, 0))
run("others + quiet app 1 s later", (dummy.pid, True, 0), (late.pid, False, 1))
run("quiet app + others 1 s later", (dummy.pid, True, 1), (late.pid, False, 0))
run("others + loud app", (dummy.pid, True, 0), (other.pid, False, 0))
run("two others", (dummy.pid, True, 0), (late.pid, True, 0))
run("all but the quiet app", (late.pid, True, 0))
p = playing.Playing(late.pid, "x"); m = playing.Mixed(); m.hear_computer(p); got = [m.read() for _ in range(250)]; print("Playing", tone(b"".join(got)), p.ways, p.alone, p.trouble)
m.stop(); [x.kill() for x in (other, late, dummy)]
