"""What agents tell LibreWispr about where they are, and what it makes of that."""
import io
import json
import os
import subprocess
import sys
import time

import pytest

from sotto import agent, project


@pytest.fixture(autouse=True)
def told():
    project._told.clear()
    yield project._told
    project._told.clear()


@pytest.fixture
def repo(tmp_path):
    def make(name, file):
        folder = tmp_path / name
        folder.mkdir()
        (folder / file).write_text("def read_selection(): pass\n")
        subprocess.run(["git", "init", "-q", str(folder)], check=True)
        return folder
    return make


def hook(monkeypatch, said, *args):
    heard = []
    monkeypatch.setattr(agent, "ask", lambda q, timeout: heard.append(q) or {"text": ""})
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(said if isinstance(said, bytes) else json.dumps(said).encode())))
    assert agent.hook([*args]) == 0
    return heard


@pytest.mark.parametrize("said", [
    {"hook_event_name": "SessionStart", "session_id": "7", "cwd": "/work"},                     # Claude Code, Codex, Gemini, Copilot
    {"hookEventName": "SessionStart", "sessionId": "7", "cwd": "/work"},                        # Grok
    {"hookEventName": "Stop", "conversationId": "7", "cwd": "", "workspacePaths": ["/work"]},   # Antigravity
])
def test_every_agent_says_it_in_its_own_way(monkeypatch, said):
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    q, = hook(monkeypatch, said, "x")
    assert (q["do"], q["agent"], q["id"], q["folder"], q["ended"]) == ("session", "x", "7", "/work", False)
    assert hook(monkeypatch, {**said, "hook_event_name": "SessionEnd", "hookEventName": "SessionEnd"}, "x")[0]["ended"]


@pytest.mark.parametrize("said", [b"", b"not json", b"[]", b'{"cwd": 3}', b"\xff\xfe", {}, {"cwd": ""}])
def test_a_hook_is_quiet_whatever_happens(monkeypatch, capsys, said):
    hook(monkeypatch, said)
    out = capsys.readouterr()
    assert not out.out and not out.err


def test_quiet_and_quick_when_sotto_is_not_running(tmp_path):
    env = {**os.environ, "DISPLAY": ":nothing-here", "TMPDIR": str(tmp_path)}
    start = time.monotonic()
    r = subprocess.run([sys.executable, "-m", "sotto", "hook", "claude"], input='{"cwd": "/work"}', capture_output=True, text=True, env=env)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "") and time.monotonic() - start < 3


def test_over_ssh_the_names_come_along(monkeypatch, repo):
    monkeypatch.setenv("SSH_CONNECTION", "1 2 3 4")
    q, = hook(monkeypatch, {"cwd": str(repo("far", "engine.py")), "session_id": "1"}, "claude")
    q = json.loads(json.dumps(q))
    assert "pass" not in json.dumps(q["names"])  # names, and nothing that is in the files
    project.tell(q["id"], "/not/here", names=q["names"])
    assert project.of_session().fix("open engine dot py and the read selection function") == "open engine.py and the read_selection function"
    assert project.of_session(remote=True)


def test_the_session_used_last_counts(repo):
    a, b = repo("a", "alpha.py"), repo("b", "beta.py")
    project.tell("1", str(a))
    time.sleep(0.02)
    project.tell("2", str(b))
    assert project.of_session().folder == str(b) and project.of_session(remote=True) is None
    time.sleep(0.02)
    project.tell("1", str(a))
    assert project.of_session().folder == str(a)
    project.tell("1", str(a), ended=True)
    assert project.of_session().folder == str(b)
    project.tell("2", str(b), terminal="/dev/pts/no-such-terminal")  # it was closed
    assert sys.platform == "win32" or project.of_session() is None


def test_forgets_old_sessions(told):
    for n in range(70):
        project.tell(str(n), "/work")
    assert len(told) <= 51 and "69" in told


def test_a_terminal_says_it_itself_when_it_can(repo):
    """Only terminals that can't be looked into are asked for: a browser has no session."""
    project.tell("1", str(repo("a", "alpha.py")))
    assert project.of_terminal(0) is None and project.of_terminal(os.getpid()) is None
    assert project.of_terminal(0, told=True) is not None


@pytest.mark.skipif(sys.platform == "win32", reason="no terminals like that")
def test_the_terminal_of_a_hook():
    """Agents run hooks with pipes, without a terminal of their own."""
    import pty
    code = "import subprocess, sys; subprocess.run([sys.executable, '-c', 'from sotto import agent; print(agent._terminal())'], stdin=subprocess.DEVNULL, start_new_session=True)"
    pid, fd = pty.fork()
    if not pid:
        os.execv(sys.executable, [sys.executable, "-c", code])
    said = b""
    while True:
        try:
            chunk = os.read(fd, 1000)
        except OSError:
            break
        if not chunk:
            break
        said += chunk
    os.waitpid(pid, 0)
    assert said.strip().startswith(b"/dev/")


@pytest.mark.skipif(sys.platform == "win32", reason="named pipes have one place")
def test_agents_that_change_the_temporary_folder(tmp_path, monkeypatch):
    """Copilot does, and Codex leaves out DISPLAY. The app writes down where its socket is."""
    import socket
    import tempfile
    import threading

    from sotto import presence
    short = tempfile.TemporaryDirectory(dir="/tmp")  # the name of a socket can't be long
    door = f"{short.name}/door"
    server = socket.socket(socket.AF_UNIX)
    server.bind(door)
    server.listen()

    def answer():
        c, _ = server.accept()
        c.recv(1000)
        c.sendall(b'{"text": "hello"}\n')
        c.close()
    threading.Thread(target=answer, daemon=True).start()
    monkeypatch.setattr(presence, "FILE", tmp_path / "state")
    monkeypatch.setattr(presence, "_said", "")
    monkeypatch.setenv("DISPLAY", ":nothing-here")
    monkeypatch.setattr(agent.tempfile, "gettempdir", lambda: str(tmp_path / "elsewhere"))
    with pytest.raises(agent.NotRunning):
        agent.ask({})
    presence.tell("idle", door)
    assert presence.settled()
    assert agent.ask({"do": "x"}, 5) == {"text": "hello"}
    assert presence.now() == "ready" and presence.door() == door
    short.cleanup()
