"""Terminals and agents, for real on a hidden display: nested.sh python agents.py MODELS_FOLDER   (Ghostty, or $SOTTO_TEST_TERMINAL)"""
import json
import os
import pty
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

here = Path(__file__).resolve().parent
bin_ = Path(sys.executable).parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-agents-"))
env = {**os.environ, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_HOME": str(tmp / "home"), "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1"}
(tmp / "speech.pcm").write_bytes((here.parent / "data/code.wav").read_bytes()[44:])
seconds = (tmp / "speech.pcm").stat().st_size / 32000
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "builtin", "stt_local": "parakeet-small",
                                                   "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"}))
repo = tmp / "repo"
repo.mkdir()
(repo / "engine.py").write_text("def read_selection():\n    pass\n")
subprocess.run(["git", "init", "-q", str(repo)], check=True)
d, failures = display.Display(), []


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


app = subprocess.Popen([bin_ / "sotto", "run", "--hidden"], env=env, stderr=open(tmp / "log", "w"))
time.sleep(3)
box = tmp / "box.txt"
box.write_text("")
term = subprocess.Popen([*shlex.split(os.environ.get("SOTTO_TEST_TERMINAL", "ghostty --gtk-single-instance=false -e")), "bash", "-c",
                         f"cd {repo} && exec {sys.executable} {here / 'ttybox.py'} {box}"], env=env, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)


def terminal_is_open():
    """In front, with its program running. Ghostty's window can be there for a second or two before that, and then nobody can know which folder it is about."""
    window = d.screen().root.get_full_property(d.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
    return bool(window and window.value and window.value[0]) and Path(f"{box}.ready").exists()


expect(wait(terminal_is_open, 40), "a terminal is open")
time.sleep(0.5)
key("Control_R", True)
time.sleep(seconds + 0.2)
key("Control_R", False)
wait(lambda: box.read_text(), 10)
expect("engine.py" in box.read_text() and "read_selection" in box.read_text(), f"in a terminal, names come from the open project: {box.read_text()!r}")
term.terminate()
time.sleep(0.5)

# sotto listen: speak, Enter, and the text is on standard output
pid, fd = pty.fork()
if not pid:
    os.chdir(repo)
    os.execvpe("sh", ["sh", "-c", f"{bin_ / 'sotto'} listen > {tmp / 'heard'}"], env)
time.sleep(seconds + 1)
os.write(fd, b"\n")
expect(wait(lambda: (tmp / "heard").exists() and "engine.py" in (tmp / "heard").read_text(), 10), f"sotto listen prints what was said: {(tmp / 'heard').read_text()!r}")

# an agent, speaking MCP
mcp = subprocess.Popen([bin_ / "sotto", "mcp"], env=env, cwd=repo, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def rpc(id_, method, **params):
    mcp.stdin.write(json.dumps({"jsonrpc": "2.0", "id": id_, "method": method, "params": params}) + "\n")
    mcp.stdin.flush()


rpc(1, "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "test", "version": "1"})
hello = json.loads(mcp.stdout.readline())
expect(hello["result"]["serverInfo"]["name"] == "sotto", "an agent can connect")
rpc(2, "tools/list")
expect({t["name"] for t in json.loads(mcp.stdout.readline())["result"]["tools"]} >= {"ask_by_voice", "search_dictations"}, "and sees the tools")
rpc(3, "tools/call", name="ask_by_voice", arguments={"question": "Which file should I look at first?"})
before = (tmp / "log").read_text().count("state recording")
time.sleep(1.5)
subprocess.run(["import", "-window", "root", os.environ.get("SOTTO_SHOTS", str(tmp)) + "/agent-question.png"])
expect((tmp / "log").read_text().count("state recording") == before, "a question from an agent opens no microphone")
key("Alt_L", True)
key("Control_R", True)
time.sleep(seconds + 0.3)
key("Control_R", False)
key("Alt_L", False)
said = json.loads(mcp.stdout.readline())
expect("engine.py" in said["result"]["content"][0]["text"] and not said["result"]["isError"], f"it can ask, and hear the answer: {said['result']['content'][0]['text']!r}")
rpc(4, "tools/call", name="search_dictations", arguments={"query": "engine"})
found = json.loads(json.loads(mcp.stdout.readline())["result"]["content"][0]["text"])["dictations"]
expect(len(found) == 3, f"it can search what was dictated: {len(found)} found")
rpc(5, "tools/call", name="add_words", arguments={"words": ["Anoushka"]})
expect("1" in json.loads(mcp.stdout.readline())["result"]["content"][0]["text"], "it can add words")
rpc(6, "tools/call", name="recall_session", arguments={})
back = json.loads(mcp.stdout.readline())["result"]["content"][0]["text"]
expect("earlier session" in back and "1. (" in back and "read_selection" in back, "it can pick up a session that was closed")
mcp.stdin.close()
again = subprocess.run([bin_ / "sotto", "recap"], env=env, cwd=repo, capture_output=True, text=True).stdout
expect(again.strip() == back.strip() and again.count("engine.py") == 3, f"and so can a fresh shell, with sotto recap: {again.splitlines()[-1]!r}")
elsewhere = subprocess.run([bin_ / "sotto", "recap"], env=env, cwd=tmp, capture_output=True, text=True)
expect(elsewhere.returncode == 1 and "Nothing" in elsewhere.stderr, "another folder has nothing of it")
app.terminate()
app.wait(5)
print(f"{len(failures)} failures" if failures else "all good")
if failures:
    print("\n".join(l for l in (tmp / "log").read_text().splitlines() if "portal" not in l)[-1500:])
sys.exit(bool(failures))
