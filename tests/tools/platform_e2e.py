"""The whole app on this operating system: a real key press, a recorded sentence, a real paste.
Runs on CI for macOS, Windows and Linux. Takes over the keyboard for about 20 seconds.

usage: platform_e2e.py [model folder]   with a folder, speech recognition is the real built-in model"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-platform-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
os.environ["SOTTO_DEBUG"] = "1"
if len(sys.argv) > 1:
    os.environ["SOTTO_MODELS"] = sys.argv[1]
sys.path.insert(0, str(here.parents[1]))

SAID = "um can you send me the report by friday no wait thursday end of day"
CLEAN = "Can you send me the report by Thursday end of day?"


class Server(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, kind="application/json"):
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(b'{"data": []}')

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        if self.path.endswith("transcriptions"):
            return self._send(json.dumps({"text": SAID}).encode())
        self._send(b"data: " + json.dumps({"choices": [{"delta": {"content": CLEAN}}]}).encode() + b"\n\ndata: [DONE]\n\n", "text/event-stream")


srv = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}/v1"

pcm = tmp / "speech.pcm"
pcm.write_bytes((here.parent / "data/speech.wav").read_bytes()[44:])
mic = f"{sys.executable} {here / 'fake_mic.py'} {pcm}"
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({
    "setup_done": True, "sounds": False, "mic_command": mic, "stt_source": "builtin" if len(sys.argv) > 1 else "server", "stt_local": os.environ.get("SOTTO_TEST_MODEL", "parakeet-small"),
    "stt_url": url, "stt_model": "x", "llm_url": url, "llm_model": "x"}))

from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QPlainTextEdit  # noqa: E402

from sotto import app, desktop  # noqa: E402

if sys.platform == "win32":
    from sotto.desktop import windows as W
    CODES = {"hot": 0xA3, "space": 0x20, "escape": 0x1B}

    def key(name, down):
        W.send_keys([(CODES[name], down)], tag=0)
elif sys.platform == "darwin":
    import Quartz as Q
    CODES = {"hot": 61, "space": 49, "escape": 53}

    def key(name, down):
        e = Q.CGEventCreateKeyboardEvent(None, CODES[name], down)
        if name == "hot":
            Q.CGEventSetType(e, Q.kCGEventFlagsChanged)
            Q.CGEventSetFlags(e, (Q.kCGEventFlagMaskAlternate | 0x40) if down else 0)
        Q.CGEventPost(Q.kCGHIDEventTap, e)
else:
    from Xlib import XK, X, display
    from Xlib.ext import xtest
    _d = display.Display()
    CODES = {"hot": "Control_R", "space": "space", "escape": "Escape"}

    def key(name, down):
        xtest.fake_input(_d, X.KeyPress if down else X.KeyRelease, _d.keysym_to_keycode(XK.string_to_keysym(CODES[name])))
        _d.sync()

print("permission:", desktop.permission() or "none needed", flush=True)
a = app.App(sys.argv[:1], hidden=True)
box = QPlainTextEdit()
box.setWindowTitle("Text box")
box.resize(640, 320)
box.show()
box.raise_()
box.activateWindow()
failures = []


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.005)
    return until()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def tap(name):
    key(name, True)
    pump(0.06)
    key(name, False)


pump(2.5)
expect(a.pill.isVisible(), "the pill is on screen")
print("focused:", {k: v for k, v in (a.engine.desktop.focused() or {}).items()}, flush=True)
QGuiApplication.clipboard().setText("ORIGINAL")
pump(0.3)

key("hot", True)
expect(pump(2, lambda: a.engine.state == "recording"), "holding the key starts recording")
pump(5.4)
key("hot", False)
begun = time.monotonic()
expect(pump(10, lambda: "report" in box.toPlainText()), "the text is pasted into the focused app")
print(f"     {round((time.monotonic() - begun) * 1000)} ms after letting go: {box.toPlainText()!r}", flush=True)
expect(box.toPlainText() == CLEAN, "and it is the cleaned-up text")
if h := a.store.history():
    print(f"     heard: {h[0]['raw']!r}", flush=True)
    expect("report by" in h[0]["raw"].lower(), "speech was recognised")
expect(pump(4, lambda: QGuiApplication.clipboard().text() == "ORIGINAL"), "the clipboard is put back")

tap("hot")
pump(0.12)
tap("hot")
expect(pump(1, lambda: a.engine.free), "double-tap goes hands-free")
pump(1.3)
tap("escape")
expect(pump(1, lambda: a.engine.state == "notice"), "Escape cancels")
a.engine._dismiss()
a.engine.last = None

before = box.toPlainText()
key("hot", True)
pump(0.1)
tap("space")
key("hot", False)
expect(pump(1.5, lambda: a.notes.active), "the key plus Space starts a long recording")
expect(box.toPlainText() == before, "and the space isn't typed")
pump(5.6)
key("hot", True)
pump(0.1)
tap("space")
key("hot", False)
expect(pump(2, lambda: not a.notes.active), "the same again stops it")
expect(pump(10, lambda: a.notes.waiting == 0 and a.store.notes()[0]["parts"] > 0), "and its text is saved")
print(f"     {a.store.notes()[0]['name']!r}, {a.store.notes()[0]['length']}", flush=True)
a.window.show()
pump(0.6)
shots = Path(os.environ.get("SOTTO_SHOTS", tmp))
shots.mkdir(exist_ok=True)
a.window.grabWindow().save(str(shots / f"{sys.platform}-window.png"))
QGuiApplication.primaryScreen().grabWindow(0).save(str(shots / f"{sys.platform}-screen.png"))
a.notes.shutdown()
a.engine.shutdown()
print(f"{len(failures)} failures" if failures else "all good", flush=True)
sys.stdout.flush()
os._exit(bool(failures))
