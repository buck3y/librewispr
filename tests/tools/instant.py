"""How long does somebody wait after a dictation? Real recordings in real time through the real recorder, session and models, and what each step takes.
nested.sh python instant.py MODELS_FOLDER SPEECH_MODEL SECONDS RECORDING.wav...
CLEAN=off|builtin|server (with LLM_CONFIG=a config.json for the server), SPREAD=1 lets go of the key 0.1 to 0.6 s after the last word."""
import json
import os
import random
import statistics
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np

repo = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(repo))
models, model, seconds, files = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4:]
tmp, dice = Path(tempfile.mkdtemp(prefix="sotto-instant-")), random.Random(int(os.environ.get("SEED", "1")))
os.environ.update({f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", SOTTO_MODELS=os.path.abspath(models))
from PySide6.QtWidgets import QPlainTextEdit  # noqa: E402

from sotto import app, client, config, engine  # noqa: E402

how = os.environ.get("CLEAN", "off")
server = {k: v for k, v in json.loads(Path(os.environ["LLM_CONFIG"]).read_text()).items() if k.startswith("llm")} if how == "server" else {"llm_source": "builtin", "llm_local": "text-edit-2b"}
(tmp / "now").write_text("")
(tmp / "mic.py").write_text(f'''import random, struct, sys, time
data, t, i = open(open({str(tmp / "now")!r}).read(), "rb").read(), time.time(), 0
while True:
    c = data[i * 640:(i + 1) * 640]
    if len(c) < 640:
        c = struct.pack("<320h", *[random.randint(-20, 20) for _ in range(320)])
    try:
        sys.stdout.buffer.write(c), sys.stdout.buffer.flush()
    except BrokenPipeError:
        break
    i += 1
    time.sleep(max(0, t + i * 0.02 - time.time()))
''')
config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
(config.CONFIG_DIR / "config.json").write_text(json.dumps({**server, "setup_done": True, "sound": "off", "cleanup": how != "off", "stt_source": "builtin", "stt_local": model, "language": "en", "project_names": False,
                                                          "styles": {"chat": "casual", "work": "casual", "email": "formal", "prompts": "casual", "other": "casual"}, "mic_command": f"{sys.executable} {tmp / 'mic.py'}"}))
steps: list[tuple[str, float, float]] = []


def timed(cls, name, what):
    old = getattr(cls, name)

    def run(self, *a, **k):
        t = time.monotonic()
        try:
            return old(self, *a, **k)
        finally:
            steps.append((what, t, time.monotonic()))
    setattr(cls, name, run)


for name, what in (("peek", "look"), ("transcribe", "hear"), ("polish", "clean")):
    timed(client.Client, name, what)
a = app.App(sys.argv[:1], hidden=True)
a.hub.poll.stop()
e, box = a.engine, QPlainTextEdit()
box.resize(700, 400)
box.show()
box.activateWindow()


def pump(s, until=lambda: False):
    end = time.monotonic() + s
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.002)
    return bool(until())


def clip(path):
    """The first so many seconds, up to the end of a word."""
    with wave.open(path) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1, f.getnchannels())[:, 0]
        x = x if f.getframerate() == 16000 else np.interp(np.arange(0, len(x), f.getframerate() / 16000), np.arange(len(x)), x).astype("<i2")
    x = x[:int(seconds * 16000)]
    loud = np.sqrt((x[:len(x) // 320 * 320].reshape(-1, 320).astype(float) ** 2).mean(1))
    limit = np.percentile(loud, 90) / 12
    end = next((i for i in range(len(loud) - 1, 20, -1) if loud[i] > limit), len(loud))
    pause = next((i for i in range(end - 5, 50, -1) if (loud[i:i + 9] < limit).all()), end)  # after a word, not in the middle of one
    return x[:(pause + 3) * 320]


a.client.get_ready()
pump(1)
pump(60, lambda: not any(t.name == "sotto-practice" for t in threading.enumerate()))  # as it is a little while after a start
rows = []
for n, path in enumerate([files[0], *files]):
    x = clip(path) if n else clip(path)[:16000 * 4]
    (tmp / "now").with_suffix(".pcm").write_bytes(x.tobytes())
    (tmp / "now").write_text(str(tmp / "now.pcm"))
    box.clear(), steps.clear()
    pump(0.6)
    e._on_key("down", time.monotonic())
    e.desktop.key_down = lambda name: True
    begun = time.monotonic()
    pump(len(x) / 16000 + (dice.uniform(0.1, 0.6) if os.environ.get("SPREAD") else 0.25))
    up = time.monotonic()
    e._on_key("up", up)
    pump(40, lambda: bool(box.toPlainText()))
    took = time.monotonic() - up
    pump(0.5)
    if not n:
        continue
    after = [(w, max(0, s - up), t - up) for w, s, t in steps if t > up]
    rows.append(took)
    print(f"{Path(path).name[:26]:27}{len(x) / 16000:5.1f} s, {len(box.toPlainText().split()):3} words: {took * 1000:5.0f} ms   " + ", ".join(f"{w} {s * 1000:.0f}-{t * 1000:.0f}" for w, s, t in after), flush=True)
rows.sort()
print(f"{len(rows)} dictations: half under {statistics.median(rows) * 1000:.0f} ms, slowest {rows[-1] * 1000:.0f} ms, {sum(r < 0.5 for r in rows)} under half a second")
sys.stdout.flush()
os._exit(0)
