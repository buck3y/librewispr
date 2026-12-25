"""A picture that was just copied goes in before the words: the app, the real Claude Code in Ghostty, and a picture copied by another program.
nested.sh python picture.py [plain|tmux|herdr|shell]...   Claude Code gets a home of its own and a stand-in for the model, which writes down what it is sent. So it
needs no login, and never sees your settings, sessions or clipboard."""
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

repo, ways = Path(__file__).resolve().parents[2], sys.argv[1:] or ["plain", "tmux", "herdr", "shell"]
claude, herdr, tmp, failures = shutil.which("claude"), shutil.which("herdr"), Path(tempfile.mkdtemp(prefix="sotto-picture-")), []
for f in ("api", ".claude", "sotto", "librewispr"):
    (tmp / f).mkdir()
for v in [v for v in os.environ if v.startswith(("HERDR", "TMUX", "CLAUDE", "ANTHROPIC", "XDG_"))]:
    del os.environ[v]
os.environ.update({"HOME": str(tmp), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent", "TMUX_TMPDIR": str(tmp), "PATH": f"/usr/bin:/bin:{Path(claude).parent}", "SHELL": "/bin/bash", "XDG_RUNTIME_DIR": str(tmp),
                   **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE", "STATE")}})
for f in ("sotto", "librewispr"):
    (tmp / f / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server", "picture_told": True}))
sent = []


class Model(BaseHTTPRequestHandler):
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
        if q.get("tools"):
            sent.append([b["type"] if b["type"] != "text" else b["text"] for b in blocks if not b.get("text", "").startswith("<system-reminder>")])
        message = {"id": f"msg_{time.time_ns()}", "type": "message", "role": "assistant", "model": q["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 9, "output_tokens": 1}}
        events = [("message_start", {"message": message}), ("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}}), ("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": "Seen."}}),
                  ("content_block_stop", {"index": 0}), ("message_delta", {"delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 9}}), ("message_stop", {})]
        return self.reply("".join(f"event: {k}\ndata: {json.dumps({'type': k, **v})}\n\n" for k, v in events).encode(), "text/event-stream")

    def reply(self, body, kind="application/json"):
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=server.serve_forever, daemon=True).start()
key_ = "sk-ant-not-a-real-key-only-for-the-stand-in-model"
(tmp / ".claude/settings.json").write_text(json.dumps({"permissions": {"defaultMode": "default"}}))
(tmp / ".claude/.claude.json").write_text(json.dumps({"hasCompletedOnboarding": True, "theme": "dark", "customApiKeyResponses": {"approved": [key_[-20:]], "rejected": []},
                                                      "projects": {str(tmp / "api"): {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True}}}))
env = {**os.environ, "CLAUDE_CONFIG_DIR": str(tmp / ".claude"), "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}", "ANTHROPIC_API_KEY": key_, "DISABLE_AUTOUPDATER": "1",
       "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "LIBGL_ALWAYS_SOFTWARE": "1"}

sys.path.insert(0, str(repo))
from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app  # noqa: E402

d, a = display.Display(), app.App(sys.argv[:1], hidden=True)
a.hub.poll.stop()
e = a.engine


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.002)
    return bool(until())


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def chord(*names):
    codes = [d.keysym_to_keycode(XK.string_to_keysym(n)) for n in names]
    for c in codes:
        xtest.fake_input(d, X.KeyPress, c)
    for c in reversed(codes):
        xtest.fake_input(d, X.KeyRelease, c)
    d.sync()


def copy(n, size="1600x1000"):
    """A picture, copied by another program."""
    f = tmp / f"{n}.png"
    subprocess.run(["convert", "-size", size, f"gradient:hsl({n * 60},90%,50%)-white", str(f)], check=True)
    subprocess.run(["xclip", "-selection", "clipboard", "-t", "image/png", "-i", str(f)], check=True)
    pump(0.4)
    return f.read_bytes()


def copied():
    p = subprocess.Popen(["xclip", "-selection", "clipboard", "-t", "image/png", "-o"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    got = []
    t = threading.Thread(target=lambda: got.append(p.communicate()[0]))
    t.start()
    pump(4, lambda: not t.is_alive())
    return got[0] if got else b""


def say(words, **more):
    e._started = time.monotonic()
    s = e._new_session(e.desktop.focused())
    e.pending.append(s)
    e._on_done(s, {"raw": words, "text": words, "polished": False, **more})
    begun = time.monotonic()
    pump(4, lambda: not e._pasting)
    return time.monotonic() - begun


def send():
    """Press Enter, and see what the model gets."""
    n = len(sent)
    pump(0.5)
    chord("Return")
    pump(6, lambda: len(sent) > n)
    pump(0.6)
    return sent[-1] if len(sent) > n else None


def shoot(name):
    if out := os.environ.get("SOTTO_SHOTS"):
        subprocess.run(["import", "-window", "root", f"{out}/{name}.png"])


def ghostty(*command):
    return subprocess.Popen(["ghostty", "--gtk-single-instance=false", "--window-width=110", "--window-height=30", f"--working-directory={tmp / 'api'}", "-e", *command], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def through(way):
    if way == "tmux":
        return ghostty("tmux", "-f", "/dev/null", "new-session", claude)
    if way == "herdr":
        (tmp / "claude.sh").write_text(f"#!/bin/sh\nsleep 2\nherdr pane run \"$(herdr pane list | python3 -c 'import json,sys; print(json.load(sys.stdin)[\"result\"][\"panes\"][0][\"pane_id\"])')\" {claude}\n")
        os.chmod(tmp / "claude.sh", 0o755)
        t = ghostty(herdr)
        subprocess.Popen([str(tmp / "claude.sh")], env={**env, "PATH": f"{Path(herdr).parent}:{env['PATH']}"}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pump(4)
        return t
    return ghostty(claude)


def with_claude(way):
    t = through(way)
    pump(5)
    if way == "herdr":
        chord("Return")  # its welcome
        pump(1)
    for _ in range(2):  # the question that Claude Code asks at its first start. It doesn't take an answer that comes too soon
        chord("Escape")
        pump(1.5)
    shoot(f"{way}-ready")
    one = copy(1)
    took = say("What is wrong in this picture?")
    shoot(f"{way}-first")
    pump(1.5)
    expect(copied() == one, f"{way}: the picture is on the clipboard again")
    got = send()
    expect(bool(got) and got.count("image") == 1 and any("What is wrong in this picture?" in b for b in got), f"{way}: the picture and the words arrive, the words after {took:.2f} s: {got}")
    if not got:
        return t
    say("And now without a picture.")
    got = send()
    expect(got == ["And now without a picture."], f"{way}: the same picture isn't pasted twice: {got}")
    two = copy(2)
    say("First I say something.")
    say("Then something else.")
    got = send()
    expect(bool(got) and got.count("image") == 1 and got[0].endswith("First I say something. Then something else."), f"{way}: two dictations after one new picture: {got}")
    three = copy(3)
    pump(0.3)
    chord("Control_L", "v")
    pump(1)
    say("I pasted it myself.")
    got = send()
    expect(bool(got) and got.count("image") == 1, f"{way}: a picture pasted by hand isn't pasted again: {got}")
    copy(3)  # a clipboard manager offers it once more
    say("It came back.")
    got = send()
    expect(got == ["It came back."], f"{way}: nor when it's offered once more: {got}")
    copy(4)
    e.picture._at -= 400
    say("An old one.")
    got = send()
    expect(got == ["An old one."], f"{way}: an old picture stays where it is: {got}")
    say("Some words first.")
    pump(1.2)
    copy(5)
    say("Then a picture.")
    shoot(f"{way}-middle")
    got = send()
    expect(bool(got) and got.count("image") == 1, f"{way}: a picture in the middle of a text: {got}")
    e.config.data["picture_first"] = False
    copy(6)
    say("Switched off.")
    got = send()
    expect(got == ["Switched off."], f"{way}: it can be switched off: {got}")
    e.config.data["picture_first"] = True
    assert one != two != three
    return t


def with_a_shell():
    box = tmp / "typed"
    t = ghostty("bash", "--norc", "--noprofile")
    pump(3.5)
    copy(1)
    say(f"echo hello > {box}")
    chord("Return")
    expect(pump(3, box.exists) and box.read_text() == "hello\n", "shell: only the words arrive")
    pump(1.2)
    expect(len(copied()) > 100 and e.picture.waiting(), "shell: the picture is still there, and still new")
    return t


try:
    for way in ways:
        t = with_a_shell() if way == "shell" else with_claude(way)
        t.terminate()
        t.wait(5)
        pump(0.5)
finally:  # they stay when their window closes. These are the ones in our own home, not the user's
    subprocess.run(["tmux", "kill-server"], stderr=subprocess.DEVNULL)
    if "herdr" in ways:
        subprocess.run([herdr, "server", "stop"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(f"{len(failures)} failures" if failures else "all good")
shutil.rmtree(tmp, ignore_errors=True)
os._exit(bool(failures))
