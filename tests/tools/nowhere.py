"""Words that no text box took: a window with nothing to type into, then a real browser with a box. Nothing may get lost, and nobody may be told so for nothing.
Chrome comes for the words even when no box is active, so there it can't be known.
nested.sh python nowhere.py [BROWSER]..., the path of Chrome, Chromium or Firefox"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
tmp, failures = Path(tempfile.mkdtemp(prefix="sotto-nowhere-")), []
os.environ.update({f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, HOME=str(tmp), DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", LIBGL_ALWAYS_SOFTWARE="1")
from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app, config  # noqa: E402

config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
(config.CONFIG_DIR / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server"}))
a, d = app.App(sys.argv[:1], hidden=True), display.Display()
a.hub.poll.stop()
e = a.engine
page = tmp / "page.html"
page.write_text("<title>start</title><body style='margin:0'><h1 style='height:300px'>Nothing to type into here</h1><textarea id=t style='width:600px;height:200px' "
                "oninput=\"document.title='got:'+this.value\"></textarea>")


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.004)
    return bool(until())


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def say(words):
    s = e._new_session(e.desktop.focused())
    e.pending.append(s)
    s.released = time.monotonic()
    e._on_done(s, {"raw": words, "text": words, "polished": False})


def click(x, y):
    xtest.fake_input(d, X.MotionNotify, x=x, y=y)
    for what in (X.ButtonPress, X.ButtonRelease):
        xtest.fake_input(d, what, 1)
    d.sync()
    pump(0.6)


def keys(*names):
    codes = [d.keysym_to_keycode(XK.string_to_keysym(n)) for n in names]
    for c in codes:
        xtest.fake_input(d, X.KeyPress, c)
    for c in reversed(codes):
        xtest.fake_input(d, X.KeyRelease, c)
    d.sync()


def title():
    return (e.desktop.focused() or {}).get("title", "")


def copy(what):
    p = subprocess.Popen(["xclip", "-selection", "clipboard"], stdin=subprocess.PIPE)
    p.communicate(what.encode())
    pump(0.4)


def copied():
    return (lambda p: (pump(1, lambda: p.poll() is not None), p.communicate(timeout=1)[0].decode())[1])(subprocess.Popen(["xclip", "-o", "-selection", "clipboard"], stdout=subprocess.PIPE))


def shoot(name):
    if out := os.environ.get("SOTTO_SHOTS"):
        subprocess.run(["import", "-window", "root", f"{out}/nowhere-{name}.png"])


told = lambda: e.notice.startswith("Copied. Click a text box")  # noqa: E731
CHROME = [f"--user-data-dir={tmp / 'chrome'}", "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--disable-sync", "--window-size=1100,700", "--window-position=20,20", page.as_uri()]
FIREFOX = ["--profile", str(tmp / "firefox"), "--no-remote", "--width", "1100", "--height", "700", page.as_uri()]
p = subprocess.Popen(["zenity", "--info", "--title=start", "--text=Nothing to type into here"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
pump(8, lambda: "start" in title())
pump(0.5)
copy("what was there before")
say("These words have nowhere to go.")
pump(4, told)
pump(0.5)
shoot("told")
expect(told() and e.detail == "These words have nowhere to go.", "it says that no text box took them")
pump(8, lambda: e._ours is None)
pump(0.3)
expect(copied() == "These words have nowhere to go.", "and they are copied")
p.terminate()
for program in sys.argv[1:] or [n for n in ("google-chrome", "chromium", "firefox") if shutil.which(n)]:
    name = Path(program).name
    (tmp / "firefox").mkdir(exist_ok=True)
    (tmp / "firefox" / "user.js").write_text('user_pref("browser.aboutwelcome.enabled", false); user_pref("datareporting.policy.dataSubmissionEnabled", false); user_pref("browser.shell.checkDefaultBrowser", false);')
    p = subprocess.Popen([program, *(FIREFOX if "firefox" in name else CHROME)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pump(12, lambda: "start" in title())
    pump(1.5)
    print("     in front:", {k: v for k, v in (e.desktop.focused() or {}).items() if k in ("class", "title", "terminal", "insert")}, flush=True)
    copy("what was there before")
    click(300, 580)
    seen = []
    for n in range(4):
        say(f"Number {n}.")
        pump(2.2, lambda: seen.append(told()) or False)
    expect("Number 0. Number 1. Number 2. Number 3." in title() and not any(seen), f"{name}: with a box, nobody is told anything: {title()!r}")
    pump(9, lambda: e._ours is None)
    pump(0.3)
    expect(copied() == "what was there before", f"{name}: and what had been copied is back")
    p.terminate()
    p.wait(10)
shutil.rmtree(tmp, ignore_errors=True)
print("FAILED:" if failures else "all good", *failures, sep="\n  " if failures else " ")
os._exit(bool(failures))
