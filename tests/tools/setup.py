"""From nothing to the first sentence, as somebody without the desktop app does it: nested.sh python setup.py MODELS_FOLDER RELEASE_FOLDER

RELEASE_FOLDER holds sotto-engine-….tar.gz, as packaging/engine.sh makes it. The command installs it, starts it, and goes through `sotto setup` in a terminal, with
Enter as the answer to nearly everything. The models are linked in rather than downloaded."""
import hashlib
import json
import os
import pty
import re
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if not os.environ.get("SOTTO_TEST_BUS"):  # a message bus of its own, or the notifications would come up on the real desktop
    os.execvpe("dbus-run-session", ["dbus-run-session", f"--config-file={Path(__file__).resolve().parent / 'bus.conf'}", "--", sys.executable, *sys.argv], {**os.environ, "SOTTO_TEST_BUS": "1"})
here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-setup-"))
CLI = os.environ.get("SOTTO_TEST_CLI", str(Path(sys.executable).parent / "sotto")).split()
release = tmp / "release"
release.mkdir()
file = next(Path(sys.argv[2]).glob("sotto-engine-*.tar.gz")).resolve()
(release / file.name).symlink_to(file)
(release / "SHA256SUMS.txt").write_text(f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n")
(tmp / "bin").mkdir()
(tmp / "bin/pi").write_text("#!/bin/sh\necho 9.9.9\n")
(tmp / "bin/pi").chmod(0o755)
(tmp / "speech.pcm").write_bytes((here.parent / "data/speech.wav").read_bytes()[44:])
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({"sound": "off", "stt_local": "parakeet-small", "cleanup": True, "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"}))
env = {"HOME": str(tmp), "TMPDIR": str(tmp), "PATH": f"{tmp / 'bin'}:/usr/bin:/bin", "LANG": "C.UTF-8", "TERM": "xterm", "DISPLAY": os.environ["DISPLAY"], "SOTTO_MODELS": os.path.abspath(sys.argv[1]),
       "SOTTO_FROM": release.as_uri(), "DBUS_SESSION_BUS_ADDRESS": os.environ["DBUS_SESSION_BUS_ADDRESS"], **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_HOME": str(tmp / "home")}
failures = []


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def talk(args, answers, seconds=150):
    """Run it in a terminal, and answer when it says something that is in `answers`."""
    pid, fd = pty.fork()
    if not pid:
        os.execvpe(CLI[0], [*CLI, *args], env)
    said, seen, end = "", 0, time.monotonic() + seconds
    while time.monotonic() < end:
        if select.select([fd], [], [], 0.2)[0]:
            try:
                said += os.read(fd, 65536).decode("utf-8", "replace")
            except OSError:
                break
        for ask, answer, wait in answers:
            if m := re.compile(ask).search(said, seen):
                seen = m.end()
                time.sleep(wait)
                os.write(fd, answer.encode() + b"\n")
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), said


def sotto(*args):
    return subprocess.run([*CLI, *args], env=env, capture_output=True, text=True, timeout=90)


expect("sotto setup" in sotto("listen").stderr, "before that, a command says what to do")
begun = time.monotonic()
code, said = talk(["setup"], [(r"Press Enter to begin", "", 0), (r"You can do without one\.(?:.|\n)*?None for now(?:.|\n)*?keep it:", "3", 0), (r"Press Enter when you're done", "", 6), (r"(?:Number|Enter to keep it)[^\n]*:", "", 0),
                              (r"Change \d+ files\?[^\n]*\]", "y", 0)])
print("     " + "\n     ".join(line.rstrip() for line in re.sub(r"\r[^\n]", "\n", said.replace("\r\n", "\n")).splitlines() if line.strip())[-3500:])
expect(code == 0 and "That's all" in said, f"sotto setup goes through, in {time.monotonic() - begun:.0f} s")
expect("I can hear you" in said and "report" in said, "the microphone is tried, and a sentence")
expect((tmp / ".pi/agent/extensions/sotto/index.ts").exists() and (tmp / "sotto/connect/wake").exists(), "an agent is connected, and will start the engine")
who = sotto("--version").stdout
expect("Sotto engine" in who, f"what runs: {who.splitlines()[-1]!r}")
r = sotto("doctor")
print("     " + r.stdout.replace("\n", "\n     "))
expect(r.returncode == 0 or "Your shell" in r.stdout and r.stdout.count("FIX") == 1, "the doctor is happy")
expect("report" in sotto("history").stdout, "sotto history has it")
expect(sotto("words", "add", "Anoushka").stdout.strip() == "Anoushka" and sotto("config", "sound", "drop").returncode == 0 and "drop" in sotto("config", "sound").stdout, "words and settings can be changed")
expect(sotto("stop").returncode == 0, "it stops")
subprocess.run([tmp / "sotto/connect/sotto", "hook", "pi"], env=env, input=json.dumps({"hook_event_name": "SessionStart", "session_id": "1", "cwd": str(tmp)}), text=True)
end = time.monotonic() + 15
while time.monotonic() < end and "Sotto engine" not in sotto("--version").stdout:
    time.sleep(0.2)
expect("Sotto engine" in sotto("--version").stdout, "an agent that starts brings it back")
expect(sotto("uninstall").returncode == 0 and not (tmp / ".pi").exists() and not (tmp / "sotto/engine").exists() and (tmp / "sotto/index.db").exists(), "sotto uninstall puts everything back, and leaves what's yours")
print(f"{len(failures)} failures" if failures else "all good")
if failures and (tmp / "sotto/engine.log").exists():
    print((tmp / "sotto/engine.log").read_text()[-2000:])
sys.exit(bool(failures))
