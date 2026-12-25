"""Do the words arrive in programs of others? On macOS: Apple's Terminal and TextEdit, with the usual keyboard layout and with Dvorak. python words.py
Our own windows prove nothing here: Qt hands a paste to itself, and takes shortcuts that Apple's menus don't."""
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
tmp = Path(tempfile.mkdtemp(prefix="sotto-words-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
import ApplicationServices as AX  # noqa: E402

from sotto import app, config  # noqa: E402
from sotto.desktop import macos  # noqa: E402

config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
(config.CONFIG_DIR / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server"}))
a, failures = app.App(sys.argv[:1], hidden=True), []
a.hub.poll.stop()
e = a.engine


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.005)
    return bool(until())


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def bring(name, *what):
    subprocess.run(["open", "-a", name, *map(str, what)], check=True)
    pump(4)
    subprocess.run(["open", "-a", name], check=True)
    pump(2, lambda: (e.desktop.focused() or {}).get("class") == name)
    expect((e.desktop.focused() or {}).get("class") == name, f"{name} is in front")


def shoot(name):
    if out := os.environ.get("SOTTO_SHOTS"):
        Path(out).mkdir(exist_ok=True)
        subprocess.run(["screencapture", "-x", f"{out}/words-{name}.png"])


def text():
    """What the box with the cursor in it says."""
    _, box = AX.AXUIElementCopyAttributeValue(AX.AXUIElementCreateSystemWide(), "AXFocusedUIElement", None)
    return str(AX.AXUIElementCopyAttributeValue(box, "AXValue", None)[1] or "") if box else ""


def dictate(words):
    s = e._new_session(e.desktop.focused())
    e._started = time.monotonic()
    e.pending.append(s)
    e._on_done(s, {"raw": words, "text": words, "polished": False})
    pump(3, lambda: not e._pasting)
    pump(0.8)


def layout(name):
    """Choose a keyboard layout. False if this Mac doesn't have it."""
    c, p = macos._load()[0], ctypes.c_void_p
    c.CFStringCreateWithCString.restype, c.CFStringCreateWithCString.argtypes = p, [p, ctypes.c_char_p, ctypes.c_uint32]
    c.CFDictionaryCreate.restype, c.CFDictionaryCreate.argtypes = p, [p, ctypes.POINTER(p), ctypes.POINTER(p), ctypes.c_long, p, p]
    c.TISCreateInputSourceList.restype, c.TISCreateInputSourceList.argtypes = p, [p, ctypes.c_ubyte]
    c.CFArrayGetCount.restype, c.CFArrayGetCount.argtypes = ctypes.c_long, [p]
    c.CFArrayGetValueAtIndex.restype, c.CFArrayGetValueAtIndex.argtypes = p, [p, ctypes.c_long]
    c.TISEnableInputSource.argtypes = c.TISSelectInputSource.argtypes = [p]
    key, value = p.in_dll(c, "kTISPropertyInputSourceID"), p(c.CFStringCreateWithCString(None, f"com.apple.keylayout.{name}".encode(), 0x08000100))
    found = c.TISCreateInputSourceList(c.CFDictionaryCreate(None, ctypes.byref(key), ctypes.byref(value), 1, ctypes.addressof(ctypes.c_char.in_dll(c, "kCFTypeDictionaryKeyCallBacks")), ctypes.addressof(ctypes.c_char.in_dll(c, "kCFTypeDictionaryValueCallBacks"))), 1)
    if not found or not c.CFArrayGetCount(found):
        return False
    source = c.CFArrayGetValueAtIndex(found, 0)
    ok = not c.TISEnableInputSource(source) and not c.TISSelectInputSource(source)
    pump(1)
    return ok


print("Command+V is key", macos.key_for("v"), "and Command+C is key", macos.key_for("c"), flush=True)
typed, script, doc = tmp / "typed", tmp / "cat.command", tmp / "doc.txt"
script.write_text(f"#!/bin/bash\nexec cat > {typed}\n")
script.chmod(0o755)
doc.write_text("")
bring("Terminal", script)
for n in range(3):
    dictate(f"Sentence number {n}.")
shoot("terminal")
e.desktop.press_enter()
pump(1)
expect(typed.read_text() == "Sentence number 0. Sentence number 1. Sentence number 2.\n", f"three dictations in Terminal: {typed.read_text()!r}")
bring("TextEdit", doc)
dictate("Words for TextEdit.")
shoot("textedit")
expect(text() == "Words for TextEdit.", f"a dictation in TextEdit: {text()!r}")
e.desktop.type_out(" Typed.")
pump(1)
expect(text() == "Words for TextEdit. Typed.", f"and typed out: {text()!r}")
if layout("Dvorak"):
    print("Dvorak: Command+V is key", macos.key_for("v"), flush=True)
    expect(macos.key_for("v") == 47, "on Dvorak, V is where the full stop is on a US keyboard")
    dictate("And with Dvorak.")
    shoot("dvorak")
    expect(text().endswith("And with Dvorak."), f"a dictation with Dvorak: {text()!r}")
    layout("US")
else:
    print("     this Mac can't change to Dvorak")
subprocess.run(["pkill", "-x", "cat"])
print(f"{len(failures)} failures" if failures else "all good", flush=True)
os._exit(bool(failures))
