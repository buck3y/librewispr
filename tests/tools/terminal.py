"""Everything from the terminal, with the engine alone and no window: quiet.sh nested.sh python terminal.py MODELS_FOLDER

What the window can do, somebody without one has to be able to do as well: words, snippets, history, recordings, notes of a window, files, hand-off, sync with a
real server, and lending out the models. Everything has a home, a sound system and a message bus of its own."""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-terminal-"))
MODELS = os.path.abspath(sys.argv[1])
XDG = {f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")} | {"SOTTO_HOME": str(tmp / "home")}
os.environ.update(XDG, HOME=str(tmp), TMPDIR=str(tmp), SOTTO_MODELS=MODELS)
sys.path.insert(0, str(here.parent))
bin_ = Path(sys.executable).parent
env = {**{k: v for k, v in os.environ.items() if not k.startswith(("TMUX", "HERDR", "CLAUDE", "SSH_"))}, "TMUX_TMPDIR": str(tmp), "SOTTO_DEBUG": "1", "PATH": f"{bin_}:/usr/bin:/bin"}
ENGINE = os.environ.get("SOTTO_TEST_ENGINE", str(bin_ / "sotto-engine")).split()
CLI = os.environ.get("SOTTO_TEST_CLI", str(bin_ / "sotto")).split()
(tmp / "speech.pcm").write_bytes((here.parent / "data/code.wav").read_bytes()[44:])
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "builtin", "stt_local": "parakeet-small", "notes_write": False, "capture_folder": str(tmp / "notes"),
                                                   "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"}))
failures = []


def wait(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.05)
    return cond()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def sotto(*args, say=None, code=0, **more):
    r = subprocess.run([*CLI, *map(str, args)], env=env, cwd=tmp, capture_output=True, text=True, timeout=120, **({"input": say} if say is not None else {"stdin": subprocess.DEVNULL}), **more)
    if r.returncode != code:
        print(f"     sotto {' '.join(map(str, args))}: {r.returncode}\n     {r.stdout[-600:]}{r.stderr[-600:]}")
    return (r.stdout + r.stderr).strip()


def libraries(pid):
    return {line.split("/")[-1].strip() for line in Path(f"/proc/{pid}/maps").read_text().splitlines() if "/" in line}


engine = subprocess.Popen([*ENGINE, "--stay"], env=env, stderr=open(tmp / "log", "w"))
state = tmp / "sotto/state"
expect(wait(lambda: state.exists() and state.read_text().split("\n")[1], 20), "the engine runs")

# --- words, snippets, history ---------------------------------------------------------------------------------------
(tmp / "flow.csv").write_text("quen,Qwen\nmy address,1 Main Street\n")
expect("Added" in sotto("words", tmp / "flow.csv") and "Qwen: quen" in sotto("words") and "my address: 1 Main Street" in sotto("snippets"), "a list from another app: words and snippets")
expect("Saved" in sotto("words", "--save", "mine.csv") and "Qwen" in (tmp / "mine.csv").read_text(), "and yours as a file")
(tmp / "own").mkdir()
for n in range(3):
    (tmp / f"own/{n}.md").write_text("Talked to Anoushka about SilverBullet again. We met Priya Raman there, and Priya Raman agreed.\n")
expect("found" in sotto("words", "--learn", tmp / "own") and wait(lambda: "Anoushka" in sotto("words"), 5), "names from your own notes")
expect("SilverBullet" in sotto("words") and "Forgotten" in sotto("words", "--forget") and "Anoushka" not in sotto("words") and "Qwen" in sotto("words"), "and forgotten again, without the ones you added")
expect("recording" in sotto("config", "notes_write") or "notes_write" in sotto("config", "notes_write"), "settings")

