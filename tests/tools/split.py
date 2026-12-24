"""The engine by itself, the desktop app, and the `sotto` command that talks to either: nested.sh python split.py MODELS_FOLDER
Everything has a home of its own. While only the engine runs, the screen has to stay empty. With SOTTO_TEST_OLD, a checkout from before the split, it tries partners of different ages."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

if not os.environ.get("SOTTO_TEST_BUS"):  # a message bus of its own, or the notifications would come up on the real desktop
    os.execvpe("dbus-run-session", ["dbus-run-session", f"--config-file={Path(__file__).resolve().parent / 'bus.conf'}", "--", sys.executable, *sys.argv], {**os.environ, "SOTTO_TEST_BUS": "1"})
here, bin_ = Path(__file__).resolve().parent, Path(sys.executable).parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-split-"))
notes = tmp / "notifications.json"
env = {**{k: v for k, v in os.environ.items() if not k.startswith(("TMUX", "HERDR", "CLAUDE", "SSH_"))}, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_HOME": str(tmp / "home"), "HOME": str(tmp), "TMPDIR": str(tmp),
       "TMUX_TMPDIR": str(tmp), "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1", "PATH": f"{bin_}:/usr/bin:/bin"}
ENGINE = os.environ.get("SOTTO_TEST_ENGINE")  # a packaged one
CLI = os.environ.get("SOTTO_TEST_CLI", str(bin_ / "sotto")).split()
(tmp / "speech.pcm").write_bytes((here.parent / "data/code.wav").read_bytes()[44:])
seconds = (tmp / "speech.pcm").stat().st_size / 32000
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "builtin", "stt_local": "parakeet-small",
                                                   "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"}))
(tmp / "api").mkdir()
(tmp / "api/engine.py").write_text("def read_selection():\n    pass\n")
subprocess.run(["git", "init", "-q", str(tmp / "api")], check=True)
state = tmp / "sotto/state"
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


def sotto(*args, cli=CLI, **more):
    return subprocess.run([*cli, *args], env=env, capture_output=True, text=True, timeout=60, **more)


def mark():
    return state.read_text().split("\n")[2] if state.exists() and state.read_text().count("\n") > 2 else ""


def windows():
    """What is on the screen, other than the desktop's own."""
    root = d.screen().root
    return [w.get_wm_name() or "?" for w in root.query_tree().children if w.get_attributes().map_state == X.IsViewable and "otto" in str(w.get_wm_name() or w.get_wm_class() or "")]


def memory(p):
    """Megabytes in use, helpers included. What several programs share counts in full."""
    kids = subprocess.run(["pgrep", "-P", str(p.pid)], capture_output=True, text=True).stdout.split()
    total = 0
    for pid in [str(p.pid), *kids]:
        try:
            total += sum(int(line.split()[1]) for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines() if line.startswith("Rss:"))
        except OSError:
            pass
    return total // 1024


def conforms(who):
    r = subprocess.run([sys.executable, "-m", "sotto_cli.conformance"], env=env, capture_output=True, text=True, timeout=120)
    expect(r.returncode == 0, f"{who} keeps to the protocol" + ("" if r.returncode == 0 else ":\n" + r.stdout[-1500:] + r.stderr[-500:]))


hears = """
import json, sys
from jeepney import MessageType, new_error, new_method_return, DBusAddress, new_method_call
from jeepney.io.blocking import open_dbus_connection
bus = open_dbus_connection()
dbus = DBusAddress('/org/freedesktop/DBus', 'org.freedesktop.DBus', 'org.freedesktop.DBus')
got = bus.send_and_get_reply(new_method_call(dbus, 'RequestName', 'su', ('org.freedesktop.Notifications', 4)))
print('READY', got.body, flush=True)
n = 0
while True:
    m = bus.receive()
    member = m.header.fields.get(3)
    if m.header.message_type != MessageType.method_call: continue
    if member == 'GetCapabilities': bus.send(new_method_return(m, 'as', (['body', 'body-markup'],)))
    elif member == 'Notify': n += 1; open(sys.argv[1], 'a').write(json.dumps(['show', m.body[3], m.body[4]]) + chr(10)); bus.send(new_method_return(m, 'u', (n,)))
    elif member == 'CloseNotification': open(sys.argv[1], 'a').write(json.dumps(['close', m.body[0]]) + chr(10)); bus.send(new_method_return(m))
"""


def told():
    return [json.loads(line) for line in notes.read_text().splitlines()] if notes.exists() else [["", "", ""]]


