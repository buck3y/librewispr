"""The pill, for real on a hidden Linux display: how fast it answers, what it costs, and that it never gets in the way.
nested.sh python pill.py"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-pill-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
(tmp / "speech.pcm").write_bytes((here.parent / "data/speech.wav").read_bytes()[44:])
(tmp / "slow.py").write_text(f"import time, runpy, sys\ntime.sleep(0.5)\nsys.argv = ['fake_mic.py', {str(tmp / 'speech.pcm')!r}]\nrunpy.run_path({str(here / 'fake_mic.py')!r})\n")
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server", "mic_command": f"{sys.executable} {tmp / 'slow.py'}"}))

from PySide6.QtCore import QEventLoop, QObject  # noqa: E402
from PySide6.QtWidgets import QPushButton  # noqa: E402
from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app  # noqa: E402

app.microphones = lambda: [{"value": "", "label": "System default"}, {"value": "usb", "label": "USB headset"}]
a = app.App(sys.argv[:1], hidden=True)
a.hub.poll.stop()
a.store.add("x", "Can you send me the draft by Thursday?", "", 5, 600, True, True)
d, failures, frames = display.Display(), [], []
screen = a.qt.primaryScreen().geometry()
clicks = []
under = QPushButton("The app being used")  # fills the screen, below the pill
under.setGeometry(screen)
under.pressed.connect(lambda: clicks.append(1))
under.show()
under.activateWindow()
shape = next(c for c in a.pill.contentItem().childItems() if c.property("goalWidth") is not None)
menu = a.pill.findChild(QObject, "menu")
a.pill.afterAnimating.connect(lambda: frames.append((time.monotonic(), shape.width())))


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.001)
    return until()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def click(x, y, button=1):
    xtest.fake_input(d, X.MotionNotify, x=int(x), y=int(y))
    d.sync()
    pump(0.15)
    for kind in (X.ButtonPress, X.ButtonRelease):
        xtest.fake_input(d, kind, button)
        d.sync()
        pump(0.05)


def focused():
    return d.get_input_focus().focus.id == int(under.winId())


def shot(name):
    if folder := os.environ.get("SOTTO_SHOTS"):
        a.pill.grabWindow().save(f"{folder}/{name}.png")


def item(text):
    """Where a line of the menu is on the screen."""
    def look(at):
        for c in at.childItems():
            if c.isVisible():
                if c.property("text") == text and c.width() > 60:
                    return c
                if got := look(c):
                    return got
    c = look(menu)
    p = c.mapToGlobal(c.width() / 2, c.height() / 2)
    return p.x(), p.y()


def processor():
    f = Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()
    return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")


middle, low = screen.width() // 2, screen.height() - 16
pump(3)
expect(focused(), "the app being used has the keyboard")
frames.clear()
begun = processor()
since = time.monotonic()
while time.monotonic() - since < 10:  # let Qt sleep by itself, as it does in real life
    a.qt.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents)
used = (processor() - begun) / (time.monotonic() - since) * 100
expect(used < 0.5 and len(frames) < 3, f"at rest: {used:.2f}% of one processor core, {len(frames)} frames drawn in 10 s")

frames.clear()
began = time.monotonic()
key("Control_R", True)
pump(0.35)
first, full = (next((round((t - began) * 1000) for t, w in frames if w >= least), 9999) for least in (50, shape.property("goalWidth") - 1))
expect(first < 80 and full < 200, f"the pill grows {first} ms after the key goes down, and is all there after {full} ms")
expect(a.engine.state == "recording" and not a.engine.live, "it says the microphone isn't on yet")
shot("starting")
expect(pump(2, lambda: a.engine.live), f"and then that it is, {round((time.monotonic() - began) * 1000)} ms after the key")
pump(1.5)
shot("live")
expect(focused(), "it doesn't take the keyboard")
key("Escape", True)
key("Escape", False)
key("Control_R", False)
expect(pump(1, lambda: a.engine.state == "notice" and a.engine.action == "Undo"), "Escape cancels, with a way back")
a.engine.dismiss()

frames.clear()
key("Control_R", True)
pump(0.03)
key("c", True)
key("c", False)
key("Control_R", False)
pump(0.5)
expect(a.engine.state == "idle" and shape.width() < 45, f"Ctrl+C isn't a dictation: it was {max(w for _, w in frames):.0f} wide for a moment")

n = len(clicks)
click(middle - 60, low)
click(middle + 60, low)
click(middle, low - 40)
expect(len(clicks) == n + 3, "clicks beside and above it reach the app below")
pump(0.5)

xtest.fake_input(d, X.MotionNotify, x=middle, y=low)
d.sync()
expect(pump(1, lambda: shape.width() > 200), "pointing at it shows how to use it")
pump(0.2)
shot("hover")
click(middle + shape.width() // 2 - 15, screen.height() - 27)
expect(pump(1, lambda: menu.property("on")), "with a button for the menu")
click(middle - 200, low - 100)
pump(0.5)
n = len(clicks)
click(middle, low, 3)
expect(pump(1, lambda: menu.property("on")) and len(clicks) == n, "a right click opens the menu")
pump(0.3)
shot("menu")
expect(focused(), "which doesn't take the keyboard either")
click(middle - 200, low - 100)
expect(pump(1, lambda: not menu.property("on")) and len(clicks) == n + 1, "a click elsewhere closes it, and still counts")
click(middle, low, 3)
pump(0.3)
key("Escape", True)
key("Escape", False)
expect(pump(1, lambda: not menu.property("on")), "so does Escape")
click(middle, low, 3)
pump(0.3)
click(*item("Microphone"))
pump(0.3)
click(*item("USB headset"))
expect(pump(1, lambda: a.config["mic"] == "usb") and pump(1, lambda: not menu.property("on")), "it can change the microphone")
a.config.set("mic", "")
pasted = []
a.engine._paste = lambda words, target, waited=0: pasted.append(words)
click(middle, low, 3)
pump(0.3)
click(*item("Paste the last one again"))
expect(pump(1, lambda: pasted == ["Can you send me the draft by Thursday?"]) and focused(), "it can paste the last dictation again")
click(middle, low, 3)
pump(0.3)
click(*item("Hide for an hour"))
pump(0.5)
expect(not a.engine.idlePill and a.engine.hiddenUntil != "", f"it can hide, until {a.engine.hiddenUntil}")
a.engine._dismiss()
pump(0.5)
n = len(clicks)
click(middle, low)
expect(len(clicks) == n + 1 and shape.opacity() == 0, "and then there's nothing in the way at all")
key("Control_R", True)
pump(0.3)
expect(shape.opacity() == 1, "except while dictating")
key("Escape", True)
key("Escape", False)
key("Control_R", False)
a.engine.unhide()
pump(0.5)

# Out of sight with a key, and back
shots = Path(os.environ.get("SOTTO_SHOTS", tmp))
moved = []


def film(seconds, name):
    """Notes where it is, many times a second, and keeps the pictures."""
    moved.clear()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        pump(0.012)
        moved.append((time.monotonic(), shape.property("fall"), a.pill.grabWindow()))
    for i, (_, _, image) in enumerate(moved):
        image.save(str(shots / f"{name}-{i:03}.png"))


def tap(letter):
    key(letter, True)
    pump(0.03)
    key(letter, False)


xtest.fake_input(d, X.MotionNotify, x=20, y=20)
d.sync()
pump(0.6)
key("Control_R", True)
pump(0.25)
tap("h")
film(0.45, "away")
key("Control_R", False)
falls = [m[1] for m in moved]
expect(min(falls) < -2 and falls[-1] >= shape.property("below") - 1 and shape.opacity() == 0, f"the key and H: it ducks ({min(falls):.0f}) and drops out of sight ({falls[-1]:.0f})")
expect(pump(1, lambda: "Tap" in a.engine.detail) and not a.config["idle_pill"], f"and it says once how to get it back: {a.engine.detail}")
a.engine._dismiss()
pump(0.4)
n = len(clicks)
click(middle, low)
expect(len(clicks) == n + 1, "nothing is in the way where it was")
xtest.fake_input(d, X.MotionNotify, x=20, y=20)  # and not on it when it comes back
d.sync()
key("Control_R", True)
film(0.5, "dictate")
expect(shape.opacity() == 1 and abs(shape.property("fall")) < 1 and moved[0][1] > 20 and min(m[1] for m in moved) < -1, "for a dictation it springs up")
early = next(m[0] for m in moved if m[1] < 3) - moved[0][0]
expect(early < 0.2, f"and is in place after {early * 1000:.0f} ms")
key("Escape", True)
key("Escape", False)
key("Control_R", False)
a.engine._dismiss()
pump(0.9)
expect(shape.opacity() == 0 and not a.config["idle_pill"], "and is gone again afterwards")
key("Control_R", True)
pump(0.06)
key("Control_R", False)
film(0.9, "back")
expect(a.config["idle_pill"] and pump(1, lambda: abs(shape.opacity() - 0.72) < 0.01 and shape.height() == 8 and shape.property("fall") == 0), "one tap on the key, and it stays")
for wait in (0.1, 0.05):  # away, and back at once
    key("Control_R", True)
    pump(0.25)
    tap("h")
    pump(wait)
    key("Control_R", False)
    pump(0.05)
expect(pump(1.5, lambda: a.config["idle_pill"] and shape.property("fall") == 0 and shape.property("pull") == 1 and shape.opacity() > 0.7), "changing one's mind halfway is fine")
a.qml.singletonInstance("Sotto", "Theme").setProperty("still", True)
frames.clear()
key("Control_R", True)
pump(0.2)
expect({round(w) for _, w in frames} <= {41, 77} and shape.width() == 77, "for someone who wants less movement, it changes without growing")
key("Escape", True)
key("Escape", False)
key("Control_R", False)
print(f"{len(failures)} failures" if failures else "all good", flush=True)
a.engine.shutdown()
sys.stdout.flush()
os._exit(bool(failures))
