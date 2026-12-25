"""Does a dictation have the sound of the moment the key went down? A tone that rises all the time is played, so each moment has its own pitch.
quiet.sh nested.sh python first_sound.py"""
import json
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
tmp = Path(tempfile.mkdtemp(prefix="sotto-first-"))
os.environ.update({f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")})
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server", "history": False}))
from sotto import app, audio  # noqa: E402

RATE, LOW, RISE, LONG = 16000, 300, 100, 40  # Hz a second
t = np.arange(LONG * RATE) / RATE
with wave.open(str(tmp / "rise.wav"), "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
    w.writeframes((np.sin(2 * np.pi * (LOW * t + RISE * t * t / 2)) * 9000).astype("<i2").tobytes())


def pitch(x):
    x = np.frombuffer(x, "<i2").astype(float)
    return float(np.fft.rfftfreq(1 << 16, 1 / RATE)[np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 16)).argmax()])


a = app.App(sys.argv[:1], hidden=True)
a.hub.poll.stop()
e = a.engine
e.desktop.key_down = lambda name: True  # nobody holds a real one


def pump(s):
    end = time.monotonic() + s
    while time.monotonic() < end:
        a.qt.processEvents()
        time.sleep(0.002)


pump(1)
got = []
player = subprocess.Popen(["paplay", str(tmp / "rise.wav")])
pump(1.5)
for n, wait in enumerate((0, 0.3, 1.5, 2.5, 0.05, 3.0)):
    pump(wait)
    down = time.monotonic()
    e._on_key("down", down)
    session = e.session
    pump(1.0)
    held = time.monotonic() - down
    e.cancel(silent=True)
    pump(0.15)
    pcm = b"".join(session.pcm)
    held += 0.02  # what the sound server still had
    chunk = 1600  # 50 ms
    p = [pitch(pcm[i:i + chunk]) for i in range(0, len(pcm) - chunk, chunk)]
    steps = np.diff(p) / RISE * 1000
    got.append((n, wait, len(pcm) / 32000 - held, float(np.abs(steps - 50).max()) if len(steps) else 9e9))
    print(f"{n}: after {wait:4} s. Sound from {-1000 * got[-1][2]:+5.0f} ms after the key on; biggest hole {got[-1][3]:.0f} ms", flush=True)
player.terminate()
opened = subprocess.run(["pactl", "list", "source-outputs", "short"], capture_output=True, text=True).stdout.count("\n")
print("microphone open now:", opened)
e.config.data["mic_ready"] = False
e.apply_config()
pump(0.6)
closed = subprocess.run(["pactl", "list", "source-outputs", "short"], capture_output=True, text=True).stdout.count("\n")
ok = all(g[2] > -0.03 and g[3] < 25 for g in got[1:]) and opened == 1 and closed == 0
print("after switching it off:", closed, "\nOK" if ok else "\nFAILED")
sys.stdout.flush()
os._exit(not ok)
