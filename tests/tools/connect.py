"""What `librewispr connect` sets up, with the real app on a hidden display: nested.sh python connect.py MODELS_FOLDER   (Ghostty, or $SOTTO_TEST_TERMINAL)

A pretend agent says where it is through the hook, in a home of its own. The mark has to follow the dictation, and names have to come from that session
although the terminal in front only shows a program that runs elsewhere, as Herdr and tmux do."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

here = Path(__file__).resolve().parent
sotto = Path(sys.executable).parent / "sotto"
tmp = Path(tempfile.mkdtemp(prefix="sotto-connect-"))
home, repo = tmp / "home", tmp / "repo"
env = {**os.environ, "HOME": str(home), **{f"XDG_{v}_HOME": str(home / v.lower()) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1",
       "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}"}
(home / "config/sotto").mkdir(parents=True)
(tmp / "speech.pcm").write_bytes((here.parent / "data/code.wav").read_bytes()[44:])
seconds = (tmp / "speech.pcm").stat().st_size / 32000
(home / "config/sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "builtin", "stt_local": "parakeet-small",
                                                           "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"}))
repo.mkdir()
(repo / "engine.py").write_text("def read_selection():\n    pass\n")
subprocess.run(["git", "init", "-q", str(repo)], check=True)
(tmp / "claude").write_text('#!/bin/sh\n[ "$1" = --version ] && echo "2.1.200 (Claude Code)"\n')  # old enough to need the script behind the status line
(tmp / "claude").chmod(0o755)
d, failures = display.Display(), []


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def wait(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.02)
    return cond()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def run(*args, **more):
    return subprocess.run([str(a) for a in args], env=env, capture_output=True, text=True, **more)


expect(run(sotto, "connect", "claude", "--yes").returncode == 0, "librewispr connect")
settings = json.loads((home / ".claude/settings.json").read_text())


def mark():
    return subprocess.run(settings["statusLine"]["command"], shell=True, env=env, capture_output=True, text=True).stdout


expect(mark() == "", "no mark while LibreWispr isn't running")
app = subprocess.Popen([sotto, "run", "--hidden"], env=env, stderr=open(tmp / "log", "w"))
expect(wait(lambda: "▂▄▆▃▁" in mark(), 8), f"the mark appears: {mark()!r}")
hook = json.loads((home / ".claude/skills/sotto/hooks/hooks.json").read_text())["hooks"]["SessionStart"][0]["hooks"][0]
said = run(hook["command"], *hook["args"], input=json.dumps({"hook_event_name": "SessionStart", "session_id": "1", "cwd": str(repo)}))
expect((said.returncode, said.stdout, said.stderr) == (0, "", ""), "the hook is quiet")

box = tmp / "box.txt"
box.write_text("")
os.symlink(os.path.realpath(shutil.which("python3")), tmp / "herdr")  # shows what runs elsewhere, going by its name
term = subprocess.Popen([*shlex.split(os.environ.get("SOTTO_TEST_TERMINAL", "ghostty --gtk-single-instance=false -e")), "bash", "-c", f"cd / && exec {tmp / 'herdr'} {here / 'ttybox.py'} {box}"],
                        env=env, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
time.sleep(3)
key("Control_R", True)
expect(wait(lambda: "listening" in mark(), 2), f"it says listening while the key is down: {mark()!r}")
time.sleep(seconds)
seen, watching, files = set(), True, list(tmp.rglob("state"))


def watch():
    """What it says from now on. It can be over within a hundredth of a second, so asking the command each time would miss it."""
    while watching:
        for f in files:
            with suppress(OSError):
                seen.add(f.read_text(encoding="utf-8").partition("\n")[0].partition(" ")[2])
        time.sleep(0.001)


watcher = threading.Thread(target=watch, daemon=True)
watcher.start()
key("Control_R", False)
expect(wait(lambda: "tidying up" in seen, 3), f"it says tidying up afterwards: {seen}")
watching = False
expect(wait(lambda: "\033[2m" in mark(), 10), f"and then it is ready again: {mark()!r}")
back = run(sotto, "recap", cwd=repo).stdout.splitlines() or [""]
expect("engine.py" in back[-1] and "read_selection" in back[-1], f"names come from the session, and librewispr recap knows them: {back[-1]!r}")
term.terminate()
app.terminate()
app.wait(8)
expect(mark() == "", "no mark once LibreWispr has closed")
expect(run(sotto, "disconnect").returncode == 0 and not (home / ".claude").exists(), "librewispr disconnect leaves nothing")
print(f"{len(failures)} failures" if failures else "all good")
if failures:
    print("\n".join(line for line in (tmp / "log").read_text().splitlines() if "portal" not in line)[-1500:])
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(bool(failures))
