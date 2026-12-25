"""A picture that was just copied goes in before the words: the app, the real Claude Code in a terminal, and a picture copied by another program.
On Linux: nested.sh python picture.py [plain|tmux|herdr|shell]..., in Ghostty. On Windows and macOS: python picture.py, in a console window or Terminal. Claude Code gets a home of its own and a stand-in for the model, which writes down what it is sent. So it
needs no login, and never sees your settings, sessions or clipboard."""
import json
import os
import shlex
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
sys.stdout.reconfigure(encoding="utf-8")  # titles have signs that Windows can't print otherwise
LINUX = not WINDOWS and not MAC
repo, ways = Path(__file__).resolve().parents[2], sys.argv[1:] or (["plain", "tmux", "herdr", "shell"] if LINUX else ["plain"])
claude, herdr, tmp, failures = shutil.which("claude"), shutil.which("herdr"), Path(tempfile.mkdtemp(prefix="sotto-picture-")), []
for f in ("api", ".claude", "sotto", "librewispr"):
    (tmp / f).mkdir()
for v in [v for v in os.environ if v.startswith(("HERDR", "TMUX", "CLAUDE", "ANTHROPIC", "XDG_"))]:
    del os.environ[v]
os.environ.update({f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE", "STATE")})
os.environ.update({"APPDATA": str(tmp), "LOCALAPPDATA": str(tmp)} if WINDOWS else {})
if LINUX:
    os.environ.update({"HOME": str(tmp), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent", "TMUX_TMPDIR": str(tmp), "PATH": f"/usr/bin:/bin:{Path(claude).parent}", "SHELL": "/bin/bash", "XDG_RUNTIME_DIR": str(tmp)})
for f in ("sotto", "librewispr"):
    (tmp / f / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server", "picture_along": True}))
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


class Server(ThreadingHTTPServer):
    def server_bind(self):  # the usual one asks for this computer's name, and macOS then asks for permission in the middle of the test
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


server = Server(("127.0.0.1", 0), Model)
threading.Thread(target=server.serve_forever, daemon=True).start()
key_ = "sk-ant-not-a-real-key-only-for-the-stand-in-model"
(tmp / ".claude/settings.json").write_text(json.dumps({"permissions": {"defaultMode": "default"}}))
(tmp / ".claude/.claude.json").write_text(json.dumps({"hasCompletedOnboarding": True, "theme": "dark", "customApiKeyResponses": {"approved": [key_[-20:]], "rejected": []},
                                                      "projects": {f: {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True} for p in (tmp / "api", (tmp / "api").resolve()) for f in (str(p), p.as_posix())}}))
env = {**os.environ, "CLAUDE_CONFIG_DIR": str(tmp / ".claude"), "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}", "ANTHROPIC_API_KEY": key_, "DISABLE_AUTOUPDATER": "1",
       "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "LIBGL_ALWAYS_SOFTWARE": "1"}

sys.path.insert(0, str(repo))
import boards  # noqa: E402

from PySide6.QtGui import QColor, QImage  # noqa: E402

from sotto import app, picture  # noqa: E402

a = app.App(sys.argv[:1], hidden=True)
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


boards.pump = pump
if WINDOWS:
    from sotto.desktop import windows
    CODES = {"Alt": 0xA4, "Control_L": 0xA2, "v": 0x56, "Return": 0x0D, "Escape": 0x1B}
    PASTE = "Alt", "v"

    def key(name, down):
        windows.send_keys([(CODES[name], down)], tag=0)
elif MAC:
    import Quartz as Q
    CODES = {"Control_L": 59, "v": 9, "Return": 36, "Escape": 53}
    PASTE, held = ("Control_L", "v"), set()

    def key(name, down):
        e = Q.CGEventCreateKeyboardEvent(None, CODES[name], down)
        if name == "Control_L":
            (held.add if down else held.discard)(name)
            Q.CGEventSetType(e, Q.kCGEventFlagsChanged)
        Q.CGEventSetFlags(e, Q.kCGEventFlagMaskControl | 0x1 if held else 0)
        Q.CGEventPost(Q.kCGHIDEventTap, e)
else:
    from Xlib import XK, X, display
    from Xlib.ext import xtest
    d, PASTE = display.Display(), ("Control_L", "v")

    def key(name, down):
        xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
        d.sync()


def chord(*names):
    for n in names:
        key(n, True)
    for n in reversed(names):
        key(n, False)


def copy(n):
    """A picture, copied by another program."""
    f = tmp / f"{n}.png"
    image = QImage(1600, 1000, QImage.Format.Format_RGB32)
    image.fill(QColor.fromHsv(n * 50, 200, 200))
    image.save(str(f))
    boards.copy_picture(f)
    pump(1.6 if MAC else 0.5)
    return image.pixelColor(800, 500).getRgb()


def copied():
    f = tmp / f"back-{time.time_ns()}.png"
    image = boards.read_picture(f)
    return None if image.isNull() else image.pixelColor(800, 500).getRgb()


def near(one, two):
    return bool(one and two) and all(abs(x - y) < 12 for x, y in zip(one, two))


def say(words, **more):
    e._started = time.monotonic()
    s = e._new_session(e.desktop.focused())
    e.pending.append(s)
    e._on_done(s, {"raw": words, "text": words, "polished": False, **more})
    begun = time.monotonic()
    pump(9, lambda: not e._pasting)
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
        subprocess.run(["import", "-window", "root", f"{out}/{name}.png"]) if LINUX else a.qt.primaryScreen().grabWindow(0).save(f"{out}/{name}.png")


class Terminal:
    """Apple's: it is told to open a script."""
    def __init__(self, program=None):
        f = tmp / "claude.command"
        f.write_text("#!/bin/bash\n" + "".join(f"export {k}={shlex.quote(env[k])}\n" for k in env if k.startswith(("CLAUDE", "ANTHROPIC", "DISABLE", "PATH"))) + f"cd {tmp / 'api'}\nexec {program or claude}\n")
        f.chmod(0o755)
        subprocess.run(["open", "-a", "Terminal", str(f)], check=True)

    def terminate(self):
        subprocess.run(["pkill", "-f", str(claude)])

    def wait(self, _):
        pass


def ghostty(*command):
    return subprocess.Popen(["ghostty", "--gtk-single-instance=false", "--window-width=110", "--window-height=30", f"--working-directory={tmp / 'api'}", "-e", *command], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def through(way):
    if WINDOWS:
        (tmp / "claude.cmd").write_text("@echo off\n" + "".join(f"set {k}={env[k]}\n" for k in env if k.startswith(("CLAUDE", "ANTHROPIC", "DISABLE"))) + f"cd /d {tmp / 'api'}\ncall \"{claude}\"\n")
        return subprocess.Popen(["wt.exe", "-w", "new", "cmd", "/k", str(tmp / "claude.cmd")])
    if MAC:
        return Terminal()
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
    pump(5 if LINUX else 10)
    if WINDOWS:  # a window that a program opens doesn't always come to the front
        print("     windows:", e.desktop.windows(), flush=True)
        for w in e.desktop.windows():
            if "claude" in w["title"].lower():
                e.desktop.to_front(w["id"])
        pump(1)
    if MAC:
        subprocess.run(["open", "-a", "Terminal"], check=True)
        pump(2)
    if way == "herdr":
        chord("Return")  # its welcome
        pump(1)
    for _ in range(2):  # the question that Claude Code asks at its first start. It doesn't take an answer that comes too soon
        chord("Escape")
        pump(1.5)
    shoot(f"{way}-ready")
    front = e.desktop.focused() or {}
    print("     in front:", front, e.desktop.in_front(front), picture.agent(e.desktop, front), flush=True)
    one = copy(1)
    took = say("What is wrong in this picture?")
    print(f"     fetched after {e.picture.took:.2f} s", flush=True)
    pump(1)
    shoot(f"{way}-first")
    begun = time.monotonic()
    pump(9, lambda: e._ours is None)
    print(f"     what was copied is back after {time.monotonic() - begun:.1f} s", flush=True)
    pump(0.3)
    expect(near(copied(), one), f"{way}: the picture is on the clipboard again")
    got = send()
    shoot(f"{way}-sent")
    expect(bool(got) and got.count("image") == 1 and any("What is wrong in this picture?" in b for b in got), f"{way}: the picture and the words arrive, the words after {took:.2f} s: {got}")
    if not got:
        return t
    say("And now without a picture.")
    got = send()
    expect(got == ["And now without a picture."], f"{way}: the same picture isn't pasted twice: {got}")
    copy(2)
    say("First I say something.")
    say("Then something else.")
    got = send()
    expect(bool(got) and got.count("image") == 1 and got[0].endswith("First I say something. Then something else."), f"{way}: two dictations after one new picture: {got}")
    copy(3)
    chord(*PASTE)
    pump(1 if LINUX else 2.5)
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
    expect(bool(got) and got.count("image") == 1 and got[0].startswith("Some words first. [Image #"), f"{way}: a picture in the middle of a text: {got}")
    e.config.data["picture_along"] = False  # as it comes: only the words, and the picture is still there for whoever wants to paste it
    six = copy(6)
    say("Look at this one.")
    say("It is wrong.")
    begun = time.monotonic()
    pump(9, lambda: e._ours is None)
    print(f"     without its help, the picture is back after {time.monotonic() - begun:.1f} s", flush=True)
    pump(0.3)
    expect(near(copied(), six), f"{way}: the picture survives two dictations")
    chord(*PASTE)
    pump(1 if LINUX else 2.5)
    shoot(f"{way}-by-hand")
    got = send()
    expect(bool(got) and got.count("image") == 1 and got[0].startswith("Look at this one. It is wrong."), f"{way}: and can be pasted after the words: {got}")
    e.config.data["picture_along"] = True
    return t


def with_a_shell():
    box = tmp / "typed"
    t = Terminal("bash --norc --noprofile") if MAC else ghostty("bash", "--norc", "--noprofile")
    pump(3.5)
    if MAC:
        subprocess.run(["open", "-a", "Terminal"], check=True)
        pump(1.5)
    copy(1)
    say(f"echo hello > {box}")
    pump(0.5)
    shoot("shell")
    chord("Return")
    expect(pump(3, box.exists) and box.read_text() == "hello\n", "shell: only the words arrive")
    pump(1.2)
    expect(copied() and e.picture.waiting(), "shell: the picture is still there, and still new")
    return t


try:
    for way in ways:
        t = with_a_shell() if way == "shell" else with_claude(way)
        t.terminate()
        t.wait(5)
        pump(0.5)
finally:  # they stay when their window closes. These are the ones in our own home, not the user's
    if "tmux" in ways:
        subprocess.run(["tmux", "kill-server"], stderr=subprocess.DEVNULL)
    if "herdr" in ways:
        subprocess.run([herdr, "server", "stop"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print(f"{len(failures)} failures" if failures else "all good")
shutil.rmtree(tmp, ignore_errors=True)
os._exit(bool(failures))
