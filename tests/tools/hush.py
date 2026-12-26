"""Are the speakers really muted while somebody dictates, and on again afterwards? It mutes those of the computer it runs on, so on GNU/Linux only through quiet.sh.
python hush.py"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sotto import hush, playing, sounds  # noqa: E402
from sotto.system import LINUX, MAC  # noqa: E402

if LINUX and not os.environ.get("SOTTO_QUIET"):
    sys.exit("only through quiet.sh")
failures, system, note = [], hush._System(), Path(tempfile.mkdtemp()) / "muted"


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def until(what, seconds=5):
    begun = time.monotonic()
    while not what() and time.monotonic() - begun < seconds:
        time.sleep(0.01)
    return what() and f"{(time.monotonic() - begun) * 1000:.0f} ms"


class NoCall(hush._System):
    def in_call(self):
        return False


player = None
if LINUX:
    sounds.play("start", "felt")
    time.sleep(0.15)
    expect(system.speakers() == "", "its own sound alone is no reason to mute anything")
    # by a shell that ends at once, or it would count as a part of this program
    player = int(subprocess.check_output(["sh", "-c", "paplay --raw --rate=16000 --channels=1 --format=s16le --client-name=Music /dev/zero >&2 & echo $!"]))
    time.sleep(1)
begun = time.monotonic()
speakers = system.speakers()
print(f"     speakers: {speakers!r}, {(time.monotonic() - begun) * 1000:.0f} ms")
begun = time.monotonic()
print(f"     does another program record? {playing.mic_in_use()}, {(time.monotonic() - begun) * 1000:.0f} ms", flush=True)
if MAC:
    import sounddevice as sd
    record = "import sounddevice as sd, time; s = sd.RawInputStream(channels=1, samplerate=16000); s.start(); time.sleep({}); s.stop()"
    ours = sd.RawInputStream(channels=1, samplerate=16000)
    ours.start()
    time.sleep(0.5)
    expect(not playing.mic_in_use(), "our own recording is no call")
    other = subprocess.Popen([sys.executable, "-c", record.format(6)])
    expect(until(playing.mic_in_use, 6), "and that of another program is one")
    other.kill()
    expect(until(lambda: not playing.mic_in_use(), 6), "until it ends")
    ours.stop()
if not speakers:
    print("this computer has no speakers that can be muted")
    sys.exit(1 if LINUX else 3)
quiet = hush.Hush(NoCall(), note)
for n in range(3):
    quiet.begin(n)
    took = until(lambda: not system.speakers())
    expect(took, f"muted after {took}")
    quiet.end(n)
    took = until(lambda: system.speakers() == speakers)
    expect(took, f"on again after {took}")
expect(not note.exists(), "and nothing is left to undo")
note.write_text(speakers, encoding="utf-8")
system.mute(speakers, True)
again = hush.Hush(NoCall(), note)
expect(until(lambda: system.speakers() == speakers), "after a crash, the next start switches them on again")
try:
    system.mute("nothing like that", True)
    expect(False, "speakers that aren't there are reported")
except OSError:
    expect(True, "speakers that aren't there are reported")
if player:
    os.kill(player, 15)
sys.exit(bool(failures))
