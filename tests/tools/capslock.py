"""Caps Lock and Ctrl + Super as the dictation key on X11, with real key events: hundreds of quick presses, and how often something was wrong afterwards.
SOTTO_TEST_DISPLAY=64 tests/tools/nested.sh .venv/bin/python tests/tools/capslock.py [how many]
With all of the app, and dictations of a third of a second: tests/tools/quickly.py

The watcher alone, as fast as the keys can come. What counts: each press is told once, each release once, in this order, capitals are never on
afterwards, and letters that are typed in between come out small. Then with real capitals in between, with Shift."""
import random
import sys
import time
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from PySide6.QtWidgets import QApplication, QPlainTextEdit  # noqa: E402

from sotto.desktop import x11  # noqa: E402

MANY = int(sys.argv[1]) if len(sys.argv) > 1 else 300
random.seed(4)
qt = QApplication(sys.argv[:1])
d = display.Display()
box = QPlainTextEdit()
box.show()
failures, said = [], []


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        qt.processEvents()
        time.sleep(0.001)
    return bool(until())


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def tap(name, held=0.0):
    key(name, True)
    pump(held)
    key(name, False)


def capitals():
    """What the X server says, for the state that apps see, and for the light on the keyboard."""
    return bool(d.screen().root.query_pointer().mask & X.LockMask), bool(d.get_keyboard_control().led_mask & 1)


slowest = 0.0


def settled(what):
    """Does it come to that, within a second? On a busy computer it takes longer than on another, which is no mistake."""
    global slowest
    begun = time.monotonic()
    ok = pump(1, what)
    slowest = max(slowest, time.monotonic() - begun if ok else 0)
    return ok


def calm():
    """Until everything has been told and dealt with."""
    n = -1
    while n != len(said):
        n = len(said)
        pump(0.03)


def presses(keys, hold, between, letters=False):
    """How often anything was wrong after MANY quick presses."""
    wrong = {"told": 0, "capitals": 0, "letters": 0}
    typed, box_before = "", box.toPlainText()
    for i in range(MANY):
        del said[:]
        order = keys if i % 2 else keys[::-1]
        for k in order:
            key(k, True)
        pump(random.uniform(*hold))
        for k in random.sample(order, len(order)):
            key(k, False)
        if letters:
            c = random.choice("abcxyz")
            tap(c)
            typed += c
        pump(random.uniform(*between))
        if between[1] >= 0.02:  # slow enough to look after each
            wrong["told"] += not settled(lambda: [s for s in said if s != "other"] == ["down", "up"])
            wrong["capitals"] += not settled(lambda: not any(capitals()))
    if letters:
        pump(5, lambda: box.toPlainText() == box_before + typed)
        got = box.toPlainText()[len(box_before):]
        wrong["letters"] = sum(a != b for a, b in zip(got, typed)) + abs(len(got) - len(typed))
    return wrong


pump(1)
box.activateWindow()
box.setFocus()
pump(10, box.isActiveWindow)
expect(box.isActiveWindow(), "there is a window to type into")
tap("Caps_Lock")
pump(0.1)
expect(capitals() == (True, True), "without LibreWispr, Caps Lock is what it always is")
watcher = x11.KeyWatcher("Caps_Lock", lambda what, at: said.append(what))
watcher.start()
pump(0.3)
expect(capitals() == (False, False), "choosing it switches capitals off")

for hold, between, how in (((0.02, 0.08), (0.02, 0.06), "quick"), ((0.0, 0.004), (0.02, 0.03), "as short as they get")):
    begun = time.monotonic()
    wrong = presses(["Caps_Lock"], hold, between)
    expect(not any(wrong.values()), f"{MANY} presses, {how}, {(time.monotonic() - begun) / MANY * 1000:.0f} ms each: {wrong}")
wrong = presses(["Caps_Lock"], (0.02, 0.05), (0.02, 0.04), letters=True)
expect(wrong["letters"] == wrong["capitals"] == 0, f"{MANY} with a letter typed right after each: {wrong}")

del said[:]
for _ in range(MANY):  # no waiting at all: faster than anybody
    key("Caps_Lock", True)
    key("Caps_Lock", False)
calm()
expect(said == ["down", "up"] * MANY and capitals() == (False, False), f"{MANY} without a pause: {len(said)} of {2 * MANY} told, capitals {capitals()}")

wrong = 0
on = False
for i in range(MANY):
    del said[:]
    shift = random.random() < 0.5
    if shift:
        key("Shift_L", True)
        tap("Caps_Lock", random.uniform(0, 0.03))
        key("Shift_L", False)
        on = not on
    else:
        tap("Caps_Lock", random.uniform(0, 0.03))
    want = [] if shift else ["down", "up"]
    wrong += not settled(lambda: capitals() == (on, on) and [s for s in said if s in ("down", "up")] == want)
expect(not wrong, f"{MANY} mixed with Shift + Caps Lock, which is for capitals and nothing else: {wrong} wrong")
if on:
    key("Shift_L", True)
    tap("Caps_Lock")
    key("Shift_L", False)
    pump(0.1)

