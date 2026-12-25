"""The dictation key pressed again and again, or held, without a word, next to a speech model that answers "Woo!" to every sound: nothing may be written,
and afterwards a real dictation has to work. Real keys, on a hidden display.   nested.sh python spam.py [ROUNDS]"""
import json
import os
import random
import sys
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

repo = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(repo))
tmp, failures, asked, answer = Path(tempfile.mkdtemp(prefix="sotto-spam-")), [], [], ["Woo!"]
os.environ.update({f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent")


class Model(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.reply({"data": [{"id": "stand-in"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        asked.append(1)
        self.reply({"text": answer[0]})

    def reply(self, what):
        body = json.dumps(what).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=server.serve_forever, daemon=True).start()
from sotto import sounds  # noqa: E402

chime = np.zeros(16000 * 30)  # the app's own sounds, as the microphone of a laptop hears them from its speakers
for name, at in (("stop", 0.0), ("start", 0.18)):
    x = sounds.render("felt", name)
    x = np.tanh(1.2 * x[:len(x) // 3 * 3].reshape(-1, 3).mean(1) / np.abs(x).max()) * 1500
    chime[int(at * 16000):][:len(x)] += x
(tmp / "chime.pcm").write_bytes(chime.astype("<i2").tobytes())
if real := os.environ.get("RECORDING"):  # 16 kHz, one channel: a real microphone while somebody pressed the key and said nothing
    with wave.open(real) as f:
        (tmp / "chime.pcm").write_bytes(f.readframes(f.getnframes())[int(float(os.environ.get("FROM", "1.2")) * 16000) * 2:])
sounds._play = lambda path: None  # not on the real speakers
(tmp / "mic.py").write_text(f'''import array, os, random, struct, sys, time
own = array.array("h", open({str(tmp / "chime.pcm")!r}, "rb").read())
speech = open({str(tmp / "now")!r}).read()
data, t, i = open(speech, "rb").read() if speech else b"", time.time(), 0
while True:
    c = data[i * 640:(i + 1) * 640]
    if len(c) < 640:  # a room, and now and then the click of a key
        loud = 6000 if random.random() < 0.05 or i == 6 else 25
        c = struct.pack("<320h", *[random.randint(-loud, loud) if n < 60 else random.randint(-25, 25) for n in range(320)])
    c = struct.pack("<320h", *[max(-32767, min(32767, a + b)) for a, b in zip(struct.unpack("<320h", c), own[i * 320:(i + 1) * 320] or [0] * 320)])
    try:
        sys.stdout.buffer.write(c), sys.stdout.buffer.flush()
    except BrokenPipeError:
        break
    i += 1
    time.sleep(max(0, t + i * 0.02 - time.time()))
''')
with wave.open(str(repo / "tests/data/speech.wav")) as f:
    (tmp / "speech.pcm").write_bytes(f.readframes(f.getnframes()))
    length = f.getnframes() / f.getframerate()
(tmp / "now").write_text("")
from PySide6.QtWidgets import QPlainTextEdit  # noqa: E402
from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app, config  # noqa: E402

config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
(config.CONFIG_DIR / "config.json").write_text(json.dumps({"setup_done": True, "sound": "felt", "cleanup": False, "stt_source": "server", "stt_url": f"http://127.0.0.1:{server.server_port}/v1", "hotkey": "Control_R",
                                                          "mic_command": f"{sys.executable} {tmp / 'mic.py'}"}))
a, d, dice = app.App(sys.argv[:1], hidden=True), display.Display(), random.Random(3)
a.hub.poll.stop()
e, box, said = a.engine, QPlainTextEdit(), []
box.resize(600, 300)
box.show()
box.activateWindow()
e.changed.connect(lambda: e._state == "notice" and (not said or said[-1] != e.notice) and said.append(e.notice))


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.002)
    return bool(until())


def key(down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.XK_Control_R))
    d.sync()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def at_rest():
    """Hands-free may be on after an odd number of taps. One more ends it."""
    pump(1.2)
    if e.recorder:
        key(True), pump(0.05), key(False)
    return pump(8, lambda: not e.recorder and not e.working)


pump(2.5)
rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 40
for name, n, held, between in (("as fast as it goes", rounds, (0.02, 0.09), (0.02, 0.08)), ("quick taps", rounds, (0.04, 0.2), (0.05, 0.45)), ("held without a word", max(4, rounds // 5), (0.4, 1.7), (0.1, 0.5))):
    box.clear(), said.clear(), asked.clear()
    for _ in range(n):
        key(True), pump(dice.uniform(*held)), key(False), pump(dice.uniform(*between))
    rest = at_rest()
    expect(rest, f"{name}: at rest again after {n} presses")
    pump(0.5)
    expect(not box.toPlainText(), f"{name}: nothing is written, though the model made something up {len(asked)} times: {box.toPlainText()[:60]!r}")
    said[:] = [m for m in said if m != "Didn't catch that"]  # hands-free was on for a while, on a slow computer
    expect(not said, f"{name}: and nothing is said about it: {said}")
    answer[0], _ = "Can you send me the report?", (tmp / "now").write_text(str(tmp / "speech.pcm"))
    key(True), pump(length + 0.2), key(False)
    pump(6, lambda: "report" in box.toPlainText())
    expect(box.toPlainText().strip() == "Can you send me the report?", f"{name}: a real dictation works straight after: {box.toPlainText()!r}")
    answer[0], _ = "Woo!", (tmp / "now").write_text("")
    pump(1)
print("all good" if not failures else f"{len(failures)} failed")
os._exit(bool(failures))