# --- files and recordings -------------------------------------------------------------------------------------------
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(here.parent / "data/speech.wav"), "-c:a", "aac", str(tmp / "talk.m4a")], check=True)
said = sotto("transcribe", "talk.m4a", "--times")
expect(said.startswith("[0:00] ") and "report" in said, f"a file becomes text: {said!r}")
expect("recording" in sotto("recordings", "--add", "talk.m4a") and wait(lambda: "report" in sotto("recordings", "1"), 40), "or a recording")
expect("Renamed" in sotto("recordings", "1", "--rename", "Weekly call") and "Weekly call" in sotto("recordings"), "with a name")
expect("Saved" in sotto("recordings", "1", "--to", "call.md") and "report" in (tmp / "call.md").read_text(), "and as a file")
handed = sotto("handoff")
expect("Weekly call" in handed or "report" in Path(re.search(r"(/\S+\.md)", handed)[1]).read_text(), "it can be handed to an agent")
rpc = lambda name, **a: json.loads(sotto("mcp", say=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": a}}) + "\n"))["result"]["content"][0]["text"]
expect("Weekly call" in rpc("list_recordings") and "report" in rpc("read_recording", id=1), "agents can read it")
expect("Private" in sotto("recordings", "1", "--private", "on") and "Weekly call" not in rpc("list_recordings") and "no recording" in rpc("read_recording", id=1).lower(), "until it's private")
expect("private" in sotto("recordings", "1", code=1) and "no recording" in sotto("handoff", code=1), "and then no way leads around that")
expect("Weekly call  (private)" in sotto("recordings"), "but you still see that it's there")

# --- notes of a window ----------------------------------------------------------------------------------------------
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-stream_loop", "3", "-i", str(here.parent / "data/speech.wav"), str(tmp / "loop.wav")], check=True)
film = subprocess.Popen(["ffplay", "-loglevel", "quiet", "-window_title", "Biology, lecture 3", "-f", "lavfi", "-i", "color=c=white:s=640x360", "-an"], env=env)
voice = None
listed = lambda: sotto("capture", "--list")
expect(wait(lambda: "Biology, lecture 3" in listed(), 15), f"the windows there are: {listed()!r}")
expect("no window called" in sotto("capture", "nowhere", code=1), "one that isn't there")
out = sotto("capture", "biology", "--lecture")
expect("Taking notes of" in out and "Biology" in out, f"taking notes of a window by its name: {out!r}")
voice = subprocess.Popen(["paplay", str(tmp / "loop.wav")], env=env)
expect(wait(lambda: "taking notes" in state.read_text() or "recording" in state.read_text(), 6), f"the mark says so: {state.read_text().splitlines()[-1]!r}")
time.sleep(9)
expect("Stopped" in sotto("capture", "--stop"), "and ends")
expect(wait(lambda: next((tmp / "notes").glob("*.md"), None), 5), "its file is where it should be")
film.terminate()
voice.terminate()
time.sleep(2)

# --- the folder -------------------------------------------------------------------------------------------------------
home = tmp / "home"
expect(sotto("folder") == str(home) and "Nothing" not in sotto("folder", "check") and "Qwen: quen" in (home / "words.txt").read_text(), f"everything is in files too: {sotto('folder', 'check')}")
folders = sorted(f.name for f in (home / "recordings").iterdir())
expect(any("Weekly call" in f for f in folders) and all((home / "recordings" / f / "transcript.md").exists() for f in folders), f"the recordings as well: {folders}")
(home / "snippets/my link.md").write_text("https://example.com\n")
expect(wait(lambda: "my link: https://example.com" in sotto("snippets"), 5), "a snippet that is a file somebody made")
expect("private" in sotto("private", "today") and time.strftime("%Y-%m-%d") in sotto("private") and "isn't" in sotto("private", "today", "--off"), "a day can be kept from agents")
expect("SOTTO_HOME" in sotto("folder", "move", tmp / "moved", code=1), "SOTTO_HOME decides where it is")

# --- sync, with a real server ---------------------------------------------------------------------------------------
from syncing import Device, RealServer  # noqa: E402

from sotto.sync import ComeIn, read_link  # noqa: E402

server = RealServer(tmp / "server", SOTTO_URL="https://sync.example.com")
expect("Sync is off" in sotto("sync"), "sync is off to begin with")
phrase = sotto("sync", "setup", server.url, server.invite(), "--name", "Laptop", say="y\n")
expect("12." in phrase and "Sync is on" in phrase, "it's set up from the terminal, with a phrase to write down")
connect = subprocess.Popen([*CLI, "sync", "connect"], env=env, cwd=tmp, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
shown = ""
while "'" not in shown.partition("sync join")[2].partition("\n")[0]:
    line = connect.stdout.readline()
    if not line:
        break
    shown += line
link = re.search(r"sotto sync join '([^']+)'", shown)
expect(bool(link) and shown.count("█") + shown.count("▀") + shown.count("▄") > 100, "a QR code and a link for the other device")
number = []


def phone():
    d, to = Device(tmp, "Phone"), read_link(link[1])
    guest = ComeIn(d.sync, server.url, to["room"], "Phone", to["key"])
    while guest.stage != "done":
        guest.look()
        if guest.stage == "check":
            number.append(guest.number)
            guest.yes()
        time.sleep(0.3)
    d.sync.round()
    number.append(d.words())
    d.store.add_word("Priyanka")
    d.sync.round()
    d.sync.items.db.close()
    d.store.db.close()


t = threading.Thread(target=phone)
t.start()
connect.stdin.write("y\n")
connect.stdin.close()
rest = connect.stdout.read()
t.join(30)
expect(connect.wait(30) == 0 and "It's in" in rest and number and number[0][:3] in rest, f"both show the same number, and it's in: {rest.strip().splitlines()[-1:]}")
expect("Qwen" in number[-1], "your words are on the other device")
sotto("sync", "now")
expect(wait(lambda: "Priyanka" in sotto("words"), 10) and "Phone" in sotto("sync"), "and its words are here")
expect("Stopped" in sotto("sync", "stop"), "sync can be stopped")
server.stop()

# --- lending out the models -----------------------------------------------------------------------------------------
serve = subprocess.Popen([*CLI, "serve", "--port", "18645"], env=env, cwd=tmp, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
from urllib.request import urlopen  # noqa: E402


def lent():
    try:
        return json.load(urlopen("http://127.0.0.1:18645/v1/models", timeout=2))["data"]
    except OSError:
        return []


expect(wait(lent, 20) and any("parakeet" in m["id"] for m in lent()), "other programs can use the models")
serve.terminate()
serve.wait(15)
expect(engine.poll() is None and not [x for x in libraries(engine.pid) if any(n in x for n in ("Qml", "Quick", "Widgets"))], "and through all of it, nothing that could draw a window was loaded")
expect("Traceback" not in (tmp / "log").read_text(), "and nothing went wrong unnoticed")
sotto("stop")
expect(engine.wait(15) == 0, "it ends when it's told to")
print(f"{len(failures)} failures" if failures else "all good")
if failures:
    print((tmp / "log").read_text()[-3000:])
sys.exit(bool(failures))
