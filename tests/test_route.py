"""Names of agents, and the commands that terminals are given."""
import json

import pytest

from sotto import route


@pytest.fixture
def ran(monkeypatch):
    calls, answers = [], {}

    def run(name, *args, stdin=None):
        if name == "ps":
            return True, PS[args[-1]]
        calls.append((name, *args, *([stdin] if stdin is not None else [])))
        return answers.get((name, args[0]), answers.get((name, *args[:2]), (True, "")))
    monkeypatch.setattr(route, "_run", run)
    monkeypatch.setattr(route.time, "sleep", lambda s: None)
    return calls, answers


HERDR = {"result": {"agents": [{"agent": "claude", "agent_status": "blocked", "cwd": "/p/api", "pane_id": "w1:p1"},
                               {"agent": "codex", "name": "docs", "agent_status": "idle", "cwd": "/p/web", "pane_id": "w1:p2"}, {"agent_status": "unknown", "pane_id": "w1:p3"}]}}
TMUX = "".join("/tmp/t/default:" + "\t".join(row) + "\n" for row in (
    ("%1", "2.1.356", "2.1.356", "/p/api", "/dev/pts/1"), ("%2", "bash", "bash", "/p", "/dev/pts/2"), ("%3", "node", "tests", "/p/web", "/dev/pts/3"), ("%4", "node", "node", "/p/web", "/dev/pts/4")))
PS = {"pts/3": "Ss   -bash\nSl+  node /usr/bin/codex --yolo\n", "pts/4": "Ss   -bash\nS    node /usr/bin/codex\nR+   node server.js\n"}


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
    answers[("tmux", "list-panes")] = (True, TMUX.replace("2.1.356\t2.1.356", "bash\tbash"))
    calls.clear()
    assert "isn't running" in route.send(api, "delete everything")
    assert [c[1] for c in calls] == ["list-panes"]


def test_herdr_refuses_while_a_question_is_open(ran):
    calls, answers = ran
    answers.update({("herdr", "agent", "list"): (True, json.dumps(HERDR)), ("herdr", "agent", "prompt"): (False, '{"error":{"code":"agent_blocked"}}')})
    api = route.Herdr().agents()[0]
    assert route.send(api, "--wait") == "api is waiting for an answer"
    assert calls[-1] == ("herdr", "agent", "prompt", "w1:p1", " --wait")


def test_an_agents_own_name(ran, monkeypatch):
    assert route.my_pane() == "" and route.my_name("/p/shop") == "shop"
    ran[1][("tmux", "list-panes")] = (True, TMUX)
    monkeypatch.setenv("TMUX", "/tmp/t/default,123,0")
    monkeypatch.setenv("TMUX_PANE", "%3")
    assert route.my_pane() == "tmux:/tmp/t/default:%3" and route.my_name("/p/web") == "tests"


API, DOCS, DOCS2, WEB, ANOTHER = (route.Agent(n, "claude", f"/p/{n}", f"tmux:s:%{i}", None) for i, n in enumerate(("api", "docs", "docs-2", "web-shop", "api")))


@pytest.mark.parametrize("said,who,rest", [
    ("API, run the tests again.", API, "Run the tests again."), ("Api. Run the tests.", API, "Run the tests."), ("A P I, run the tests", API, "Run the tests"),
    ("Hey docs, mention the new flag", DOCS, "Mention the new flag"), ("Docs two, stop", DOCS2, "Stop"), ("docs 2, stop", DOCS2, "Stop"), ("Web shop, fix the header", WEB, "Fix the header"),
    ("Webshop fix the header", WEB, "Webshop fix the header"), ("api run the tests", API, "Api run the tests"), ("Docks, mention the flag", DOCS, "Mention the flag"),
    ("Appy, run the tests", API, "Run the tests")])
def test_a_name_at_the_start(said, who, rest):
    assert route.find(said, [API, DOCS, DOCS2, WEB]) == ([who], rest)


def test_without_a_name_its_the_last_one():
    running = [API, DOCS, WEB]
    for said in ("Run the tests again.", "Actually, fifty per page", "No, the other one", "In the end, keep it"):
        assert route.find(said, running, DOCS.pane) == ([DOCS], said)
    assert route.find("Run the tests", running, "tmux:s:%99") == (running, "Run the tests")  # that one is gone: ask
    assert route.find("Run the tests", [API]) == ([API], "Run the tests")
    assert route.find("Run the tests", []) == ([], "Run the tests")


def test_an_unclear_name_is_never_a_guess():
    running = [API, DOCS, WEB]
    assert route.find("Kubernetes, run the tests", running, DOCS.pane)[0] == running  # a name, and none of theirs
    assert route.find("Api, run the tests", [API, DOCS, ANOTHER], DOCS.pane)[0] == [API, ANOTHER]
    one, two = (route.Agent(n, "claude", "/p", f"tmux:s:%{n}", None) for n in ("parser", "parsec"))
    assert route.find("Parses, go on", [one, two, API], API.pane) == ([one, two], "Parses, go on")
    assert route.find("Docs three, go on", [DOCS, DOCS2], DOCS.pane)[0] == [DOCS, DOCS2]
    assert route.find("Docs.", running) == ([DOCS], "Docs.")
