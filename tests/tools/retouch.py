"""A word is put right with real keys and the mouse in real programs, and offered for the dictionary, or isn't. From the dictation key to the text everything is real, except
that a stand-in for a speech server "hears" what it was told to.

usage: nested.sh quiet.sh python retouch.py [NAME…]      on a hidden X11 display. NAME: qt, gtk, chrome, terminal, names. Programs that aren't installed are left out."""
import json
import os
import random
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

assert os.environ.get("DISPLAY", ":0") != ":0" or os.environ.get("CI"), "only on a hidden display"
assert os.environ.get("SOTTO_QUIET"), "only inside quiet.sh: on the real message bus, programs that are already open would show the new window on the real screen"
here, tmp = Path(__file__).resolve().parent, Path(tempfile.mkdtemp(prefix="sotto-retouch-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
sys.path.insert(0, str(here.parents[1]))
to_hear: list[str] = []


class Ears(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, what):
        body = json.dumps(what).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send({"data": [{"id": "ears"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        self._send({"text": to_hear.pop(0)})


ears = ThreadingHTTPServer(("127.0.0.1", 0), Ears)
threading.Thread(target=ears.serve_forever, daemon=True).start()
(tmp / "noise.pcm").write_bytes(struct.pack("<32000h", *[random.randint(-900, 900) for _ in range(32000)]))
for f in ("sotto", "librewispr"):
    (tmp / f).mkdir()
    (tmp / f / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server", "stt_url": f"http://127.0.0.1:{ears.server_port}/v1", "stt_model": "ears", "hotkey": "Control_R",
                                                     "styles": {k: "formal" for k in ("chat", "work", "email", "prompts", "other")}, "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'noise.pcm'}"}))

from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app, audio  # noqa: E402

audio.voice = lambda pcm, own=(), least=5: True  # the microphone here is silent, and what is "said" comes from the stand-in
a = app.App(sys.argv[:1], hidden=True)
e, d, only = a.engine, display.Display(), sys.argv[1:]
failures, asked, slow = [], [], [0.0]
e.changed.connect(lambda: asked.append(e.notice) if e.state == "notice" and e.notice.startswith("Add “") and asked[-1:] != [e.notice] else None)
SIGNS = {" ": "space", ".": "period", ",": "comma", "'": "apostrophe", "-": "minus"}


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.002)
    return until()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)
    return ok


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def press(*names, hold=0.012):
    """ "Left", "Shift_L+Left", or letters."""
    for name in names:
        *mods, last = name.split("+") if len(name) > 1 else [name]
        mods, last = [*mods, *(["Shift_L"] if len(last) == 1 and last.isupper() else [])], SIGNS.get(last, last)
        for m in mods:
            key(m, True)
        key(last, True)
        key(last, False)  # at once: on a busy computer it would begin to repeat
        pump(hold)
        for m in reversed(mods):
            key(m, False)
        pump(0.03)


def say(words, then=0.4):
    to_hear.append(words)
    key("Control_R", True)
    pump(0.7)
    key("Control_R", False)
    pump(5, lambda: not to_hear and not e.working)
    pump(then + slow[0])


def question(seconds=2.6):
    pump(seconds, lambda: e.state == "notice")
    return e.notice if e.state == "notice" else ""


def shot(name):
    if out := os.environ.get("SOTTO_SHOTS"):
        pump(0.6)
        subprocess.run(["import", "-window", "root", f"{out}/{name}.png"])


def fresh():
    """Nobody has said anything yet."""
    a.retouch._waiting.clear()
    a.retouch._since = 0.0
    e._dismiss()
    a.store.forget_learned()
    a.store.db.execute("DELETE FROM dictionary")
    a.store.reread()
    a.retouch.stop()
    a.retouch._asked.clear()
    asked.clear()


def click(x, y, times=1):
    xtest.fake_input(d, X.MotionNotify, x=x, y=y)
    for _ in range(times):
        xtest.fake_input(d, X.ButtonPress, 1), xtest.fake_input(d, X.ButtonRelease, 1), d.sync()
        pump(0.06)


def highlighted():
    return subprocess.run(["xclip", "-o", "-selection", "primary"], capture_output=True, text=True, timeout=5).stdout


def everything():
    press("Control_L+a")
    pump(0.4 + slow[0])
    return highlighted()


def program(name, cmd, wait, read=everything, clear=lambda: press("Control_L+a", "BackSpace"), box=True, top=42):
    """`top`: how far down the first line may begin. `box`: a text box, and not a terminal, where the mouse marks a word but doesn't move the cursor."""
    if only and name not in only or not shutil.which(str(cmd[0])):
        return print(f"     {name}: left out")
    slow[0], home = 1.0 if name == "chrome" else 0.0, tempfile.mkdtemp(prefix="home-", dir=tmp)  # without a graphics card, it takes its time to show anything
    p = subprocess.Popen([str(c) for c in cmd], env={**os.environ, "HOME": home, "LIBGL_ALWAYS_SOFTWARE": "1", **{f"XDG_{v}_HOME": home for v in ("CONFIG", "DATA", "CACHE")}}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    pump(20, lambda: e.desktop.focused())
    pump(wait)

    def again(words):
        fresh()
        clear()
        pump(0.3)
        say(words)
    try:
        again("Can you ask kira about the budget.")
        press(*["Left"] * len(" about the budget."))
        press(*["BackSpace"] * 4, *"Kyra")
        expect(question() == "Add “Kyra” to your dictionary?", f"{name}: a word in the middle is put right, and there is a question: {e.notice} {e.detail}")
        shot(f"{name}-question")
        e.act()
        pump(0.2)
        expect([w["word"] for w in a.store.words()] == ["Kyra"], f"{name}: a yes puts it into the dictionary: {e.notice}")
        press("End")
        say("And tell kira too.")
        now = read()
        expect("Can you ask Kyra about the budget. And tell Kyra too." in now, f"{name}: from then on it is heard right: {now!r}")

        again("See you on Monday.")
        press("BackSpace", *["BackSpace"] * 6, *"Tuesday.")
        expect(not question(), f"{name}: Monday became Tuesday, and nobody asks. {e.notice}")

        again("Please call Sarah.")
        press("BackSpace", "BackSpace", ".")
        expect(question() == "Add “Sara” to your dictionary?" and "every “Sarah”" in e.detail, f"{name}: Sarah became Sara: {e.detail}")
        e.dismiss()
        again_ = a.store.refused("Sarah", "Sara")
        press("BackSpace", "BackSpace", *"ah.")
        e._dismiss(), a.retouch.stop()
        say(" Please call Sarah.")
        press("BackSpace", "BackSpace", ".", "Return") if not box else press("BackSpace", "BackSpace", ".", "Up")
        expect(again_ and not question(), f"{name}: after a no, nobody asks again")

        again("We gave it to anushka and it works fine.")
        key("BackSpace", True)  # held down, until the words are gone
        pump(8, lambda: a.retouch.copies and len(a.retouch.copies[0].text) <= len("We gave it to ") + 4)
        key("BackSpace", False)
        pump(0.3)
        left = a.retouch.copies[0].text if a.retouch.copies else ""
        press(*["BackSpace"] * (len(left) - len("We gave it to ")), *"Anoushka and it does")
        got, now = question(), read()
        expect("We gave it to Anoushka and it does" in now and got == "Add “Anoushka” to your dictionary?", f"{name}: Backspace was held down, and every letter of it counted: {now!r} {got}")

        again("Ask kira.")
        say("It is about the budget.", then=0.15)
        say("And about the plan.")  # made-up keys aren't told from our own in the first quarter of a second. Real ones are
        press(*["Left"] * len(". It is about the budget. And about the plan."))
        press(*["BackSpace"] * 4, *"Kyra")
        expect(question() == "Add “Kyra” to your dictionary?", f"{name}: after three quick dictations, in the first of them")
        now = read()
        expect("Ask Kyra. It is about the budget. And about the plan." in now, f"{name}: nothing is lost, doubled or joined: {now!r}")
        if box:
            again("Ask kira")
            press(*["Shift_L+Left"] * 4, *"Kyra")
            expect(question() == "Add “Kyra” to your dictionary?", f"{name}: highlighted with Shift, and typed over: {read()!r}")
            again("Ask kira")
            press("Control_L+Shift_L+Left", *"Kyra", "Return")
            expect(question() == "Add “Kyra” to your dictionary?", f"{name}: the same word by word, and Enter: {read()!r}")
            again("Send it to kira, please.")
            press(*["Control_L+BackSpace"] * 4, *"Kyra, please.")
            expect(question() == "Add “Kyra” to your dictionary?", f"{name}: taken away word by word, whatever a word is here: {read()!r}")
            again("Kira")
            press("Home", *"Kyra", *["Delete"] * 4)
            expect(question() == "Add “Kyra” to your dictionary?", f"{name}: typed in front of it: {read()!r}")
            again("Kira will send it to you.")
            window = e.desktop.place(e.desktop.focused()["window"])["rect"]
            for y in range(top, top + 60, 7):  # wherever the first line is
                click(window[0] + 14, window[1] + y, 2)
                pump(0.12)
                if highlighted() == "Kira":
                    break
                pump(0.5)
            if expect(highlighted() == "Kira", f"{name}: the mouse marks the first word"):
                press(*"Kyra")
                expect(question() == "Add “Kyra” to your dictionary?", f"{name}: typed over what the mouse marked: {read()!r}")
            again("Kira will send it to you.")
            click(window[0] + window[2] - 60, window[1] + window[3] - 60)
            press(*["BackSpace"] * 3, *"secret")
            expect(not a.retouch.copies and not question(0.5), f"{name}: after a click, no key is followed")
    finally:
        for s in (signal.SIGCONT, signal.SIGKILL):
            os.killpg(p.pid, s)
        pump(0.5)


def names():
    """The title of a chat has the right spelling."""
    if only and "names" not in only:
        return
    box = tmp / "chat"
    for title, want in (("Priya Raghunathan (DM) - Acme - Slack", "Hi Priya, did Raghunathan write to you?"), ("Priya Raghunathan - Slack (Private)", "Hi pria, did Raghu Nathan write to you?")):
        code = f"import sys\nfrom PySide6.QtWidgets import QApplication, QPlainTextEdit\na = QApplication(['Slack'])\na.setApplicationName('Slack')\ne = QPlainTextEdit()\ne.setWindowTitle({title!r})\n" \
               f"e.textChanged.connect(lambda: open({str(box)!r}, 'w').write(e.toPlainText()))\ne.resize(700, 400)\ne.show()\ne.activateWindow()\na.exec()"
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pump(2)
        fresh()
        e._ended = None  # the second window can get the number of the first
        seen = e.desktop.focused()
        say("Hi pria, did Raghu Nathan write to you?")
        now = box.read_text()
        expect(now == want, f"names from {seen['class']!r}, {seen['title']!r}: {now!r}")
        expect(not a.store.words(), "and they aren't kept")
        box.unlink()
        p.kill()
        pump(0.5)


def chrome():
    found = [shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser")] + sorted(map(str, Path.home().glob(".cache/ms-playwright/chromium-*/*/chrome")))
    return next(filter(None, found), "no-chrome")


(tmp / "area.html").write_text("<!doctype html><meta charset=utf-8><title>Area</title><style>body{margin:0}</style><textarea id=t style='width:900px;height:500px;font-size:20px'></textarea><script>t.focus()</script>")
box, tty = tmp / "box.txt", tmp / "tty"
pump(2)


program("qt", [sys.executable, here / "textbox.py", box], 2, box.read_text)
program("gtk", ["xed"], 3, top=120)
program("chrome", [chrome(), "--no-first-run", "--no-default-browser-check", "--no-sandbox", "--disable-gpu", f"--user-data-dir={tmp / 'chrome'}", f"--app={(tmp / 'area.html').as_uri()}"], 6, top=155)
# Bash reads its line by itself, so all keys work as in a text box. Its prompt is empty, and Enter shows what it got.
(tmp / "bashrc").write_text("PS1=''\nbind 'set enable-bracketed-paste on'\nbind -x '\"\\C-o\": printf %s \"$READLINE_LINE\" > " + str(tty) + "'\nbind '\"\\C-g\": kill-whole-line'\n")


def line():
    press("Control_L+o")
    pump(0.3)
    return tty.read_text()


program("terminal", ["ghostty", "--gtk-single-instance=false", "--window-width=100", "--window-height=20", "-e", "bash", "--rcfile", tmp / "bashrc", "-i"], 4, line, lambda: press("Control_L+g"), box=False)
names()
print(f"{len(failures)} failures" if failures else "all good", flush=True)
e.shutdown()
shutil.rmtree(tmp, ignore_errors=True)
sys.stdout.flush()
os._exit(bool(failures))
