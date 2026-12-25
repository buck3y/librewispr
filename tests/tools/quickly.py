"""Many very short dictations in a row with any dictation key, with the whole app, real key events and a real paste, on X11. Speech recognition is a
stand-in that counts, so each text has to arrive once, whole, in order and with a space before it, and no key may be left in a wrong state.
SOTTO_TEST_DISPLAY=64 tests/tools/nested.sh .venv/bin/python tests/tools/quickly.py Caps_Lock [how many]"""
import itertools
import json
import os
import random
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

here = Path(__file__).resolve().parent
KEY, MANY = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 200
tmp = Path(tempfile.mkdtemp(prefix="sotto-quickly-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
sys.path.insert(0, str(here.parents[1]))
random.seed(7)
count = itertools.count(1)


class Server(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self._send({"data": []})

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        self._send({"text": f"Sentence {next(count)} is here."})

    def _send(self, what):
        body = json.dumps(what).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
(tmp / "speech.pcm").write_bytes((here.parent / "data/speech.wav").read_bytes()[44:])
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server", "stt_url": f"http://127.0.0.1:{server.server_port}/v1", "stt_model": "x",
                                                   "hotkey": KEY, "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"}))
from PySide6.QtWidgets import QPlainTextEdit  # noqa: E402
from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app  # noqa: E402

d = display.Display()
keys = {"Control_Super": ["Control_L", "Super_L"]}.get(KEY, [KEY])
a = app.App(sys.argv[:1], hidden=True)
box = QPlainTextEdit()
box.show()


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        a.qt.processEvents()
        time.sleep(0.002)
    return bool(until())


def key(down):
    for k in keys if down else reversed(keys):
        xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(k)))
    d.sync()


pump(2)
box.activateWindow()
box.setFocus()
pump(0.5)
stuck = capitals = begun_late = 0
for _ in range(MANY):
    key(True)
    begun_late += not pump(0.25, lambda: a.engine.recorder is not None)
    pump(random.uniform(0.3, 0.4))
    key(False)
    pump(random.uniform(0.05, 0.15))
    stuck += not pump(0.5, lambda: a.engine.recorder is None and not a.engine.desktop.key_down(KEY))
    capitals += bool(d.screen().root.query_pointer().mask & X.LockMask)
pump(60, lambda: not a.engine.working)
pump(0.5)
want = " ".join(f"Sentence {n} is here." for n in range(1, MANY + 1))
got = box.toPlainText()
heard = next(count) - 1
missing = sum(f"Sentence {n} is here." not in got for n in range(1, MANY + 1))
double = sum(got.count(f"Sentence {n} is here.") > 1 for n in range(1, MANY + 1))
ok = got == want and heard == MANY and not (stuck or capitals or any(d.query_keymap()))
print(f"{'ok  ' if ok else 'FAIL'} {MANY} quick dictations with {KEY}: {heard} heard, {missing} missing, {double} double, in order and with spaces: {got == want}; "
      f"after them, {stuck} still recording, {capitals} with capitals on; {begun_late} began more than a quarter of a second after the key", flush=True)
a.engine.shutdown()
os._exit(not ok)