box.setPlainText("")
key("Shift_L", True)
tap("Caps_Lock")
key("Shift_L", False)
pump(0.1)
tap("a")
tap("Caps_Lock", 0.1)
pump(0.05)
tap("b")
key("Shift_L", True)
tap("Caps_Lock")
key("Shift_L", False)
pump(0.1)
tap("c")
pump(0.3)
expect(box.toPlainText() == "ABc", f"capitals that were chosen survive a dictation, and go when they are to: {box.toPlainText()!r}")

box.setPlainText("")
watcher.set_letters({"n": "notes"})
del said[:]
key("Caps_Lock", True)
pump(0.15)
tap("space", 0.03)
tap("n", 0.03)
tap("k", 0.03)
key("Caps_Lock", False)
pump(0.2)
expect(said == ["down", "space", "notes", "other", "up"] and box.toPlainText().lower() == "k", f"with other keys: {said}, and the app in front got {box.toPlainText()!r}")
expect(capitals() == (False, False), "and capitals are off")

watcher.set_hotkey("Control_Super")
pump(0.1)
for hold, between, how in (((0.02, 0.08), (0.02, 0.06), "quick"), ((0.0, 0.004), (0.02, 0.03), "as short as they get")):
    wrong = presses(["Control_L", "Super_L"], hold, between)
    expect(not any(wrong.values()), f"Ctrl + Super, {MANY} presses, {how}, in either order: {wrong}")
del said[:]
for _ in range(MANY):
    for k, down in (("Control_R", True), ("Super_L", True), ("Super_L", False), ("Control_R", False)):
        key(k, down)
calm()
expect(said == ["down", "up"] * MANY, f"{MANY} without a pause: {len(said)} of {2 * MANY} told")
del said[:]
tap("Control_L", 0.1)
tap("Super_L", 0.1)
key("Control_L", True)
tap("c")
key("Control_L", False)
pump(0.1)
expect("down" not in said, f"one of the two alone does nothing: {said}")
box.setPlainText("")
del said[:]
key("Control_L", True)
key("Super_L", True)
pump(0.15)
tap("space", 0.03)
tap("n", 0.03)
key("Super_L", False)
key("Control_L", False)
pump(0.2)
expect(said == ["down", "space", "notes", "up"] and box.toPlainText() == "", f"with Space and N: {said}, and the app in front got {box.toPlainText()!r}")
desktop = x11.Desktop()
for held in (["Control_L", "Super_L"], ["Super_L"]):  # LibreWispr presses Ctrl + V itself, perhaps just when the next dictation has begun
    del said[:]
    for k in held:
        key(k if len(held) == 1 else k.replace("Control_L", "Control_R"), True)
    pump(0.1)
    begun = list(said)
    watcher.ignore_for(0.25)
    desktop.paste({})
    pump(0.3)
    expect(said == begun == (["down"] if len(held) == 2 else []), f"our own Ctrl isn't taken for the user's while {' and '.join(held)} are held: {begun}, then {said}")
    for k in held:
        key(k if len(held) == 1 else k.replace("Control_L", "Control_R"), False)
    pump(0.1)
box.setPlainText("")
expect(not any(d.query_keymap()) and capitals() == (False, False), "no key is left down, and capitals are off")
watcher.set_hotkey("Control_R")
pump(0.1)
tap("Caps_Lock")
pump(0.1)
expect(capitals() == (True, True), "with another dictation key, Caps Lock is again what it always was")
tap("Caps_Lock")

watcher.set_letters({"h": "hide", "j": "fix", "n": "notes"})
watcher.set_ask("?")
wrong = []
for hot in (["Control_R"], ["Caps_Lock"], ["F9"], ["Control_L", "Super_L"]):
    watcher.set_hotkey(hot[0] if len(hot) == 1 else "Control_Super")
    for other, what in (("Escape", "escape"), ("space", "space"), ("j", "fix"), ("n", "notes"), ("h", "hide"), ("slash", "ask")):
        for first in (True, False):  # is the dictation key let go of first?
            watcher.capture_escape(True)
            pump(0.05)
            del said[:]
            box.setPlainText("")
            for k in hot:
                key(k, True)
            pump(0.35 if other == "slash" else 0.05)
            key(other, True)
            pump(0.03)
            for k in (*hot[::-1], other) if first else (other, *hot[::-1]):
                key(k, False)
                pump(0.02)
            watcher.capture_escape(False)
            told = settled(lambda: said == ["down", what, "up"])
            for c in ("a", "space", "h", "n", "j"):
                tap(c)
            if not told or not settled(lambda: box.toPlainText() == "a hnj"):
                wrong.append((hot, other, first, said[:3], box.toPlainText()))
expect(not wrong, f"the dictation key with Escape, Space, J, N, H or ?, let go of in either order, and afterwards these keys type again: {len(wrong)} of 48 wrong {wrong[:3]}")
watcher.stop()
print(f"     the longest it took until everything was as it should be: {slowest * 1000:.0f} ms", flush=True)
print(f"{len(failures)} failures" if failures else "all good", flush=True)
sys.exit(bool(failures))
