"""The first run, for real on a hidden Linux display: an empty computer, one click, one sentence.
nested.sh python firstrun.py FOLDER   FOLDER has the archive of Parakeet small, the file of Text Edit 0.8B and llama.cpp's archive,
under any name that contains "110m", "0.8b" and "llama". They are served from this computer at 25 MB a second."""
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-firstrun-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
os.environ["SOTTO_HOME"] = f"{tmp}/home"
os.environ.pop("SOTTO_MODELS", None)
have = [p for p in Path(sys.argv[1]).iterdir() if p.is_file()]
FILES = {what: next(p for p in have if mark in p.name.lower()) for what, mark in (("sherpa", "110m"), ("openwhispr", "0.8b"), ("llama", "llama"))}
(tmp / "speech.pcm").write_bytes((here.parent / "data/speech.wav").read_bytes()[44:])


class Shop(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = next(p for what, p in FILES.items() if self.path.startswith(f"/{what}"))
        self.send_response(200)
        self.send_header("content-length", str(path.stat().st_size))
        self.end_headers()
        with open(path, "rb") as f:
            while part := f.read(2_500_000):
                self.wfile.write(part)
                time.sleep(0.1)


shop = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
threading.Thread(target=shop.serve_forever, daemon=True).start()

from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app, locallm, localstt, sounds  # noqa: E402

fetch = localstt._fetch
localstt._fetch = locallm._fetch = lambda url, *a: fetch(f"http://127.0.0.1:{shop.server_port}/{url.rsplit('/', 1)[1]}", *a)
localstt.recommended = lambda: "parakeet-small"
locallm.recommended = lambda: "text-edit-0.8b"
app.microphones = lambda: [{"value": "", "label": "System default"}, {"value": "usb", "label": "USB headset"}]
sounds.play = lambda *a: None
opened = time.monotonic()
a = app.App(sys.argv[:1])
a.config.data.update(name="Sam", mic_command=f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}")
d, failures = display.Display(), []


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.004)
    return until()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def find(text, at=None):
    for c in (at or a.window.contentItem()).childItems():
        if c.isVisible():
            if c.property("text") == text:
                return c
            if got := find(text, c):
                return got


def click(text):
    c = find(text)
    p = c.mapToGlobal(c.width() / 2, c.height() / 2)
    xtest.fake_input(d, X.MotionNotify, x=int(p.x()), y=int(p.y()))
    xtest.fake_input(d, X.ButtonPress, 1)
    xtest.fake_input(d, X.ButtonRelease, 1)
    d.sync()


def shot(name):
    pump(0.3)
    if folder := os.environ.get("SOTTO_SHOTS"):
        a.window.grabWindow().save(f"{folder}/firstrun-{name}.png")


expect(pump(5, lambda: find("Welcome to Sotto") and find("Download")), f"it opens on the welcome page, {time.monotonic() - opened:.1f} s after starting")
pump(0.7)
shot("1-open")
click("Download")
expect(pump(5, lambda: a.hub._jobs), "one click starts the download")
key("Control_R", True)
pump(3)
shot("2-checking")
key("Control_R", False)
expect(pump(1, lambda: a.engine.state == "idle") and find("Stop"), "the key can be tried while it downloads")
shot("3-heard")
clicked = time.monotonic()
expect(pump(60, lambda: a.hub._server["ok"]), f"speech is ready {time.monotonic() - clicked:.0f} s later")
shot("4-speech-ready")
expect(pump(150, lambda: a.hub._server["llm"] and not a.hub._jobs), "and then the clean-up")
shot("5-ready")
key("Control_R", True)
pump(5.4)
key("Control_R", False)
let_go = time.monotonic()
expect(pump(20, lambda: find("Start using Sotto")), f"the first dictation lands in the box {time.monotonic() - let_go:.1f} s after letting go")
pump(0.5)
said = a.store.history()[0]["text"]
box = next(c for c in [a.window.activeFocusItem()] if c)
expect(box.property("text") == said and "Thursday" in said and "Friday" not in said, f"cleaned up: {box.property('text')!r}")
shot("6-landed")
click("Start using Sotto")
expect(pump(2, lambda: a.config["setup_done"] and find(said)), "and from then on it opens on Home")
shot("7-home")
print(f"{len(failures)} failures" if failures else "all good", flush=True)
a.engine.shutdown()
a.client.local.stop()
a.client.local_llm.stop()
shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush()
os._exit(bool(failures))
