"""The pill in a terminal, for real: the app, a recorded voice, and the real Claude Code in Ghostty. nested.sh python mark.py MODELS_FOLDER OUT [COLUMNS]
TEXT=1: as in a terminal without pictures. LINE='command': with a status line of the user's own.
Writes what is on the screen ten times a second. Claude Code gets a home of its own and a stand-in for the model, so it needs no login and never sees your settings."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

here = Path(__file__).resolve().parent
sotto, claude, d = Path(sys.executable).parent / "sotto", shutil.which("claude"), display.Display()
out, columns = Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "130"
out.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp(prefix="sotto-mark-"))
for f in ("api", ".claude", "sotto", "librewispr"):
    (tmp / f).mkdir()
speech = here.parent / "data/speech.wav"
(tmp / "speech.pcm").write_bytes(speech.read_bytes()[44:])
seconds = speech.stat().st_size / 32000
config = json.dumps({"setup_done": True, "sound": "off", "sounds": False, "cleanup": False, "stt_source": "builtin", "stt_local": "parakeet-small", "hotkey": "Control_R", "idle_pill": False,
                     "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"})
for f in ("sotto", "librewispr"):
    (tmp / f / "config.json").write_text(config)
key_ = "sk-ant-not-a-real-key-only-for-a-model-that-is-never-asked"
settings = {"permissions": {"defaultMode": "default"}, **({"statusLine": {"type": "command", "command": os.environ["LINE"]}} if os.environ.get("LINE") else {})}
(tmp / ".claude/settings.json").write_text(json.dumps(settings))
(tmp / ".claude/.claude.json").write_text(json.dumps({"hasCompletedOnboarding": True, "theme": "dark", "customApiKeyResponses": {"approved": [key_[-20:]], "rejected": []},
                                                      "projects": {str(tmp / "api"): {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True}}}))
shared = {"PATH": f"/usr/bin:/bin:{Path(claude).parent}", "HOME": str(tmp), "DISPLAY": os.environ["DISPLAY"], "LANG": "C.UTF-8", "TMPDIR": tempfile.gettempdir(), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent",
          **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "CLAUDE_CONFIG_DIR": str(tmp / ".claude")}
app = subprocess.Popen([sotto, "run", "--hidden"], env={**shared, "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1"}, stderr=open(tmp / "log", "w"))
env = {**shared, "ANTHROPIC_BASE_URL": "http://127.0.0.1:9", "ANTHROPIC_API_KEY": key_, "DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "LIBGL_ALWAYS_SOFTWARE": "1"}


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def shoot(n):
    subprocess.run(["import", "-window", "root", str(out / f"{n}.png")])


terminal = None
try:
    time.sleep(3)
    print(subprocess.run([sotto, "connect", "claude", "--yes"], env=shared, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout[-600:])
    mark = tmp / ".claude/skills/sotto/hooks"
    print(subprocess.run([claude, "plugin", "validate", str(mark.parent)], env=env, capture_output=True, text=True).stdout[-1200:], flush=True)
    terminal = subprocess.Popen(["ghostty", "--gtk-single-instance=false", f"--window-width={columns}", "--window-height=26", "--font-size=15", f"--working-directory={tmp / 'api'}", "-e", *(["env", "TERM_PROGRAM=other"] if os.environ.get("TEXT") else []), claude, "--debug-file", str(out / "debug.txt")],
                                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(8)
    for down in (True, False):  # the question that Claude Code asks at its first start
        key("Escape", down)
    time.sleep(2)
    shoot("ready")
    begun = time.monotonic()
    key("Control_R", True)
    held, n = True, 0
    while time.monotonic() - begun < seconds + 2.2:
        shoot(f"f{n:03}")
        n += 1
        if held and time.monotonic() - begun > seconds:
            key("Control_R", False)
            held = False
            print("released at frame", n, flush=True)
    time.sleep(1.5)
    shoot("after")
    app.terminate()
    app.wait(15)
    state = next(p for p in (tmp / "librewispr/state", tmp / "sotto/state") if p.parent.exists())  # tidying up is over too soon to be seen, so this says it
    state.write_text(f"{os.getpid()} tidying up\n\n")
    for i in range(14):
        shoot(f"t{i:03}")
    state.unlink()
    time.sleep(1.2)
    shoot("gone")
    print(n, "frames in", round(time.monotonic() - begun, 1), "s;", (tmp / "log").read_text()[-300:])
finally:
    if terminal:
        terminal.terminate()
    if app.poll() is None:
        app.terminate()
        app.wait(15)
    shutil.rmtree(tmp, ignore_errors=True)
