"""A word is put right with real keys in a real terminal, and offered for the dictionary. nested.sh python retouch.py [OUT]"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

here, tmp = Path(__file__).resolve().parent, Path(tempfile.mkdtemp(prefix="sotto-retouch-"))
out = Path(sys.argv[1]) if len(sys.argv) > 1 else tmp
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
for f in ("sotto", "librewispr"):
    (tmp / f).mkdir()
    (tmp / f / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server"}))

from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app  # noqa: E402

a = app.App(sys.argv[:1], hidden=True)
a.hub.poll.stop()
d, failures, box = display.Display(), [], tmp / "box"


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


def press(*names):
    for name in names:
        held = []
        *mods, key = name.split("+") if len(name) > 1 else [name]
        if len(key) == 1 and key.isupper():
            mods = [*mods, "Shift_L"]
        for m, down in [*((m, True) for m in mods), (key, True), (key, False), *((m, False) for m in reversed(mods))]:
            xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(m)))
            d.sync()
            held.append(m)
            pump(0.012)
        pump(0.03)


def written():
    return box.read_bytes() if box.exists() else b""


terminal = subprocess.Popen(["ghostty", "--gtk-single-instance=false", "--window-width=90", "--window-height=20", "-e", sys.executable, str(here / "ttybox.py"), str(box)], env={**os.environ, "LIBGL_ALWAYS_SOFTWARE": "1"},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    pump(3.5)
    a.engine.paste_text("Can you ask kira")
    expect(pump(3, lambda: b"kira" in written()), "the dictation is in the terminal")
    pump(0.6)
    press(*["BackSpace"] * 4, *"Kyra")
    expect(b"\x7f\x7f\x7f\x7fKyra" in written() or b"\x08\x08\x08\x08Kyra" in written(), "the keys reach the terminal as always")
    expect(pump(3, lambda: a.engine.state == "notice"), f"and there is a question: {a.engine._notice} {a.engine._detail}")
    pump(0.4)
    subprocess.run(["import", "-window", "root", str(out / "question.png")])
    a.engine.act()
    pump(0.3)
    expect([w["word"] for w in a.store.words()] == ["Kyra"], f"a yes puts it into the dictionary, and it says so: {a.engine._notice}")
    subprocess.run(["import", "-window", "root", str(out / "answer.png")])
    expect(a.store.personal().fix("tell kira about it")[0] == "tell Kyra about it", "from now on, it is heard right")
    a.engine._dismiss()
    expect(a.engine._spaced("about the plan", a.engine.desktop.focused()) == " about the plan", "and the next dictation begins with a space")
    a.engine.paste_text("and the budget")
    pump(1)
    press("space", *"secret", *["BackSpace"] * 3)
    pump(2)
    expect(a.retouch.copy is None and a.engine.state == "idle", "whoever goes on writing isn't followed")
    a.engine.paste_text("open cooper netties")
    pump(1)
    press("Control_L+w", "Control_L+w", *"Kubernetes", "Return")
    expect(pump(2, lambda: "Kubernetes" in a.engine._notice), f"two words taken away with Ctrl+W, and Enter right after: {a.engine._notice}")
finally:
    terminal.terminate()
print(f"{len(failures)} failures" if failures else "all good", flush=True)
a.engine.shutdown()
sys.stdout.flush()
os._exit(bool(failures))
