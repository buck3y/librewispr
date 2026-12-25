"""Five quick dictations into each kind of program that is installed here: do all of them arrive, once and in order, and how long does it take?
nested.sh python programs.py [BROWSER]..."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
tmp, failures = Path(tempfile.mkdtemp(prefix="sotto-programs-")), []
os.environ.update({f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, HOME=str(tmp), DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", LIBGL_ALWAYS_SOFTWARE="1")
from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app, config  # noqa: E402

config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
(config.CONFIG_DIR / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server"}))
a, d = app.App(sys.argv[:1], hidden=True), display.Display()
a.hub.poll.stop()
e, got, here = a.engine, tmp / "got", Path(__file__).resolve().parent
page = tmp / "page.html"
page.write_text("<title>start</title><textarea id=t autofocus style='width:900px;height:400px' oninput=\"document.title='got:'+this.value\"></textarea>")
qt = "import sys;from PySide6.QtWidgets import *;a=QApplication([]);b=%s();b.textChanged.connect(lambda *x:open(sys.argv[1],'w').write(b.%s()));b.resize(700,300);b.show();a.exec()"
tk = "import sys,tkinter as t;r=t.Tk();b=t.Text(r);b.pack();b.focus_force();b.bind('<<Modified>>',lambda x:(open(sys.argv[1],'w').write(b.get('1.0','end')),b.edit_modified(0)));r.mainloop()"
gtk = ("import sys,gi;gi.require_version('Gtk',sys.argv[2]);from gi.repository import Gtk,GLib;f=lambda b:open(sys.argv[1],'w').write(b.get_text(b.get_start_iter(),b.get_end_iter(),True))\n"
       "def go(app=None):\n v=Gtk.TextView();w=Gtk.ApplicationWindow(application=app) if app else Gtk.Window();v.get_buffer().connect('changed',f);w.set_default_size(700,300)\n"
       " (w.set_child if sys.argv[2]=='4.0' else w.add)(v);w.present() if sys.argv[2]=='4.0' else w.show_all()\n"
       "a=Gtk.Application() if sys.argv[2]=='4.0' else None\nif a: a.connect('activate',go);a.run()\nelse: go();Gtk.main()")
box = [sys.executable, str(here / "ttybox.py"), str(got)]
START = {"Qt text box": [sys.executable, "-c", qt % ("QPlainTextEdit", "toPlainText"), str(got)], "Qt line": [sys.executable, "-c", qt % ("QLineEdit", "text"), str(got)],
         "GTK 3": ["/usr/bin/python3", "-c", gtk, str(got), "3.0"], "GTK 4": ["/usr/bin/python3", "-c", gtk, str(got), "4.0"], "Tk": ["/usr/bin/python3", "-c", tk, str(got)],
         "ghostty": ["ghostty", "--gtk-single-instance=false", "-e", *box], "xterm": ["xterm", "-e", *box], "kitty": ["kitty", *box], "alacritty": ["alacritty", "-e", *box]}
for b in sys.argv[1:]:
    START[Path(b).name] = [b, *(["--profile", str(tmp / "ff"), "--no-remote", page.as_uri()] if "fox" in b or "wolf" in b else
                               [f"--user-data-dir={tmp / 'chrome'}", "--no-first-run", "--disable-gpu", page.as_uri()])]
(tmp / "ff").mkdir()
(tmp / "ff/user.js").write_text('user_pref("browser.aboutwelcome.enabled", false); user_pref("datareporting.policy.dataSubmissionEnabled", false); user_pref("browser.shell.checkDefaultBrowser", false);')


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.003)
    return bool(until())


def title():
    return (e.desktop.focused() or {}).get("title", "")


for name, cmd in START.items():
    if os.environ.get("ONLY") and os.environ["ONLY"] not in name:
        continue
    if not shutil.which(cmd[0]):
        continue
    got.unlink(missing_ok=True)
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not pump(12, lambda: (e.desktop.focused() or {}).get("window")):
        print(f"     {name}: didn't open", flush=True)
        p.kill()
        continue
    browser = "start" if cmd[-1].startswith("file:") else ""
    pump(8, lambda: browser in title())
    pump(1.5)
    there = lambda: title() if browser else got.read_text(errors="replace") if got.exists() else ""  # noqa: E731
    times, want = [], ["One.", "Two two.", "Three three three.", "Four.", "Five five."]
    for n, words in enumerate(want):
        s = e._new_session(e.desktop.focused())
        e.pending.append(s)
        s.released = begun = time.monotonic()
        if os.environ.get("READS"):
            pump(0.02)
            print("     ", n, "reads so far", [round((r - begun) * 1000) for r in getattr(e._ours, "reads", [])], flush=True)
        e._on_done(s, {"raw": words, "text": words, "polished": False})
        if n in (0, 1, 4):  # the others come right after one another
            pump(6, lambda: words in there())
            times.append(round((time.monotonic() - begun) * 1000))
    pump(4, lambda: not e.working)
    pump(0.3)
    text = " ".join(there().replace("got:", "").split())
    ok = " ".join(want) in text and all(text.count(w) == 1 for w in want)
    print(("ok   " if ok else "FAIL ") + f"{name:12} five dictations, after {times} ms, class {(e.desktop.focused() or {}).get('class')!r}" + ("" if ok else f": {text[:90]!r} {e._notice!r}"), flush=True)
    ok or failures.append(name)
    p.terminate()
    try:
        p.wait(4)
    except subprocess.TimeoutExpired:
        p.kill()
    pump(0.6)
shutil.rmtree(tmp, ignore_errors=True)
print("all good" if not failures else f"{len(failures)} failed")
os._exit(bool(failures))
