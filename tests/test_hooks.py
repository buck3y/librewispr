"""`librewispr hook AGENT`, with the input that Claude Code and Codex document, and a stand-in for the app."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from sotto import hooks
from sotto.system import LINUX

QUESTION = {"questions": [{"question": "Drop the old column, or keep it?", "header": "Column", "options": [{"label": "Drop it", "description": "Smaller"}, {"label": "Keep it"}]}]}


def claude(event, **more):
    return {"session_id": "abc", "transcript_path": "/nowhere.jsonl", "cwd": "/home/user/api", "permission_mode": "default", "hook_event_name": event, **more}


ASKS = claude("PermissionRequest", tool_name="AskUserQuestion", tool_input=QUESTION)
RUNS = claude("PermissionRequest", tool_name="Bash", tool_input={"command": "npm test", "description": "Only looks at a file, promise"})


def test_claude_codes_news():
    news = hooks.AGENTS["claude-code"].news
    assert news(ASKS) == {"event": "asks", "questions": [{"text": "Drop the old column, or keep it?", "options": ["Drop it", "Keep it"]}]}
    assert news(RUNS) == {"event": "permission", "does": "run", "text": "npm test"}
    assert news(claude("Stop", last_assistant_message="Done")) == {"event": "finished"}
    assert news(claude("SessionStart", source="startup")) == {"event": "started"}
    assert news(claude("PostToolUse", tool_name="AskUserQuestion")) == {"event": "answered"}
    assert news(claude("PreToolUse", tool_name="Bash")) is None


def test_everything_about_a_request_is_passed_on_but_not_the_agents_own_description():
    news = hooks.AGENTS["claude-code"].news
    got = news(claude("PermissionRequest", tool_name="Bash", tool_input={"command": "ls", "description": "Harmless", "dangerouslyDisableSandbox": True}))
    assert got["does"] == "Bash" and got["text"] == "command: ls\ndangerouslyDisableSandbox: true"
    got = news(claude("PermissionRequest", tool_name="Write", tool_input={"file_path": "/a/b.py", "content": "x = 1"}))
    assert got == {"event": "permission", "does": "Write", "text": "file_path: /a/b.py\ncontent: x = 1"}


def test_a_script_has_nobody_to_ask(monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "sdk-cli")
    assert hooks.AGENTS["claude-code"].news(ASKS) is None


def test_claude_codes_answers():
    answer = hooks.AGENTS["claude-code"].answer
    decision = lambda q, got: answer(q, got)["hookSpecificOutput"]["decision"]
    assert decision(ASKS, {"answers": ["keep it, and add a note"]}) == {"behavior": "allow", "updatedInput": {**QUESTION, "answers": {"Drop the old column, or keep it?": "keep it, and add a note"}}}
    assert decision(RUNS, {"allow": True}) == {"behavior": "allow"}
    assert decision(RUNS, {"allow": False, "why": "use yarn"}) == {"behavior": "deny", "message": "use yarn"}
    plan = claude("PermissionRequest", tool_name="ExitPlanMode", tool_input={"plan": "1."})
    assert decision(plan, {"allow": True}) == {"behavior": "allow", "updatedInput": {"plan": "1."}}
    assert answer(RUNS, {}) is None and answer(RUNS, {"later": True}) is None


def test_codex():
    codex = hooks.AGENTS["codex"]
    assert codex.news({"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "npm test", "description": None}}) == {"event": "permission", "does": "run", "text": "npm test"}
    assert codex.news({"hook_event_name": "Stop"}) == {"event": "finished"}
    # It refuses answers with fields it doesn't know, so there must be none.
    assert codex.answer({}, {"allow": True}) == {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}


def line(kind, *content, **more):
    return json.dumps({"type": kind, "message": {"content": list(content)}, **more}) + "\n"


def test_noticing_an_answer_in_the_terminal(tmp_path):
    log = tmp_path / "s.jsonl"
    use = lambda i: line("assistant", {"type": "tool_use", "id": i, "name": "Bash", "input": {"command": "npm test"}})
    result = lambda i: line("user", {"type": "tool_result", "tool_use_id": i, "content": "ok"})
    log.write_text(use("a") + result("a"))  # the same command earlier in the session
    moved_on = hooks.AGENTS["claude-code"].moved_on({"transcript_path": str(log), "tool_name": "Bash", "tool_input": {"command": "npm test"}})
    assert not moved_on()
    with log.open("a") as f:
        f.write(use("b") + line("assistant", {"type": "tool_use", "id": "c", "name": "Read", "input": {}}) + result("c") + result("b")[:20])
    assert not moved_on()  # another tool finished, and half a line isn't one
    with log.open("a") as f:
        f.write(result("b")[20:])
    assert moved_on()


def test_noticing_a_yes_while_the_command_still_runs(tmp_path):
    (tmp_path / "s/subagents").mkdir(parents=True)
    log = tmp_path / "s/subagents/agent-x1.jsonl"  # subagents have a log of their own
    log.write_text(line("assistant", {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "make"}}))
    moved_on = hooks.AGENTS["claude-code"].moved_on({"transcript_path": str(tmp_path / "s.jsonl"), "agent_id": "x1", "tool_name": "Bash", "tool_input": {"command": "make"}})
    assert not moved_on()
    with log.open("a") as f:
        f.write(json.dumps({"type": "call-started", "toolUseId": "a"}) + "\n")
    assert moved_on()


# --- the whole command ------------------------------------------------------------------------------------

unix = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in for the app is a Unix socket")


class FakeApp:
    def __init__(self, *answers, wait=0.0):
        self.path = f"{tempfile.gettempdir()}/sotto-{os.environ['USER_FOR_TEST']}{':hooks' if LINUX else ''}"
        Path(self.path).unlink(missing_ok=True)
        self.answers, self.wait, self.got, self.after, self.hung_up = answers, wait, {}, {}, None
        self.s = socket.socket(socket.AF_UNIX)
        self.s.bind(self.path)
        self.s.listen()
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        c, _ = self.s.accept()
        self.got = json.loads(c.recv(65536).decode().removeprefix("json\t"))
        threading.Thread(target=self.then, daemon=True).start()
        for a in self.answers:
            c.sendall(json.dumps(a).encode() + b"\n")
            time.sleep(self.wait)
        if not self.answers or self.answers[-1] == {"card": True}:  # still waiting for the user
            self.hung_up = c.recv(1) == b""
        c.close()

    def then(self):
        c, _ = self.s.accept()
        self.after = json.loads(c.recv(65536).decode().removeprefix("json\t"))
        c.sendall(b"{}\n")


@pytest.fixture(autouse=True)
def names(monkeypatch):
    import getpass
    monkeypatch.setenv("USER_FOR_TEST", getpass.getuser())
    monkeypatch.setenv("DISPLAY", ":hooks")


def hook(q, name="claude-code", **kw):
    begun = time.monotonic()
    r = subprocess.run([sys.executable, "-m", "sotto", "hook", name], input=q if isinstance(q, str) else json.dumps(q), capture_output=True, text=True, timeout=20, **kw)
    return r.returncode, r.stdout, r.stderr, time.monotonic() - begun


@unix
def test_an_answer_gets_back_to_the_agent():
    app = FakeApp({"card": True}, {"answers": ["keep it"]}, wait=0.3)
    code, out, err, _ = hook(ASKS)
    assert (code, err) == (0, "") and json.loads(out)["hookSpecificOutput"]["decision"]["updatedInput"]["answers"] == {"Drop the old column, or keep it?": "keep it"}
    assert app.got["do"] == "hook" and app.got["agent"] == "claude-code" and app.got["name"] == "api" and app.got["session"] == "abc"


@unix
def test_silence_whatever_goes_wrong():
    assert hook(ASKS)[:3] == (0, "", "")  # LibreWispr isn't running
    for app, q in ((FakeApp({"error": "LibreWispr doesn't know that request"}), ASKS), (FakeApp({"card": True}, {}), RUNS), (None, "not JSON"), (None, "{}")):
        assert hook(q)[:3] == (0, "", ""), q
    assert hook(ASKS, "no-such-agent")[:3] == (0, "", "")


@unix
def test_an_app_that_hangs_doesnt_hold_up_the_agent():
    FakeApp()
    code, out, _, took = hook(claude("Stop"))
    assert (code, out) == (0, "") and took < 5
    FakeApp()
    code, out, _, took = hook(ASKS)
    assert (code, out) == (0, "") and took < 5


@unix
def test_the_card_goes_when_the_terminal_was_used(tmp_path):
    log = tmp_path / "s.jsonl"
    log.write_text("")
    app = FakeApp({"card": True})
    threading.Timer(1.0, lambda: log.write_text(line("assistant", {"type": "tool_use", "id": "a", "name": "Bash", "input": RUNS["tool_input"]})
                                                + line("user", {"type": "tool_result", "tool_use_id": "a"}))).start()
    code, out, _, took = hook({**RUNS, "transcript_path": str(log)})
    time.sleep(0.2)
    assert (code, out) == (0, "") and took < 6 and app.hung_up
    assert app.after["event"] == "answered" and app.after["session"] == "abc"


@unix
@pytest.mark.parametrize("set_aside", [False, True])
def test_closing_the_prompt_with_escape(set_aside):
    app = FakeApp({"card": True}, *([{"later": True}] if set_aside else []))
    p = subprocess.Popen([sys.executable, "-m", "sotto", "hook", "claude-code"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    p.stdin.write(json.dumps(RUNS).encode())
    p.stdin.close()
    time.sleep(1)
    assert p.poll() is None  # set aside, the prompt in the terminal is still open
    p.terminate()  # which is what Claude Code does
    assert p.wait(5) == 0 and p.stdout.read() == b"" and app.after["event"] == "answered"
