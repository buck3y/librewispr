"""Is what another program copied still there after a dictation? A picture, files and text, copied and read back by programs of the system itself.
python clipboard.py: on Windows and macOS as it is, on Linux on a display of its own (xclip)."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
tmp = Path(tempfile.mkdtemp(prefix="sotto-clip-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
os.environ.update({"APPDATA": str(tmp), "LOCALAPPDATA": str(tmp)} if sys.platform == "win32" else {})
from PySide6.QtGui import QImage, QLinearGradient, QPainter  # noqa: E402
from PySide6.QtWidgets import QPlainTextEdit  # noqa: E402

import boards  # noqa: E402
from boards import copy_files, copy_picture, read_files, read_picture  # noqa: E402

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


boards.pump = pump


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
offered = boards.forms()
dictate("some words")
expect(offered <= boards.forms(), f"in all the forms that it had: {sorted(offered)}, now {sorted(boards.forms())}")
after = read_picture(tmp / "after.png")
print("     kinds:", a.qt.clipboard().mimeData().formats())
same = not after.isNull() and after.size() == before.size() and all(abs(getattr(after.pixelColor(x, y), c)() - getattr(before.pixelColor(x, y), c)()) < 4 for x, y in ((5, 5), (600, 400), (1190, 790)) for c in ("red", "green", "blue"))
expect(same, f"and is there after a dictation: {after.width()} x {after.height()}")

def explain():
    """On a Mac this failed only after all other tests had run there: what is on the clipboard, who changes it, and what still runs?"""
    if sys.platform == "darwin":
        serial = lambda: boards.javascript("board.changeCount")  # noqa: E731
        first = serial(), sorted(boards.every_form())
        pump(2)
        print("     on the clipboard:", first, "and two seconds later:", (serial(), sorted(boards.every_form())))
        print("     still running:", *[line[:150] for line in boards.run("ps", "-axo", "pid,etime,command").decode(errors="replace").splitlines()
                                       if any(n in line.lower() for n in ("python", "sotto", "librewispr", "osascript", "llama"))], sep="\n       ")
        for n in range(3):
            copy_files(tmp / "one.png")
            print(f"     once more: {read_files().strip()!r} {serial()} {sorted(boards.every_form())}", flush=True)


copy_files(tmp / "one.png")
pump(0.5)
there = "one.png" in read_files()
expect(there, "a file is copied")
if not there:
    explain()
dictate("more words")
expect("one.png" in read_files(), f"and is there after a dictation: {read_files().strip()!r}")

a.qt.clipboard().setText("ORIGINAL")
pump(0.3)
dictate("the end")
expect(a.qt.clipboard().text() == "ORIGINAL", "text is there after a dictation")

if sys.platform == "darwin":
    from sotto.desktop.macos import TRANSIENT
    from sotto.engine import ClipboardText
    boards.copy_password("hunter2")
    before = boards.every_form()
    expect({"public.utf8-plain-text", "org.nspasteboard.ConcealedType"} <= before, f"a password is copied: {sorted(before)}")
    mine = ClipboardText("our own words")
    e = a.engine
    e._keep_clipboard(lambda: setattr(e, "_ours", mine))
    e._show(mine)
    during = boards.every_form()
    expect(TRANSIENT in during and "public.utf8-plain-text" in during, f"our own words are marked, so that clipboard histories leave them out: {sorted(during)}")
    expect(not mine.reads, "and looking at the marks doesn't fetch them")
    got = boards.run("pbpaste").decode()
    expect(got == "our own words" and mine.reads, f"another program gets the words when it asks: {got!r}")
    e._give_back(e._saved)
    e._saved = e._ours = None
    after = boards.every_form()
    expect(after == before and boards.run("pbpaste") == b"hunter2", f"what was copied is back as it was, with its own mark and without ours: {sorted(after)}")
    dictate("after the password")
    expect(boards.every_form() == before and boards.run("pbpaste") == b"hunter2", f"after a dictation too: {sorted(boards.every_form())}")
print(f"{len(failures)} failures" if failures else "all good", flush=True)
os._exit(bool(failures))