# --- the engine by itself --------------------------------------------------------------------------------------
listener = subprocess.Popen([sys.executable, "-c", hears, str(notes)], env=env, stdout=subprocess.PIPE, text=True)
expect("(1,)" in listener.stdout.readline(), "notifications come to this test, and not to the real desktop")
expect(sotto("recap").returncode == 1 and wait(lambda: state.exists(), 8), "a command starts the engine when none is running")
who = sotto("--version").stdout
expect("Sotto CLI" in who and "Sotto engine" in who and "running" in who, f"both say their version: {who.split(chr(10))[1]!r}")
expect(sotto("stop").returncode == 0 and wait(lambda: not state.exists(), 5), "and sotto stop ends it")
engine = subprocess.Popen([*(ENGINE.split() if ENGINE else [bin_ / "sotto-engine"]), "--stay"], env=env, stderr=open(tmp / "log", "w"))
expect(wait(lambda: mark() == "▂▄▆▃▁", 10), "it says that it is ready")
time.sleep(1)
print(f"     {memory(engine)} MB of memory, at rest", flush=True)
conforms("the engine")
expect(windows() == [], f"nothing is on the screen: {windows()}")
libraries = {line.split("/")[-1].strip() for line in Path(f"/proc/{engine.pid}/maps").read_text().splitlines() if "/" in line}
expect(not [x for x in libraries if any(n in x for n in ("Qml", "Quick", "Widgets"))], "and nothing that could draw a window is loaded")

box = tmp / "box.txt"
box.write_text("")
text = subprocess.Popen([sys.executable, here / "textbox.py", box], env=env)
time.sleep(2)
key("Control_R", True)
seen = set()
end = time.monotonic() + seconds + 0.3
sotto("hook", "pi", input=json.dumps({"hook_event_name": "SessionStart", "session_id": "9", "cwd": str(tmp / "api")}))
while time.monotonic() < end:
    seen.add(mark())
    time.sleep(0.05)
key("Control_R", False)
expect(len([m for m in seen if m.endswith(" listening")]) > 3, f"the mark moves with the voice: {sorted(seen)[:4]}")
expect(wait(lambda: "read selection" in box.read_text().lower() or "read_selection" in box.read_text(), 12), f"the text goes where the cursor is: {box.read_text()!r}")
print(f"     {memory(engine)} MB with a small speech model", flush=True)


