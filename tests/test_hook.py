"""What the engine makes of what agents say about where they are, and what it says itself."""
import os
import subprocess
import sys
import time

import pytest
from sotto_cli import presence as reader

from sotto import presence, project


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


def test_over_ssh_the_names_come_along(repo):
    from sotto_cli import project as names
    project.tell("1", "/not/here", names=names.read(repo("far", "engine.py")))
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


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_is_the_agent_in_front():
    """Then its mark is in view: no pill, and no notification."""
    import pty
    pid, fd = pty.fork()
    if not pid:
        os.execvp("sh", ["sh"])
    os.write(fd, b"sleep 9\n")
    time.sleep(0.4)
    here = f"/proc/{pid}/fd/0"
    tty = os.readlink(here)
    assert not project.agent_in_front(os.getpid())
    project.tell("1", "/work", terminal=tty)
    assert project.agent_in_front(os.getpid()) and project.agent_in_front(os.getpid(), tty) and project.live()
    assert not project.agent_in_front(os.getpid(), "/dev/pts/9999")
    os.kill(pid, 9)
    os.waitpid(pid, 0)
    os.close(fd)


def test_presence(tmp_path, monkeypatch):
    for module in (presence, reader):
        monkeypatch.setattr(module, "FILE", tmp_path / "x/state")
    monkeypatch.setattr(presence, "_said", "")
    assert reader.now() == ("", "")
    for state, word in {"idle": "ready", "recording": "listening", "processing": "tidying up", "notice": "ready"}.items():
        presence.tell(state, "/tmp/door")
        assert reader.now() == (word, reader.MARK if word == "ready" else f"{reader.MARK} {word}") and reader.door() == "/tmp/door"
    presence.tell("idle", shown="▂▄▆▃▁ → api: Run\nthe \x1b[2Jtests")
    assert reader.now() == ("ready", "▂▄▆▃▁ → api: Runthe [2Jtests") and reader.door() == "/tmp/door"
    assert sys.platform == "win32" or presence.FILE.stat().st_mode & 0o777 == 0o600
    presence.FILE.unlink()
    presence.alive()
    assert reader.now()[0] == "ready"
    presence.gone()
    assert not presence.FILE.exists()
