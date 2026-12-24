"""Names of agents, and the commands that terminals are given."""
import json

import pytest

from sotto import route


@pytest.fixture
def ran(monkeypatch):
    calls, answers = [], {}

    def run(name, *args, stdin=None):
        calls.append((name, *args, *([stdin] if stdin is not None else [])))
        return answers.get((name, args[0]), answers.get((name, *args[:2]), (True, "")))
    monkeypatch.setattr(route, "_run", run)
    monkeypatch.setattr(route.time, "sleep", lambda s: None)
    return calls, answers


HERDR = {"result": {"agents": [{"agent": "claude", "agent_status": "blocked", "cwd": "/p/api", "pane_id": "w1:p1"},
                               {"agent": "codex", "name": "docs", "agent_status": "idle", "cwd": "/p/web", "pane_id": "w1:p2"}, {"agent_status": "unknown", "pane_id": "w1:p3"}]}}
TMUX = "/tmp/t/default:%1\tclaude\tclaude\t/p/api\n/tmp/t/default:%2\tbash\tbash\t/p\n/tmp/t/default:%3\tcodex\ttests\t/p/web\n"


def test_who_is_running(ran):
    ran[1].update({("herdr", "agent", "list"): (True, json.dumps(HERDR)), ("tmux", "list-panes"): (True, TMUX)})
    assert [(a.name, a.kind, a.pane, a.waiting) for a in route.agents()] == [
        ("api", "claude", "herdr:w1:p1", True), ("docs", "codex", "herdr:w1:p2", False), ("api", "claude", "tmux:/tmp/t/default:%1", None), ("tests", "codex", "tmux:/tmp/t/default:%3", None)]


def test_nothing_installed_or_an_unknown_version(ran):
    ran[1].update({("herdr", "agent", "list"): (True, "{}"), ("tmux", "list-panes"): (False, "")})
    assert route.agents() == []


def test_tmux_gets_the_words_and_then_enter(ran):
    calls, answers = ran
    answers[("tmux", "list-panes")] = (True, TMUX)
    api = route.agents()[0]
    calls.clear()
    assert route.send(api, "run the tests;\nkill-server") == ""
    assert [c[1] for c in calls] == ["list-panes", "if-shell", "load-buffer", "paste-buffer", "send-keys"]
    assert calls[2][-1] == "run the tests; kill-server" and calls[-1][-1] == "Enter" and "%1" in calls[-1]


def test_words_never_reach_a_shell_where_the_agent_was(ran):
    calls, answers = ran
    answers[("tmux", "list-panes")] = (True, TMUX)
    api = route.agents()[0]
    answers[("tmux", "list-panes")] = (True, TMUX.replace("claude\tclaude", "bash\tbash"))
    calls.clear()
    assert "isn't running" in route.send(api, "delete everything")
    assert [c[1] for c in calls] == ["list-panes"]


def test_herdr_refuses_while_a_question_is_open(ran):
    calls, answers = ran
    answers.update({("herdr", "agent", "list"): (True, json.dumps(HERDR)), ("herdr", "agent", "prompt"): (False, '{"error":{"code":"agent_blocked"}}')})
    api = route.Herdr().agents()[0]
    assert route.send(api, "--wait for it") == "api is waiting for an answer"
    assert calls[-1] == ("herdr", "agent", "prompt", "w1:p1", "--", "--wait for it")


def test_an_agents_own_name(ran, monkeypatch):
    assert route.my_pane() == "" and route.my_name("/p/shop") == "shop"
    ran[1][("tmux", "list-panes")] = (True, TMUX)
    monkeypatch.setenv("TMUX", "/tmp/t/default,123,0")
    monkeypatch.setenv("TMUX_PANE", "%3")
    assert route.my_pane() == "tmux:/tmp/t/default:%3" and route.my_name("/p/web") == "tests"