def hook(name, tool, given, agent="claude-code"):
    p = subprocess.Popen([*CLI, "hook", agent], env=env, cwd=tmp / "api", stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    p.stdin.write(json.dumps({"session_id": name, "transcript_path": "/nowhere", "cwd": str(tmp / name), "hook_event_name": "PermissionRequest", "tool_name": tool, "tool_input": given}))
    p.stdin.close()
    return p


def reply(hold=None, press=""):
    key("Alt_L", True)
    key("Control_R", True)
    time.sleep(hold if hold is not None else seconds + 0.3)
    if press:
        key(press, True)
        key(press, False)
        time.sleep(0.2)
    key("Control_R", False)
    key("Alt_L", False)


before = box.read_text()
asks = hook("api", "AskUserQuestion", {"questions": [{"question": "Which function <first>?", "header": "?", "options": [{"label": "The first"}, {"label": "The last"}]}]})
expect(wait(lambda: mark() == "▂▄▆▃▁ api asks", 5), f"the mark says who is waiting: {mark()!r}")
expect(wait(lambda: told()[-1][0] == "show", 3) and told()[-1][1] == "api asks" and "Which function &lt;first&gt;?" in told()[-1][2] and "1. The first" in told()[-1][2], f"and a notification says what: {told()[-1:]}")
time.sleep(0.8)
reply()
expect(wait(lambda: "→ api: " in mark(), 10) and "Esc stops it" in mark(), f"what was heard shows first: {mark()!r}")
expect(asks.poll() is None, "while the agent still waits")
key("Escape", True)
key("Escape", False)
time.sleep(2.2)
expect(asks.poll() is None, "Esc stops it")
reply()
expect(wait(lambda: asks.poll() is not None, 14) and "engine.py" in asks.stdout.read(), "said again, it gets there")
expect(wait(lambda: told()[-1][0] == "close", 3), "and the notification goes away")
expect(box.read_text() == before, "the text box has had none of it")

push = hook("api", "Bash", {"command": "git push --force"})
expect(wait(lambda: told()[-1][0] == "show", 5) and "git push --force" in told()[-1][2] and "Allow it in its terminal" in told()[-1][2], f"a command is shown word for word: {told()[-1][2]!r}")
time.sleep(0.8)
reply(0.6, "Return")
time.sleep(0.5)
expect(push.poll() is None and "terminal" in mark(), f"no key allows it here: {mark()!r}")
push.terminate()
expect(wait(lambda: "asks" not in mark(), 5), "answered in the terminal, the mark goes back to normal")
codex = hook("docs", "Bash", {"command": "git push"}, "codex")
expect(wait(lambda: codex.poll() is not None, 5) and codex.stdout.read() == "", "Codex gets its own prompt back at once")

# --- the desktop app takes over --------------------------------------------------------------------------------
app = subprocess.Popen([bin_ / "sotto-desktop", "run", "--hidden"], env=env, stderr=open(tmp / "log2", "w"))
expect(wait(lambda: engine.poll() is not None, 10), "the desktop app takes over from the engine")
expect(wait(lambda: "Sotto Desktop" in sotto("--version").stdout.split("\n", 1)[1], 12), "and the same commands talk to it")
time.sleep(3)
print(f"     {memory(app)} MB of memory for the app, at rest", flush=True)
second = subprocess.run([bin_ / "sotto-engine"], env=env, timeout=20)
expect(second.returncode == 0 and "Sotto Desktop" in sotto("--version").stdout, "a second engine sees that, and leaves")
expect("Close it there" in sotto("stop").stderr and app.poll() is None, "sotto stop doesn't close somebody's window")
conforms("the desktop app")
expect((tmp / "sotto/app.json").exists(), "it says where it is, for when it isn't running")
app.terminate()
app.wait(10)

# --- partners of another age -----------------------------------------------------------------------------------
old = os.environ.get("SOTTO_TEST_OLD")  # the folder of a checkout from before the split
if old:
    theirs, now, env = [sys.executable, "-m", "sotto"], env, {**env, "PYTHONPATH": old, "PYTHONSAFEPATH": "1"}  # what isn't theirs is started with `now`
    engine = subprocess.Popen([bin_ / "sotto-engine", "--stay"], env=now, stderr=subprocess.DEVNULL)
    wait(lambda: mark(), 10)
    asks = subprocess.Popen([*theirs, "hook", "claude-code"], env=env, cwd=tmp / "api", stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    asks.stdin.write(json.dumps({"session_id": "x", "transcript_path": "/nowhere", "cwd": str(tmp / "api"), "hook_event_name": "PermissionRequest", "tool_name": "AskUserQuestion",
                                 "tool_input": {"questions": [{"question": "Which?", "header": "?", "options": []}]}}))
    asks.stdin.close()
    wait(lambda: "asks" in mark(), 6)
    time.sleep(0.8)
    reply()
    expect(wait(lambda: asks.poll() is not None, 14) and "engine.py" in asks.stdout.read(), "an older command with this engine: an agent gets its answer")
    expect("read_selection" in sotto("recap", cli=theirs, cwd=tmp / "api").stdout, "and recap works")
    hello = '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search_dictations","arguments":{"query":"engine"}}}\n'
    got = json.loads(json.loads(sotto("mcp", cli=theirs, input=hello).stdout)["result"]["content"][0]["text"])
    expect(set(got["dictations"][0]) == {"when", "app", "text"}, "and an agent sees exactly what it saw before")
    sotto("stop")
    engine.wait(10)
    app = subprocess.Popen([*theirs, "run", "--hidden"], env=env, stderr=subprocess.DEVNULL)
    expect(wait(lambda: state.exists(), 12), "an older app runs")
    time.sleep(1)
    who = sotto("--version").stdout
    expect("from before it told its version" in who, f"the new command sees its age: {who.splitlines()[-1]!r}")
    asks = hook("api", "AskUserQuestion", {"questions": [{"question": "Which?", "header": "?", "options": []}]})
    time.sleep(2)
    reply()
    expect(wait(lambda: asks.poll() is not None, 14) and "engine.py" in asks.stdout.read(), "an agent gets its answer from it")
    expect("read_selection" in sotto("recap", cwd=tmp / "api").stdout, "recap works")
    r = sotto("words")
    expect(r.returncode == 1 and "newer Sotto Desktop" in r.stderr, f"what it can't do is said in one line: {r.stderr.strip()!r}")
    app.terminate()
    app.wait(10)

listener.terminate()
text.terminate()
print(f"{len(failures)} failures" if failures else "all good")
if failures:
    print("\n".join(line for f in ("log", "log2") if (tmp / f).exists() for line in (tmp / f).read_text().splitlines() if "portal" not in line)[-3000:])
sys.exit(bool(failures))
