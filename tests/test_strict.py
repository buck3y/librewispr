"""Without a window there is no card to look at, so more has to be said before anything happens: what was heard is shown for a moment, and a yes counts for less."""
import pytest

from test_cards import pump, q  # noqa: F401


ASKS = {"do": "hook", "event": "asks", "agent": "claude-code", "session": "1", "pane": "p", "folder": "/work/api", "name": "api", "ask": "1", "hides": False}


@pytest.fixture
def s(q):  # noqa: F811
    q.strict = True
    return q


def wants(s, command, told=True, hides=False, **more):
    got = []
    card = s.news({**ASKS, "event": "permission", "does": "run", "text": command, "hides": hides, **more}, got.append)
    card.told = told
    s.settle(card)
    s.view
    return card, got


def test_an_answer_is_shown_first_and_can_be_stopped(s):
    s._stop.setInterval(80)
    got = []
    s.news({**ASKS, "questions": [{"text": "Keep it?", "options": ["Keep it", "Drop it"]}]}, got.append)
    s.say("Drop it.")
    assert not got and s.view["who"] == "→ api" and s.view["text"] == "Drop it" and s.sending
    s.stop()  # Esc
    pump(s, 0.15)
    assert not got and s.waiting() == ["api"]  # it is still asked
    s.say("Keep it.")
    pump(s, 0.15)
    assert got == [{"answers": ["Keep it"]}] and not s.waiting()


def test_a_yes_is_enough_for_a_harmless_command_that_could_be_read(s):
    card, got = wants(s, "npm test")
    s.say("Yes.")
    pump(s, 0.1)
    assert got[0]["allow"] is True


@pytest.mark.parametrize("command,told", [("npm test", False), ("git push", True), ("npm test && rm -rf build", True), ("cat " + "a/" * 40 + "b.py", True), ("ls\nls", True)])
def test_everything_else_is_allowed_in_its_terminal(s, command, told):
    card, got = wants(s, command, told)
    s.say("Yes.")
    pump(s, 0.1)
    assert not got and "terminal" in s.engine.said[-1] and s.waiting() == ["api"]


def test_the_key_allows_nothing(s):
    card, got = wants(s, "npm test")
    s.view
    s.allow()
    assert not got and "terminal" in s.engine.said[-1]


def test_no_is_always_understood(s):
    card, got = wants(s, "git push", told=False)
    s.say("No, use a branch.")
    pump(s, 0.1)
    assert got[0]["allow"] is False and "branch" in got[0]["why"]


def test_an_agent_that_hides_its_prompt_gets_it_back(s):
    """Codex only shows its own once the hook has let go."""
    card, got = wants(s, "git push", hides=True)
    assert got == [{"later": True}] and s.waiting() == ["api"]
    s.drop(card)
    assert s.waiting() == ["api"]
    s.news({**ASKS, "event": "finished", "ask": ""}, got.append)
    assert s.waiting() == []
    card, got = wants(s, "npm test", hides=True)
    assert not got  # a word can be enough here, so it waits for one


def test_what_a_notification_says(s):
    card, _ = wants(s, "git push --force")
    title, body, whole = s.in_words(card)
    assert title == "api wants to run a command" and body.startswith("git push --force\n") and "terminal" in body and not whole
    card, _ = wants(s, "npm test", ask="2")
    assert s.in_words(card)[2] and "say yes or no" in s.in_words(card)[1]
    card = s.news({**ASKS, "ask": "3", "questions": [{"text": "Which?", "options": ["One", "Two"]}]}, lambda got: None)
    assert s.in_words(card)[:2] == ("api asks", "Which?\n1. One\n2. Two\nHold Alt + Right Ctrl and answer")


def test_cards_are_as_they_were_with_a_window(q):  # noqa: F811
    got = []
    q.news({**ASKS, "questions": [{"text": "Keep it?"}]}, got.append)
    q.say("Keep it.")
    assert got == [{"answers": ["Keep it."]}]  # at once
