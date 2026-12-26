"""Do words fit into a text that is there already, in a program of somebody else? TextEdit on macOS, Notepad on Windows. python around.py"""
import json
import os
import subprocess
import sys
import tempfile
import threading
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

    def box():
        app = AX.AXUIElementCreateApplication(e.desktop.focused()["pid"])
        return AX.AXUIElementCopyAttributeValue(app, "AXFocusedUIElement", None)[1]

    def text():
        return str(AX.AXUIElementCopyAttributeValue(box(), "AXValue", None)[1] or "")

    def fill(before, marked, after):
        AX.AXUIElementSetAttributeValue(box(), "AXValue", before + marked + after)
        at, long = (len(words.encode("utf-16-le")) // 2 for words in (before, marked))
        AX.AXUIElementSetAttributeValue(box(), "AXSelectedTextRange", AX.AXValueCreate(AX.kAXValueCFRangeType, (at, long)))
    doc = tmp / "doc.txt"
    doc.write_text("")
    subprocess.run(["open", "-a", "TextEdit", str(doc)], check=True)
else:
    import ctypes
    from sotto.desktop.windows import user32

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
    script = tmp / "box.ps1"
    script.write_text(r"""
Add-Type -AssemblyName PresentationFramework
$w = New-Object Windows.Window -Property @{ Title = 'Modern'; Width = 700; Height = 400; Topmost = $true }
$b = New-Object Windows.Controls.TextBox -Property @{ AcceptsReturn = $true; FontSize = 18 }
$w.Content = $b; $dir = $args[0]; $utf = New-Object Text.UTF8Encoding $false
$b.Add_TextChanged({ [IO.File]::WriteAllText("$dir\\out", $b.Text, $utf) })
$t = New-Object Windows.Threading.DispatcherTimer; $t.Interval = [TimeSpan]::FromMilliseconds(30)
$t.Add_Tick({ if (Test-Path "$dir\\in") { $n = [IO.File]::ReadAllText("$dir\\in", $utf); Remove-Item "$dir\\in"
  $p = $n.Split([char]1); $b.Text = $p[0] + $p[1] + $p[2]; $b.Select($p[0].Length, $p[1].Length) } })
$w.Add_ContentRendered({ $w.Activate(); $b.Focus(); $t.Start() }); [void]$w.ShowDialog()
""", encoding="utf-8")

    def modern_text():
        return (tmp / "out").read_text(encoding="utf-8").replace("\r\n", "\n")

    def modern_fill(before, marked, after):
        (tmp / "part").write_bytes(chr(1).join((before, marked, after)).replace("\n", "\r\n").encode())
        (tmp / "part").rename(tmp / "in")
        pump(3, lambda: not (tmp / "in").exists())


def look():
    """As LibreWispr does it, in a thread without a window. On Windows, two programs could otherwise wait for each other."""
    got = []
    t = threading.Thread(target=lambda: got.append(e.desktop.around()))
    t.start()
    t.join()
    return got[0] if got else "an error"


def begin(program):
    pump(4)
    if MAC:
        subprocess.run(["open", "-a", program], check=True)  # our own window has come to the front meanwhile
    pump(10, lambda: program.lower() in (e.desktop.focused() or {}).get("class", "").lower())
    front = (e.desktop.focused() or {}).get("class", "")
    expect(program.lower() in front.lower(), f"{program} is in front: {front!r}")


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


def go(name):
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
        found = look()
        expect(found and (found[0][-20:], found[1], found[2]) == (before[-20:], after, marked), f"around the cursor: {found!r}")
        dictate(words)
        expect(text().rstrip("\n") == then, f"{text()!r}")
    slowest, wrong = 0.0, 0
    for n in range(60):  # one after another, and right after the text has changed
        fill(f"Number {n}, ", "", " and more")
        begun = time.monotonic()
        wrong += look() != (f"Number {n}, ", " and more", "")
        slowest = max(slowest, time.monotonic() - begun)
    expect(slowest < 1 and wrong < 4, f"60 looks in a row: the slowest took {slowest * 1000:.0f} ms, {wrong} were out of date or without an answer")
    fill("The café — “good” 👍 is really nice.", "", "")
    pump(0.3)
    e._ended = e._caret = None
    shoot(name)
    dictate("And more.")
    expect(text().rstrip("\n").endswith("really nice. And more."), f"a second one behind it: {text()!r}")
    fill("", "", "")
    pump(0.3)
    e._ended = e._caret = None
    dictate("Can you ask kira about it.")
    fill("Can you ask ", "kira", " about it.")  # as after a double click
    pump(0.3)
    e._on_key("click", time.monotonic())
    expect(pump(3, lambda: a.retouch.begun), f"a word that was marked with the mouse is one of ours: {text()!r}")
    a.retouch.stop()


if MAC:
    begin("TextEdit")
    go("textedit")
else:
    subprocess.Popen(["notepad.exe"])
    begin("notepad")
    go("notepad")
    subprocess.Popen(["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(script), str(tmp)])
    text, fill, front = modern_text, modern_fill, e.desktop.focused
    e.desktop.focused = lambda: {**(front() or {}), "parts": False}  # this window belongs to PowerShell, but it's no terminal
    begin("powershell")
    go("modern")
print(f"     one look takes {sorted(times)[len(times) // 2] * 1000:.0f} ms, at most {max(times) * 1000:.0f}")
print(f"{len(failures)} failures" if failures else "all good", flush=True)
os._exit(bool(failures))
