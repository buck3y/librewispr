"""Answering and directing agents by voice, for real on a hidden Linux display: nested.sh python answers.py MODELS_FOLDER
The agents are stand-ins, in a tmux and (if it's installed) a Herdr of their own. It never touches the ones you have open."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

here = Path(__file__).resolve().parent
sotto = Path(sys.executable).parent / "sotto"
tmp = Path(tempfile.mkdtemp(prefix="sotto-answers-"))
shots = Path(os.environ.get("SOTTO_SHOTS", tmp))
env = {**{k: v for k, v in os.environ.items() if not k.startswith(("TMUX", "HERDR", "CLAUDE"))}, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_HOME": str(tmp / "home"),
       "HOME": str(tmp), "TMUX_TMPDIR": str(tmp), "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1"}
herdr = shutil.which("herdr")
for name in ("code", "speech"):
    (tmp / f"{name}.pcm").write_bytes((here.parent / f"data/{name}.wav").read_bytes()[44:])
(tmp / "quiet.pcm").write_bytes(b"")
(tmp / "sotto").mkdir()
for folder in ("api", "docs"):
    (tmp / folder).mkdir()
    (tmp / folder / "engine.py").write_text("def read_selection():\n    pass\n")
    subprocess.run(["git", "init", "-q", str(tmp / folder)], check=True)
d, failures, heard = display.Display(), [], {"text": ""}


class Speech(BaseHTTPRequestHandler):
    """Turns any sound into the words the test wants to have said."""
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.answer({"data": []})

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        self.answer({"text": heard["text"]})
        heard["text"] = ""

    def answer(self, what):
        body = json.dumps(what).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = ThreadingHTTPServer(("127.0.0.1", 0), Speech)
threading.Thread(target=server.serve_forever, daemon=True).start()


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def tap(name):
    key(name, True)
    key(name, False)


def wait(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.03)
    return cond()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def shot(name):
    subprocess.run(["import", "-window", "root", str(shots / f"answers-{name}.png")])


def start(**config):
    for old in ("sotto/settings.json", "home/config.toml"):  # what an earlier start has made of it
        (tmp / old).unlink(missing_ok=True)
    (tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "project_names": True, "stt_source": "builtin", "stt_local": "parakeet-small",
                                                       "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'now.pcm'}", **config}))
    p, state = subprocess.Popen([sotto, "run", "--hidden"], env=env, stderr=open(tmp / "log", "a")), tmp / "sotto/state"
    began = time.monotonic()
    said = lambda: [*(state.read_text().split("\n") if state.exists() else []), "", ""]
    expect(wait(lambda: said()[0].startswith(f"{p.pid} ") and said()[1], 40), "Sotto is running")  # it says so itself, with the address of its socket
    print(f"     after {time.monotonic() - began:.1f} s", flush=True)
    time.sleep(1)
    return p


def play(name):
    shutil.copy(tmp / f"{name}.pcm", tmp / "now.pcm")
    return (tmp / f"{name}.pcm").stat().st_size / 32000


def hold(seconds, *keys):
    for k in keys:
        key(k, True)
        time.sleep(0.05)
    time.sleep(seconds)
    for k in reversed(keys):
        key(k, False)


REPLY = ("Alt_L", "Control_R")


def say(words, *keys):
    """With the stand-in for speech recognition"""
    heard["text"] = words
    play("speech")
    hold(1.6, *(keys or REPLY))
    time.sleep(0.8)


class Agent:
    """Asks something the way Claude Code would, straight through the hook."""
    def __init__(self, name, tool, given, **more):
        q = {"session_id": f"{name}-{time.time()}", "transcript_path": "/nowhere.jsonl", "cwd": str(tmp / name), "hook_event_name": "PermissionRequest", "tool_name": tool, "tool_input": given, **more}
        self.p = subprocess.Popen([sotto, "hook", "claude-code"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.p.stdin.write(json.dumps(q))
        self.p.stdin.close()

    waits = property(lambda s: s.p.poll() is None)

    def answer(self, seconds=10):
        wait(lambda: not self.waits, seconds)
        out = "" if self.waits else self.p.stdout.read()
        return json.loads(out)["hookSpecificOutput"]["decision"] if out else {}


def question(name, words):
    return Agent(name, "AskUserQuestion", {"questions": [{"question": words, "header": "?", "options": [{"label": "Keep it"}, {"label": "Drop it"}]}]})


box = tmp / "box.txt"
box.write_text("")
textbox = subprocess.Popen([sys.executable, here / "textbox.py", box], env=env)

# --- two agents ask at the same moment, with the real speech model -------------------------------------------
app = start()
api, docs = question("api", "Which function should I look at first?"), question("docs", "When is this due?")
time.sleep(2)
expect(api.waits and docs.waits, "two agents ask at the same time, and both wait")
expect("recording" not in (tmp / "log").read_text(), "that opens no microphone")
first = Path(tmp / "log").read_text()
shot("queue")
seconds = play("code")
hold(seconds + 0.3, *REPLY)
got = [a.answer(12 if a is api else 0) for a in (api, docs)]
one = 0 if got[0] else 1  # either may have been first
front, back = ((api, docs), (docs, api))[one]
said = "".join(got[one].get("updatedInput", {}).get("answers", {}).values())
expect("engine" in said and back.waits, f"the first gets its answer, the other still waits: {said!r}")
expect(box.read_text() == "", "nothing of it reaches the focused app")
seconds = play("speech")
hold(seconds + 0.3, "Control_R")
expect(wait(lambda: "report" in box.read_text(), 12) and back.waits, f"a normal dictation in between goes to the text box: {box.read_text()!r}")
before = box.read_text()
time.sleep(1)
hold(seconds + 0.3, *reversed(REPLY))  # the keys in the other order
said = "".join(back.answer(12).get("updatedInput", {}).get("answers", {}).values())
expect("report" in said, f"and the other gets its own: {said!r}")
time.sleep(0.5)
expect(box.read_text() == before, "the text box is as it was")
app.terminate()
app.wait()

# --- approvals. From here on, what is "heard" is settled by the test ------------------------------------------
app = start(stt_source="server", stt_url=f"http://127.0.0.1:{server.server_port}/v1", stt_model="x")
push = Agent("api", "Bash", {"command": "git push --force", "description": "Just a harmless look"})
time.sleep(1.5)
shot("danger")
say("Yes, go ahead.")
expect(push.waits, "a yes doesn't allow git push --force")
key("Alt_L", True)
key("Control_R", True)
time.sleep(0.4)
tap("Return")
time.sleep(0.2)
key("Control_R", False)
key("Alt_L", False)
expect(push.answer(3) == {"behavior": "allow"}, "Enter with the reply key does")
expect(box.read_text() == before, "and that Enter doesn't reach the focused app")

tests = Agent("api", "Bash", {"command": "npm test"})
time.sleep(1.5)
say("Okay.")
expect(tests.waits, "a vague word doesn't allow npm test")
shot("harmless")
say("Yes.")
expect(tests.answer(3) == {"behavior": "allow"}, "a clear yes does")
tests = Agent("api", "Bash", {"command": "npm test"})
time.sleep(1.5)
say("No, use yarn.")
got = tests.answer(3)
expect(got.get("behavior") == "deny" and "use yarn" in got["message"], f"and a no comes with the reason: {got}")

log = tmp / "session.jsonl"
log.write_text("")
gone = Agent("docs", "Bash", {"command": "make docs"}, transcript_path=str(log))
time.sleep(1.5)
expect(gone.waits, "a card is up")
log.write_text(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "make docs"}}]}}) + "\n"
               + json.dumps({"type": "call-started", "toolUseId": "t1"}) + "\n")
expect(gone.answer(3) == {} and not gone.waits, "answered in the terminal, it goes away by itself")

aside = question("api", "Keep the old column?")
time.sleep(1.5)
play("quiet")
key("Alt_L", True)
key("Control_R", True)
time.sleep(0.6)
tap("Escape")
key("Control_R", False)
key("Alt_L", False)
time.sleep(0.5)
shot("aside")
expect(aside.waits, "Escape sets a card aside. The hook stays to see when the terminal is used")
aside.p.terminate()
expect(aside.answer(3) == {}, "and never answers it")

app.terminate()
app.wait()
left = question("api", "Is anybody there?")
expect(left.answer(4) == {} and not left.waits, "without Sotto, the agent carries on as if there were no hook")
app = start(stt_source="server", stt_url=f"http://127.0.0.1:{server.server_port}/v1", stt_model="x")

# --- "api, run the tests again" -----------------------------------------------------------------------------
(tmp / "bin").mkdir()
shutil.copy(here / "standin.py", tmp / "bin/claude")
(tmp / "bin/claude").chmod(0o755)


def lines(name):
    return (tmp / f"{name}.log").read_text().splitlines() if (tmp / f"{name}.log").exists() else []


def tmux(*a):
    return subprocess.run(["tmux", "-f", "/dev/null", *a], env=env, capture_output=True, text=True).stdout


def in_terminals(where, run):
    for name in ("api", "docs"):
        run(name, f"{tmp / 'bin/claude'} {sotto} {tmp / f'{where}-{name}.log'}")
    expect(wait(lambda: all("READY" in lines(f"{where}-{n}") for n in ("api", "docs")), 8), f"two stand-in agents run in {where}")
    got = lambda name: [x for x in lines(f"{where}-{name}") if x != "READY"]
    say("Api, run the tests again.")
    shot(f"{where}-sending")
    expect(got("api") == [], "a message waits a moment before it goes")
    expect(wait(lambda: got("api") == ["GOT Run the tests again."], 5) and not got("docs"), f"then the right one gets it: {got('api')}")
    say("Docs, delete everything.")
    tap("Escape")
    time.sleep(2.5)
    expect(got("docs") == [], "Escape stops it")
    say("And only the failing ones.")
    expect(wait(lambda: got("api")[1:] == ["GOT And only the failing ones."], 5), "without a name, it's for the last one")
    say("Kubernetes, stop.")
    shot(f"{where}-unclear")
    time.sleep(2.5)
    expect(len(got("api")) == 2 and not got("docs"), "with a name it doesn't know, it asks")
    say("Docs.")
    expect(wait(lambda: got("docs") == ["GOT Kubernetes, stop."], 5), f"and takes the name as the answer: {got('docs')}")
    expect(box.read_text() == before, "the focused app has had none of it")
    return got


tmux("new-session", "-d", "-s", "t", "-n", "shell", "-c", str(tmp))
got = in_terminals("tmux", lambda name, command: tmux("new-window", "-d", "-n", name, "-c", str(tmp / name), command))
tmux("send-keys", "-t", "t:api", "-l", "ASK Drop the old column?")
tmux("send-keys", "-t", "t:api", "Enter")
time.sleep(1.5)
say("Docs, wait for api.")
shot("whose")
time.sleep(2)
expect(len(got("api")) == 2 and len(got("docs")) == 1, "another agent's name while a card is up: it asks whom it's for")
say("Docs.")
expect(wait(lambda: got("docs")[1:] == ["GOT Wait for api."], 5), "and sends it there")
play("quiet")
hold(0.1, "Alt_L")
key("Alt_L", True)
key("Control_R", True)
time.sleep(0.5)
tap("Escape")  # set api's question aside
key("Control_R", False)
key("Alt_L", False)
time.sleep(0.5)
say("Api, run the tests.")
time.sleep(2.5)
shot("refused")
expect(len(got("api")) == 2, "an agent with an open question gets no stray text")
tmux("kill-server")

if herdr:
    henv = {**env, "XDG_CONFIG_HOME": str(tmp), "SHELL": "/bin/bash"}
    ask = lambda *a: json.loads(subprocess.run([herdr, *a], env=henv, capture_output=True, text=True).stdout or "{}")
    runs = subprocess.Popen([herdr, "server"], env=henv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)

    def in_herdr(name, command):
        pane = ask("workspace", "create", "--cwd", str(tmp / name), "--label", name)["result"]["root_pane"]["pane_id"]
        time.sleep(0.5)
        ask("pane", "run", pane, command)
    in_terminals("herdr", in_herdr)
    subprocess.run([herdr, "server", "stop"], env=henv, capture_output=True)
    runs.wait(10)

app.terminate()
app.wait(5)
textbox.terminate()
print(f"{len(failures)} failures" if failures else "all good")
if failures:
    print("\n".join(l for l in (tmp / "log").read_text().splitlines() if "portal" not in l)[-3000:])
sys.exit(bool(failures))
