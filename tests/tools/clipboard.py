"""Is what another program copied still there after a dictation? A picture, files and text, copied and read back by programs of the system itself.
python clipboard.py: on Windows and macOS as it is, on Linux on a display of its own (xclip)."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
tmp = Path(tempfile.mkdtemp(prefix="sotto-clip-"))
WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
os.environ.update({"APPDATA": str(tmp), "LOCALAPPDATA": str(tmp)} if WINDOWS else {})
from PySide6.QtGui import QImage, QLinearGradient, QPainter  # noqa: E402
from PySide6.QtWidgets import QPlainTextEdit  # noqa: E402

from sotto import app, config  # noqa: E402

config.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
(config.CONFIG_DIR / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server"}))
a, failures = app.App(sys.argv[:1], hidden=True), []
a.hub.poll.stop()
box = QPlainTextEdit()
box.resize(600, 300)
box.show()
box.raise_()
box.activateWindow()


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.005)
    return bool(until())


def run(*command, **more):
    """Another program. What is on the clipboard may be ours to hand over, so go on meanwhile."""
    got = []
    t = threading.Thread(target=lambda: got.append(subprocess.run(command, capture_output=True, timeout=40, **more)))
    t.start()
    pump(40, lambda: not t.is_alive())
    if got and got[0].returncode:
        print("     ", command[0], got[0].stderr[-300:])
    return got[0].stdout if got else b""


def powershell(script):
    return run("powershell", "-NoProfile", "-STA", "-Command", "Add-Type -AssemblyName System.Windows.Forms, System.Drawing; " + script)


def copy_picture(f):
    if WINDOWS:
        powershell(f"[Windows.Forms.Clipboard]::SetImage([Drawing.Image]::FromFile('{f}'))")
    elif MAC:
        run("osascript", "-e", f'set the clipboard to (read (POSIX file "{f}") as «class PNGf»)')
    else:
        subprocess.run(["xclip", "-selection", "clipboard", "-t", "image/png", "-i", str(f)], check=True)


def read_picture(f):
    if WINDOWS:
        powershell(f"$i = [Windows.Forms.Clipboard]::GetImage(); if ($i) {{ $i.Save('{f}', [Drawing.Imaging.ImageFormat]::Png) }}")
    elif MAC:
        run("osascript", "-e", "set d to the clipboard as «class PNGf»", "-e", f'set f to open for access POSIX file "{f}" with write permission', "-e", "write d to f", "-e", "close access f")
    else:
        f.write_bytes(run("xclip", "-selection", "clipboard", "-t", "image/png", "-o"))
    return QImage(str(f))


def copy_files(f):
    if WINDOWS:
        powershell(f"$l = New-Object Collections.Specialized.StringCollection; [void]$l.Add('{f}'); [Windows.Forms.Clipboard]::SetFileDropList($l)")
    elif MAC:
        run("osascript", "-e", f'set the clipboard to POSIX file "{f}"')
    else:
        subprocess.run(["xclip", "-selection", "clipboard", "-t", "text/uri-list", "-i"], input=f.as_uri().encode(), check=True)


def read_files():
    if WINDOWS:
        return powershell("[Windows.Forms.Clipboard]::GetFileDropList()").decode(errors="replace")
    if MAC:
        return run("osascript", "-e", "POSIX path of (the clipboard as «class furl»)").decode(errors="replace")
    return run("xclip", "-selection", "clipboard", "-t", "text/uri-list", "-o").decode(errors="replace")


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def dictate(words):
    a.engine.paste_text(words)
    expect(pump(8, lambda: words in box.toPlainText()), f"the words arrive: {words}")
    pump(9, lambda: a.engine._ours is None)
    pump(0.3)


pump(2)
picture = QImage(1200, 800, QImage.Format.Format_RGB32)
p = QPainter(picture)
g = QLinearGradient(0, 0, 1200, 800)
g.setColorAt(0, "#c89a3c")
g.setColorAt(1, "#1c3d6e")
p.fillRect(picture.rect(), g)
p.end()
picture.save(str(tmp / "one.png"))

copy_picture(tmp / "one.png")
pump(0.5)
before = read_picture(tmp / "before.png")
expect(not before.isNull() and before.width() == 1200, f"a picture is copied: {before.width()} x {before.height()}")
print("     kinds:", a.qt.clipboard().mimeData().formats())
dictate("some words")
after = read_picture(tmp / "after.png")
print("     kinds:", a.qt.clipboard().mimeData().formats())
same = not after.isNull() and after.size() == before.size() and all(abs(getattr(after.pixelColor(x, y), c)() - getattr(before.pixelColor(x, y), c)()) < 4 for x, y in ((5, 5), (600, 400), (1190, 790)) for c in ("red", "green", "blue"))
expect(same, f"and is there after a dictation: {after.width()} x {after.height()}")

copy_files(tmp / "one.png")
pump(0.5)
expect("one.png" in read_files(), "a file is copied")
dictate("more words")
expect("one.png" in read_files(), f"and is there after a dictation: {read_files().strip()!r}")

a.qt.clipboard().setText("ORIGINAL")
pump(0.3)
dictate("the end")
expect(a.qt.clipboard().text() == "ORIGINAL", "text is there after a dictation")
print(f"{len(failures)} failures" if failures else "all good", flush=True)
os._exit(bool(failures))
