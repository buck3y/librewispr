"""Ways to lose a dictation, tried for real on a hidden Linux display: nested.sh python losses.py MODELS_FOLDER"""
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

here = Path(__file__).resolve().parent
SOTTO = os.environ.get("SOTTO_TEST_APP") or Path(sys.executable).parent / "sotto"  # a packaged app can be tested too
tmp = Path(tempfile.mkdtemp(prefix="sotto-losses-"))
env = {**os.environ, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1"}
pcm = (here.parent / "data/speech.wav").read_bytes()[44:]
(tmp / "speech.pcm").write_bytes(pcm)
(tmp / "quiet.pcm").write_bytes(b"")
(tmp / "dies.py").write_text(f"import sys,time\nd=open({str(tmp / 'speech.pcm')!r},'rb').read()\n"
                             "for i in range(0,len(d)*4//5,640):\n sys.stdout.buffer.write(d[i:i+640]); sys.stdout.buffer.flush(); time.sleep(.02)\n")
MIC = f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"
(tmp / "sotto").mkdir()
box = tmp / "box.txt"
d = display.Display()
failures = []


def start(mic):
    (tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "builtin", "stt_local": "parakeet-small", "mic_command": mic}))
    p = subprocess.Popen([SOTTO, "run", "--hidden"], env=env, stderr=open(tmp / "log", "a"))
    time.sleep(2.5)
    return p


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def wait(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.03)
    return cond()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def rows():
    with sqlite3.connect(tmp / "sotto/sotto.db") as c:
        return c.execute("SELECT text, failed, audio, speech_s FROM history ORDER BY id").fetchall()


def spools():
    return list((tmp / "sotto/untranscribed").glob("live-*"))


box.write_text("")
text = subprocess.Popen([sys.executable, here / "textbox.py", box], env=env)
app = start(MIC)

key("Control_R", True)
time.sleep(2.5)
key("F8", True)  # a slip of the finger, well into the sentence
key("F8", False)
time.sleep(3)
expect(len(spools()) == 1 and spools()[0].stat().st_size > 100_000, "the sound is on disk while recording")
key("Control_R", False)
expect(wait(lambda: "report" in box.read_text(), 12) and "day" in box.read_text(), f"a stray key doesn't cancel: {box.read_text()!r}")
expect(wait(lambda: not spools(), 2), "and the copy on disk is gone")

n = len(box.read_text())
subprocess.run([SOTTO, "paste"], env=env)
expect(wait(lambda: box.read_text().count("report") == 2, 4), "`librewispr paste` types it again")
before = box.read_text()
subprocess.run([SOTTO, "type"], env=env)
expect(wait(lambda: box.read_text() == before + before[len(before) // 2:], 12), f"`librewispr type` does it key by key: {box.read_text()[len(before):]!r}")
subprocess.run([SOTTO, "type"], env=env)
time.sleep(0.6)
key("Escape", True)
key("Escape", False)
time.sleep(1.2)
stopped = len(box.read_text())
time.sleep(0.6)
expect(len(before) * 1.5 < stopped < len(before) * 2 and len(box.read_text()) == stopped, "and Escape stops that")
from sotto.desktop.x11 import type_out  # noqa: E402

box.write_text("")
box.write_text("")
app_text = before.strip()
subprocess.run([SOTTO, "type"], env=env)
time.sleep(0.7)
key("Control_R", True)  # talking goes first
time.sleep(5.6)
key("Control_R", False)
expect(wait(lambda: "report" in box.read_text()[20:], 8), f"the dictation key stops it, and listens: {box.read_text()!r}")
time.sleep(2)  # until all of it has arrived
odd = "AbC {x: [1, 2]} ~/a_b-c.txt \"q\" 100% #2 & | \\ @home caf\u00e9 \u20ac5 na\u00efve \u65e5\u672c\n\tdone;"
expect(type_out(odd) and wait(lambda: box.read_text().endswith(odd), 3), f"every sign comes out, also those the keyboard doesn't have: {box.read_text()[-len(odd):]!r}")
many = "".join(map(chr, [*range(0x430, 0x450), *range(0x3b1, 0x3c9), *range(0x105, 0x11f)]))  # more letters than there are keys to borrow
expect(type_out(many) and wait(lambda: box.read_text().endswith(many), 6), f"also very many of them: {box.read_text()[-len(many):]!r}")

def copied(words):
    """Another app that holds what the user copied."""
    p = subprocess.Popen(["xclip", "-selection", "clipboard", "-quiet"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    p.stdin.write(words)
    p.stdin.close()
    time.sleep(0.5)
    return p


time.sleep(8)  # until the clipboard is as it was
other = copied(b"KEPT")
for time_ in ("first", "second"):  # by then the clipboard is LibreWispr's own copy
    n = len(box.read_text())
    key("Control_R", True)
    time.sleep(4.6)
    key("Control_R", False)
    expect(wait(lambda: len(box.read_text()) > n + 15, 8) and wait(lambda: subprocess.run(["xclip", "-selection", "clipboard", "-o"], capture_output=True).stdout == b"KEPT", 10),
           f"what was copied before is back on the clipboard afterwards, the {time_} time")
other.kill()
other = copied(b"STUCK")
other.send_signal(signal.SIGSTOP)  # an app that hangs can't hand over what was copied in it
n = len(box.read_text())
key("Control_R", True)
time.sleep(4.6)
key("Control_R", False)
begun = time.monotonic()
expect(wait(lambda: len(box.read_text()) > n + 15, 12), f"an app that hangs doesn't hold it up: {time.monotonic() - begun:.1f} s")
other.kill()

if shutil.which("xterm"):  # it pastes what is highlighted rather than what was copied
    lit = subprocess.Popen(["xclip", "-selection", "primary", "-quiet"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    lit.stdin.write(b"HIGHLIGHTED")
    lit.stdin.close()
    got = tmp / "xterm.txt"
    terminal = subprocess.Popen(["xterm", "-e", sys.executable, here / "ttybox.py", got], env=env)
    time.sleep(2.5)
    subprocess.run([SOTTO, "paste"], env=env)
    expect(wait(lambda: got.exists() and "report" in got.read_text(), 4) and "HIGHLIGHTED" not in got.read_text(), f"xterm gets the words, not what was highlighted: {got.exists() and got.read_text()!r}")
    terminal.kill()
    lit.kill()
    time.sleep(1)

key("Control_R", True)
time.sleep(4)
app.send_signal(signal.SIGKILL)
app.wait()
key("Control_R", False)
app = start(MIC)
last = rows()[-1]
expect("stopped" in last[1] and last[3] > 2.5 and Path(last[2]).exists(), f"after a crash it's in the history: {last[1]!r}, {last[3]:.1f} s")
app.terminate()
app.wait()

app = start(f"{sys.executable} {tmp / 'dies.py'}")
before = box.read_text()
key("Control_R", True)
time.sleep(6)
key("Control_R", False)
expect(wait(lambda: len(box.read_text()) > len(before) + 15, 10), f"a microphone that drops out keeps what it heard: {box.read_text()[len(before):]!r}")
app.terminate()
app.wait()

app = start(f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'quiet.pcm'}")
key("Control_R", True)
time.sleep(7.5)
subprocess.run(["import", "-window", "root", os.environ.get("SOTTO_SHOTS", str(tmp)) + "/quiet.png"])
key("Control_R", False)
time.sleep(1.5)
expect("quiet" in (tmp / "log").read_text(), "silence brings up a warning")
app.terminate()
app.wait()
text.terminate()
print(f"{len(failures)} failures" if failures else "all good")
sys.exit(bool(failures))
