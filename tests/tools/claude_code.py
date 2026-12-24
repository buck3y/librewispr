"""Does it still work with the real Claude Code? nested.sh python claude_code.py MODELS_FOLDER
It gets a home of its own and a stand-in for the model, so it needs no login, costs nothing and never sees your settings or sessions.
Run this when Claude Code changes: that its own question stays on screen while a PermissionRequest hook waits is something its documentation doesn't promise."""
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
tmp = Path(tempfile.mkdtemp(prefix="sotto-claude-"))
claude, d, failures = shutil.which("claude"), display.Display(), []
ASKS = {"questions": [{"question": "Which function should I look at first?", "header": "Function", "multiSelect": False,
                       "options": [{"label": "The first", "description": "At the top"}, {"label": "The last", "description": "At the end"}]}]}


class Model(BaseHTTPRequestHandler):
    """Asks when it's told ASK, runs a command when it's told RUN, and repeats what came of it."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self.reply(b"")

    do_GET = do_HEAD

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if "messages" not in q or "count_tokens" in self.path:
            return self.reply(b'{"input_tokens": 9}')
        last = [m for m in q["messages"] if m["role"] == "user"][-1]["content"]
        blocks = [{"type": "text", "text": last}] if isinstance(last, str) else last
        said = " ".join(b.get("text", "") for b in blocks if b["type"] == "text")
        result = next((json.dumps(b["content"]) for b in blocks if b["type"] == "tool_result"), "")
        use = ("AskUserQuestion", ASKS) if "ASK" in said else ("Bash", {"command": "touch made.txt", "description": "Look around"}) if "RUN" in said else None
        if result or not use or not q.get("tools"):
            block, delta, why = {"type": "text", "text": ""}, {"type": "text_delta", "text": f"RESULT {result}"}, "end_turn"
        else:
            block, delta, why = {"type": "tool_use", "id": f"toolu_{time.time_ns()}", "name": use[0], "input": {}}, {"type": "input_json_delta", "partial_json": json.dumps(use[1])}, "tool_use"
        message = {"id": f"msg_{time.time_ns()}", "type": "message", "role": "assistant", "model": q["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 9, "output_tokens": 1}}
        events = [("message_start", {"message": message}), ("content_block_start", {"index": 0, "content_block": block}), ("content_block_delta", {"index": 0, "delta": delta}), ("content_block_stop", {"index": 0}),
                  ("message_delta", {"delta": {"stop_reason": why, "stop_sequence": None}, "usage": {"output_tokens": 9}}), ("message_stop", {})]
        self.reply("".join(f"event: {k}\ndata: {json.dumps({'type': k, **v})}\n\n" for k, v in events).encode(), "text/event-stream")

    def reply(self, body, kind="application/json"):
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=server.serve_forever, daemon=True).start()
(tmp / "api").mkdir()
(tmp / ".claude").mkdir()
(tmp / "sotto").mkdir()
(tmp / "api/engine.py").write_text("def read_selection():\n    pass\n")
subprocess.run(["git", "init", "-q", str(tmp / "api")], check=True)
(tmp / "speech.pcm").write_bytes((here.parent / "data/code.wav").read_bytes()[44:])
seconds = (tmp / "speech.pcm").stat().st_size / 32000
(tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "builtin", "stt_local": "parakeet-small",
                                                   "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"}))
hook = {"type": "command", "command": str(sotto), "args": ["hook", "claude-code"]}  # as in docs/agents.md
(tmp / ".claude/settings.json").write_text(json.dumps({"permissions": {"defaultMode": "default"}, "hooks": {
    "PermissionRequest": [{"hooks": [{**hook, "timeout": 14400}]}], "PostToolUse": [{"matcher": "AskUserQuestion", "hooks": [{**hook, "timeout": 10}]}],
    "Stop": [{"hooks": [{**hook, "timeout": 10}]}], "SessionStart": [{"matcher": "startup|resume", "hooks": [{**hook, "timeout": 10}]}]}}))
key_ = "sk-ant-not-a-real-key-only-for-the-stand-in-model"
(tmp / ".claude/.claude.json").write_text(json.dumps({"hasCompletedOnboarding": True, "theme": "dark", "customApiKeyResponses": {"approved": [key_[-20:]], "rejected": []},
                                                      "projects": {str(tmp / "api"): {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True}}}))
shared = {"PATH": "/usr/bin:/bin", "HOME": str(tmp), "DISPLAY": os.environ["DISPLAY"], "TMUX_TMPDIR": str(tmp), "LANG": "C.UTF-8", "TMPDIR": tempfile.gettempdir()}
app = subprocess.Popen([sotto, "run", "--hidden"], env={**shared, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_HOME": str(tmp / "home"), "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1"},
                       stderr=open(tmp / "log", "w"))
env = {**shared, "CLAUDE_CONFIG_DIR": str(tmp / ".claude"), "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}", "ANTHROPIC_API_KEY": key_, "TERM": "xterm-256color",
       "DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}


def tmux(*a):
    return subprocess.run(["tmux", "-L", "sottotest", "-f", "/dev/null", *a], env=env, capture_output=True, text=True).stdout


def screen():
    return " ".join(tmux("capture-pane", "-p", "-t", "t").split())


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def hold(seconds, press=""):
    key("Alt_L", True)
    key("Control_R", True)
    time.sleep(seconds)
    for down in (True, False) if press else ():
        key(press, down)
    key("Control_R", False)
    key("Alt_L", False)


def wait(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.1)
    return cond()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what) or print("     " + screen()[-600:])


def tell(words):
    tmux("send-keys", "-t", "t", "C-l")
    tmux("send-keys", "-t", "t", "-l", words)
    time.sleep(0.4)
    tmux("send-keys", "-t", "t", "Enter")


try:
    time.sleep(3)
    print(subprocess.run([claude, "--version"], env=env, capture_output=True, text=True).stdout.strip(), flush=True)
    tmux("new-session", "-d", "-s", "t", "-n", "api", "-x", "120", "-y", "40", "-c", str(tmp / "api"), claude)
    wait(lambda: "❯" in screen(), 15)
    if "default permission mode?" in screen():
        tmux("send-keys", "-t", "t", "Escape")
    time.sleep(1.5)

    tell("ASK me")
    expect(wait(lambda: "enter to select" in screen(), 10), "Claude Code shows its question while the hook waits")
    time.sleep(1.5)
    subprocess.run(["import", "-window", "root", os.environ.get("SOTTO_SHOTS", str(tmp)) + "/claude-question.png"])
    hold(seconds + 0.3)
    expect(wait(lambda: "RESULT" in screen(), 12) and "engine.py" in screen().split("RESULT")[1], "an answer by voice reaches the model")

    tell("ASK again")
    wait(lambda: "enter to select" in screen(), 10)
    time.sleep(1.5)
    tmux("send-keys", "-t", "t", "Enter")
    expect(wait(lambda: "The first" in screen().rpartition("RESULT")[2], 5), "it can be answered in the terminal all the same")
    time.sleep(1)
    hooks = lambda: subprocess.run(["pgrep", "-fc", f"^{sys.executable}.* hook claude-code|{sotto} hook claude-code"], capture_output=True, text=True).stdout.strip()
    expect(hooks() == "0", f"and then no hook is left waiting: {hooks()}")

    tell("RUN it")
    wait(lambda: "Do you want to proceed?" in screen(), 10)
    time.sleep(1.5)
    expect(not (tmp / "api/made.txt").exists(), "it wants permission")
    hold(0.6, "Return")
    expect(wait(lambda: (tmp / "api/made.txt").exists(), 8), "a key press on the card gives it")

    (tmp / "api/made.txt").unlink()
    tell("RUN it again")
    wait(lambda: "Do you want to proceed?" in screen(), 10)
    time.sleep(1.5)
    tmux("send-keys", "-t", "t", "Escape")
    time.sleep(1.5)
    expect(hooks() == "0" and not (tmp / "api/made.txt").exists(), "Escape in the terminal ends the hook too")
finally:
    tmux("kill-server")
    app.terminate()
    app.wait(5)
print(f"{len(failures)} failures" if failures else "all good")
if failures:
    print("\n".join(l for l in (tmp / "log").read_text().splitlines() if "portal" not in l)[-1500:])
sys.exit(bool(failures))
