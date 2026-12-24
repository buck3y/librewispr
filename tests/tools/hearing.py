"""Is the captured app heard, and only that one? Two windows play a tone each; LibreWispr listens to the first, which starts later.

On Linux through quiet.sh, so that nothing real is touched. On CI it runs on all three systems, with a made-up sound card."""
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sotto import playing  # noqa: E402
from sotto.desktop import Desktop  # noqa: E402

here = Path(__file__).resolve().parent
app = QApplication(sys.argv)
print("permission:", playing.permission() or "none needed", "| microphone in use:", playing.mic_in_use(), flush=True)


class ByTheSystem:
    """A program that macOS itself starts. Everything started from here counts as one and the same app there."""
    stdout = None

    def __init__(self, *command):
        subprocess.run(["launchctl", "submit", "-l", "sotto.test.tone", "--", *command], check=True)

    def kill(self):
        subprocess.run(["launchctl", "remove", "sotto.test.tone"])


def another_app(tone):
    path = str(Path(tempfile.mkdtemp()) / "tone.wav")
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(48000)
        f.writeframes((np.sin(2 * np.pi * tone * np.arange(48000 * 90) / 48000) * 9830).astype("<i2").tobytes())
    return ByTheSystem("/usr/bin/afplay", path)


def player(tone, wait, title):
    return subprocess.Popen([sys.executable, here / "player.py", str(tone), str(wait), title], stdout=subprocess.PIPE, text=True)


if sys.platform == "win32":  # both players are children of this program, so somebody else has to be the one that's left out
    playing.windows._us = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]).pid
other, mine = another_app(1500) if sys.platform == "darwin" else player(1500, 0, "Somebody else's music"), player(440, 9, "The lecture")
if other.stdout and other.stdout.readline().strip() != "playing":
    print("NOT PROVEN: there are no speakers on this machine")
    mine.kill()
    sys.exit(3)
end = time.monotonic() + 15
window = None
while time.monotonic() < end and not window:
    app.processEvents()
    window = next((w for w in Desktop().windows() if w["pid"] == mine.pid or "lecture" in w["title"].lower()), None)
    time.sleep(0.2)
print("window:", window, flush=True)
heard, source = [], playing.Mixed()
p = playing.Playing(mine.pid, (window or {}).get("app", ""), (window or {}).get("id", 0))
source.hear_computer(p)
begun = time.monotonic()
while time.monotonic() - begun < 15:
    heard.append(source.read())
source.stop()
if sys.platform == "win32":  # each way by itself. The last one is for older versions, which can't tell apps apart
    win = playing.windows
    win._ole.CoInitializeEx(None, 0)
    for name, client in (("all but another program", lambda: win._process_client(win._us, True)), ("all but the lecture", lambda: win._process_client(mine.pid, True)),
                         ("all but the system", lambda: win._process_client(4, True)), ("only the music", lambda: win._process_client(other.pid, False)), ("speakers", win._speaker_client)):
        got, until = [], time.monotonic() + 3
        try:
            win._record(client(), got.append, lambda: time.monotonic() < until)
        except OSError as e:
            print(f"{name}: {e}")
        x = np.frombuffer(b"".join(got), "<i2").astype(float)
        print(f"{name}: {len(x) / playing.RATE:.1f} s, loudest {np.abs(x).max(initial=0):.0f}", flush=True)
other.kill()
mine.kill()


def tones(a, b):
    x = np.frombuffer(b"".join(heard[int(a * 50):int(b * 50)]), "<i2").astype(float)
    m, f = np.abs(np.fft.rfft(x)) / len(x), np.fft.rfftfreq(len(x), 1 / playing.RATE)
    return tuple(round(float(m[(f > t - 9) & (f < t + 9)].max()), 1) for t in (440, 1500))


profile = [tones(t, t + 1) for t in range(1, 14)]
print("440 Hz and 1500 Hz, second by second:", profile, flush=True)
print("alone:", p.alone, "| trouble:", getattr(p, "trouble", "") or "none", "| recorded:", getattr(p, "ways", ""), flush=True)
if not any(max(t) > 20 for t in profile):
    print("NOT PROVEN: nothing was heard at all")
    sys.exit(3)
first, last = profile[1:4], profile[-3:]
ok = all(b > 100 and a < b / 20 for a, b in first) and all(a > 100 and b < a / 50 for a, b in last) and p.alone  # a busy machine stutters, which adds a trace of everything
print("ok   everything until the app itself is heard, then only the app" if ok else "FAIL the wrong sound", flush=True)
sys.exit(not ok)
