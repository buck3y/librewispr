"""Do words fit into a text that is there already, in a program of somebody else? TextEdit on macOS, Notepad on Windows. python around.py"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
tmp = Path(tempfile.mkdtemp(prefix="sotto-around-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
from sotto import app, config  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
os.environ["SOTTO_DEBUG"] = "1"
from sotto.system import MAC  # noqa: E402

config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
(config.CONFIG_DIR / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server"}))
a, failures, times = app.App(sys.argv[:1], hidden=True), [], []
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


def shoot(name):
    if out := os.environ.get("SOTTO_SHOTS"):
        Path(out).mkdir(exist_ok=True)
        if MAC:
            subprocess.run(["screencapture", "-x", f"{out}/around-{name}.png"])
        else:
            a.qt.primaryScreen().grabWindow(0).save(f"{out}/around-{name}.png")


if MAC:
    import ApplicationServices as AX
    from sotto.desktop import macos

    def box():
        app = AX.AXUIElementCreateApplication(e.desktop.focused()["pid"])
        return AX.AXUIElementCopyAttributeValue(app, "AXFocusedUIElement", None)[1]

    def text():
        return str(AX.AXUIElementCopyAttributeValue(box(), "AXValue", None)[1] or "")

    def fill(before, marked, after):
        AX.AXUIElementSetAttributeValue(box(), "AXValue", before + marked + after)
        AX.AXUIElementSetAttributeValue(box(), "AXSelectedTextRange", AX.AXValueCreate(AX.kAXValueCFRangeType, (len(before), len(marked))))
    del macos
    doc = tmp / "doc.txt"
    doc.write_text("")
    subprocess.run(["open", "-a", "TextEdit", str(doc)], check=True)
    program = "TextEdit"
else:
    import ctypes
    from sotto.desktop.windows import _program, user32

    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
    user32.FindWindowExW.restype, user32.FindWindowExW.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]

    def box():
        top = user32.GetForegroundWindow()
        inside = user32.FindWindowExW(top, None, "NotepadTextBox", None) or top  # the one of Windows 11
        for box.kind in ("Edit", "RichEditD2DPT"):
            if found := user32.FindWindowExW(inside, None, box.kind, None):
                return found
        return None

    def text():
        n = user32.SendMessageW(box(), 0x000E, 0, None)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.SendMessageW(box(), 0x000D, n + 1, ctypes.addressof(buf))
        return buf.value.replace("\r\n", "\n")

    def fill(before, marked, after):
        whole = ctypes.create_unicode_buffer((before + marked + after).replace("\n", "\r\n"))
        user32.SendMessageW(box(), 0x000C, 0, ctypes.addressof(whole))

        def long(words):  # as Windows counts
            return len(words.replace("\n", "\r\n" if box.kind == "Edit" else "\r").encode("utf-16-le")) // 2
        user32.SendMessageW(box(), 0x00B1, long(before), long(before + marked))
    subprocess.Popen(["notepad.exe"])
    program = "notepad"
    del _program
pump(4)
pump(6, lambda: program.lower() in (e.desktop.focused() or {}).get("class", "").lower())
front = e.desktop.focused() or {}
if not MAC:
    print("     the text box:", box() and box.kind, "in", subprocess.run(["cmd", "/c", "ver"], capture_output=True, text=True).stdout.strip())
expect(program.lower() in front.get("class", "").lower(), f"{program} is in front: {front.get('class')!r}")


def dictate(words):
    s = e._new_session(e.desktop.focused())
    s.released = time.monotonic()
    e.pending.append(s)
    e._touched = 0.0
    e._look_around(s)
    begun = time.monotonic()
    pump(2, lambda: e._looking and not e._looking.is_alive())
    times.append(time.monotonic() - begun)
    e._on_done(s, {"raw": words, "text": words, "polished": False})
    pump(3, lambda: not e._pasting)
    pump(0.5)


for before, marked, after, words, then in (
        ("We should do this", "", " and then leave.", "Quickly.", "We should do this quickly and then leave."),
        ("First one. ", "", "Second one.", "New one.", "First one. New one. Second one."),
        ("Please ask ", "Kowalsky", " about it.", "Kowalski.", "Please ask Kowalski about it."),
        ("Dear Anna,\n\n", "", "\n\nBest", "The report is done.", "Dear Anna,\n\nThe report is done.\n\nBest"),
        ("", "", "", "Hello there.", "Hello there."),
        ("The café — “good” 👍 is ", "", "", "Really nice.", "The café — “good” 👍 is really nice.")):
    fill(before, marked, after)
    pump(0.3)
    e._ended = e._caret = None
    found = e.desktop.around()
    expect(found and (found[0][-20:], found[1], found[2]) == (before[-20:], after, marked), f"around the cursor: {found!r}")
    dictate(words)
    expect(text().rstrip("\n") == then, f"{text()!r}")
shoot(program)
dictate("And more.")
expect(text().rstrip("\n").endswith("really nice. And more."), f"a second one behind it: {text()!r}")
print(f"     one look takes {sorted(times)[len(times) // 2] * 1000:.0f} ms, at most {max(times) * 1000:.0f}")
print(f"{len(failures)} failures" if failures else "all good", flush=True)
os._exit(bool(failures))
