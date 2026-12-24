"""The queue: every answer reaches the agent that asked, and nothing dangerous is allowed by a word."""
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtWidgets import QApplication

from sotto import cards, route


class FakeEngine(QObject):
    changed = Signal()
    raisePill = Signal()
    replyLabel, free = "Alt + Right Ctrl", False

    def __init__(self):
        super().__init__()
        self.keys, self.session, self.said, self.reply, self.escape = self, None, [], None, False

    recorder = property(lambda s: s.session)

    def capture_escape(self, on):
        self.escape = on

    def tell(self, message):
        self.said.append(message)

    def offer(self, message, button, do):
        self.said.append(message)

    def cancel(self, silent=False):
        if self.session:
            reply, self.session = self.session.reply, None
            if reply:
                reply({"error": "Cancelled"})

    # what the user does
    def hold(self, reply=True):
        self.session = SimpleNamespace(reply=None)
        if reply:
            self.reply, folder = self.cards.begin()
            self.session.reply = self.reply

    def release(self, words):
        self.session = None
        self.reply({"text": words})


@pytest.fixture
def q(monkeypatch):
    app = QCoreApplication.instance() or QApplication([])
    monkeypatch.setattr(cards, "LOOK_S", -1)  # Windows' clock can stand still for a moment
    monkeypatch.setattr(cards, "STOP_MS", 30)
    monkeypatch.setattr(route, "agents", lambda: list(running))
    monkeypatch.setattr(route, "send", lambda to, words: sent.append((to.name, words)) or "")
    running, sent = [], []
    q = cards.Cards(FakeEngine())
    q.running, q.sent, q.app = running, sent, app

    def say(words):
        q.view  # drawing it is what counts as having seen it
        q.engine.hold()
        q.engine.release(words)
        pump(q, 0.02)
    q.say = say
    return q


def title(q):
    return f"{q.view['who']} {q.view['verb']}".strip()


def pump(q, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        q.app.processEvents()
        time.sleep(0.002)


def asks(q, name, text="Keep it?", options=(), session=None):
    got = []
    q.news({"event": "asks", "name": name, "pane": f"tmux:s:{name}", "session": session or name, "questions": [{"text": text, "options": list(options)}]}, got.append)
    return got


def wants(q, name, does, text, **more):
    got = []
    q.news({"event": "permission", "name": name, "pane": f"tmux:s:{name}", "session": name, "does": does, "text": text, **more}, got.append)
    return got


def agent(name, waiting=False, pane=""):
    return route.Agent(name, "claude", "/p", f"tmux:s:{pane or name}", waiting, "tmux")


def test_everyone_gets_their_own_answer(q):
    api, docs, tests = (asks(q, n) for n in ("api", "docs", "tests"))
    assert title(q) == "api asks" and q.view["next"] == "docs and 1 more"
    q.say("Keep it")
    q.say("Drop it")
    q.say("Whatever")
    assert (api, docs, tests) == ([{"answers": ["Keep it"]}], [{"answers": ["Drop it"]}], [{"answers": ["Whatever"]}])
    assert title(q) == "" and q.engine.said[0] == "Sent to api. 2 more"


def test_answers_that_overtake_each_other(q):
    api, docs = asks(q, "api"), asks(q, "docs")
    q.view
    q.engine.hold()
    first = q.engine.reply
    assert title(q) == "api asks"
    q.engine.session = None  # let go, and it's still being turned into text
    assert title(q) == "docs asks"
    q.engine.hold()
    q.engine.release("For docs")
    first({"text": "For api"})
    assert (api, docs) == ([{"answers": ["For api"]}], [{"answers": ["For docs"]}])


def test_a_late_result_doesnt_change_what_is_being_answered(q):
    api, docs, web = asks(q, "api"), asks(q, "docs", options=["A", "B"]), asks(q, "web", options=["C", "D"])
    q.view
    q.engine.hold()
    first = q.engine.reply
    q.engine.session = None
    q.view
    q.engine.hold()  # for docs, while the words for api are still on their way
    first({"text": "For api"})
    assert title(q) == "docs asks" and api == [{"answers": ["For api"]}]
    q.pick(0)  # a click on what is shown
    assert docs == [{"answers": ["A"]}] and web == [] and q.engine.session is None


def test_a_normal_dictation_isnt_an_answer(q):
    api, docs = asks(q, "api"), asks(q, "docs")
    q.view
    q.engine.hold()
    first = q.engine.reply
    q.engine.session = None
    q.engine.hold(reply=False)  # a normal dictation, straight after
    assert title(q) == "docs asks" and "Listening" not in q.view["hint"]
    first({"text": "For api"})
    q.pick(5)
    assert q.engine.session is not None and docs == []  # and nothing about cards ends it


def test_a_card_that_arrives_or_leaves_while_talking(q):
    api = asks(q, "api")
    q.view
    q.engine.hold()
    docs = asks(q, "docs")
    q.news({"event": "answered", "pane": "tmux:s:api", "session": "api"}, lambda r: None)
    assert title(q) == "api has moved on"
    q.engine.release("Keep it")
    assert docs == [] and api == [{}] and q.engine.said == ["api has moved on. Not sent"]
    q.say("Now for docs")
    assert docs == [{"answers": ["Now for docs"]}]


def test_a_card_that_came_up_just_now_isnt_what_the_key_was_for(q, monkeypatch):
    monkeypatch.setattr(cards, "LOOK_S", 0.7)
    q.running.append(agent("web"))
    got = asks(q, "api")
    q.say("Web, run the tests")
    assert got == [] and title(q) == "→ web"


def test_two_requests_from_the_same_agent(q):
    got = [wants(q, "api", "run", c, ask=c) for c in ("npm test", "npm run build")]
    q.news({"event": "answered", "pane": "tmux:s:api", "session": "api", "ask": "npm test"}, lambda r: None)
    assert got == [[{}], []] and q.view["text"] == "npm run build"
    q.running.append(agent("api", None))
    assert q._is_waiting(q.running[0])
    q.say("Yes")
    assert got[1][0]["allow"] and q._is_waiting(q.running[0]) is False
    kept = wants(q, "api", "run", "ls", ask="1")
    q.news({"event": "answered", "pane": "tmux:s:api", "session": "api"}, lambda r: None)  # only a question can have been answered there
    assert kept == []
    q.news({"event": "finished", "pane": "tmux:s:api", "session": "api"}, lambda r: None)
    assert kept == [{}] and q._is_waiting(q.running[0]) is False


def test_options_and_several_questions(q):
    got = []
    q.news({"event": "asks", "name": "api", "questions": [{"text": "A?", "options": ["Keep it", "Drop it"]}, {"text": "B?", "options": ["Yes", "No"]}]}, got.append)
    q.say("keep it.")
    assert got == [] and q.view["text"] == "B?"
    q.pick(7)
    q.pick(1)
    assert got == [{"answers": ["Keep it", "No"]}]


def test_a_digit_picks_an_answer_and_never_gives_permission(q):
    for does, text in (("run", "npm test"), ("run", "git push"), ("Write", "file_path: a")):
        got = wants(q, "api", does, text)
        q.view
        for n in range(1, 10):
            q.engine.hold()
            q.digit(n)
            q.engine.cancel()
            q.digit(n)
        assert got == []
        q.later()
    got = asks(q, "docs", options=["Keep it", "Drop it"])
    q.view
    q.engine.hold()
    q.digit(3)
    assert got == [] and q.engine.session  # there is no third
    q.digit(2)
    assert got == [{"answers": ["Drop it"]}] and q.engine.session is None
    q.running += [agent("shop", None), agent("web")]
    q.say("Shop, go on")  # it may have a prompt open: that takes Enter
    q.digit(1)
    assert q.view["choices"] == ["Send it anyway"] and q.view["enter"]
    q.later()
    q.say("Go on")
    q.digit(2)  # who is it for?
    assert title(q) == "→ web"


def test_a_digit_or_click_that_comes_too_soon(q, monkeypatch):
    monkeypatch.setattr(cards, "LOOK_S", 0.7)
    got = asks(q, "docs", options=["Keep it", "Drop it"])
    q.view
    q.digit(1)
    q.pick(1)
    q.talk()
    assert got == [] and q.engine.session is None


def test_the_answer_button(q):
    q.engine.answer_hands_free = lambda: q.engine.hold()
    got = asks(q, "docs")
    assert q.view["talk"] and q.view["keys"] == ["Alt", "Right Ctrl"]
    q.talk()
    assert title(q) == "docs asks" and q.engine.session and not q.view["talk"]
    q.engine.release("Keep it")
    assert got == [{"answers": ["Keep it"]}]
    wants(q, "api", "run", "npm test")
    assert q.view["talk"] and not q.view["enter"]
    q.later()
    wants(q, "api", "run", "git push")
    assert not q.view["talk"] and q.view["enter"]


def test_the_resting_pill_remembers_what_was_set_aside(q):
    cards_ = [q.news({"event": "asks", "name": n, "pane": f"tmux:s:{n}", "session": n, "ask": "1", "hides": n == "codex", "questions": [{"text": "?"}]}, lambda r: None) for n in ("api", "docs", "codex")]
    assert q.aside == ""
    q.later()
    assert q.aside == "api is waiting in its terminal"
    q.later()
    q.later()
    assert q.aside == "3 agents are waiting in their terminals"
    q.news({"event": "answered", "pane": "tmux:s:docs", "session": "docs", "ask": "1"}, lambda r: None)
    assert q.aside == "api and codex are waiting in their terminals"
    for c in cards_:
        q.drop(c)  # the hooks have gone. Codex shows its prompt only then
    assert q.aside == "codex is waiting in its terminal"
    q.news({"event": "finished", "pane": "tmux:s:codex", "session": "codex"}, lambda r: None)
    assert q.aside == ""


def test_a_card_that_sticks_out_of_the_screen_allows_nothing(q):
    got = wants(q, "api", "run", "npm test")
    q.shown = False
    q.say("Yes")
    q.engine.hold()
    q.allow()
    assert got == []
    q.shown = True
    q.say("Yes")
    assert got[0]["allow"]


def test_nothing_said_or_cancelled_keeps_the_card(q):
    got = asks(q, "api")
    q.say("")
    q.engine.hold()
    q.engine.cancel()
    assert got == [] and title(q) == "api asks" and q.engine.said == ["Didn't catch that"]


def test_later(q):
    got = asks(q, "api")
    q.later()
    assert got == [{"later": True}] and title(q) == ""
    q.running.append(agent("api", None))
    q.say("Api, run the tests")  # its prompt is still open, and Enter would answer it
    pump(q, 0.1)
    assert q.sent == [] and q.engine.said[-1] == "api is waiting for an answer. Not sent"
    q.news({"event": "answered", "pane": "tmux:s:api", "session": "api"}, lambda r: None)
    q.say("Api, run the tests")
    pump(q, 0.1)
    assert q.sent == [("api", "Run the tests")]


# --- approvals ------------------------------------------------------------------------------------------

def test_a_harmless_command_takes_a_clear_yes(q):
    got = wants(q, "api", "run", "npm test")
    for vague in ("Okay", "Sure", "Yeah go ahead", "Hm"):
        q.say(vague)
    assert got == []
    q.say("Yes.")
    assert got == [{"allow": True, "why": ""}]


def test_no_with_a_reason(q):
    got = wants(q, "api", "run", "npm test")
    q.say("No, use yarn")
    assert got[0]["allow"] is False and "use yarn" in got[0]["why"]


@pytest.mark.parametrize("does,text", [("run", "git push --force"), ("run", "rm -rf build"), ("Write", "file_path: a.py"), ("WebFetch", "url: https://x"), ("mcp__shop__buy", "{}"), ("run", "npm test\u202e")])
def test_a_yes_isnt_enough_for_anything_else(q, does, text):
    got = wants(q, "api", does, text)
    for yes in ("Yes", "Yes, go ahead", "Yes, do it"):
        q.say(yes)
    assert got == []
    q.say("No")
    assert got[0]["allow"] is False


def test_a_key_press_allows_what_the_card_shows(q):
    got = wants(q, "api", "run", "git push")
    assert q.view["text"] == "git push" and q.view["exact"]
    q.engine.hold()
    q.allow()
    assert got == [{"allow": True}] and q.engine.recorder is None


def test_but_not_what_it_cant_show(q):
    for got in (wants(q, "api", "run", "x " * 400), wants(q, "docs", "run", "ls", cut=True)):
        q.view
        q.engine.hold()
        q.allow()
        assert got == [] and "Too long" in q.engine.said[-1]
        q.later()


def test_nor_what_came_up_just_now(q, monkeypatch):
    first, second = wants(q, "api", "run", "npm test"), wants(q, "docs", "run", "git push")
    q.view
    q.news({"event": "finished", "pane": "tmux:s:api", "session": "api"}, lambda r: None)
    monkeypatch.setattr(cards, "LOOK_S", 0.7)
    q.view
    q.engine.hold()
    q.allow()  # meant for the first one
    assert first == [{}] and second == []


def test_a_key_press_is_no_answer_to_a_question(q):
    got = asks(q, "api")
    q.view
    q.engine.hold()
    q.allow()
    assert got == []


# --- "api, run the tests again" ---------------------------------------------------------------------------

def test_to_an_agent_by_name(q):
    q.running += [agent("api"), agent("docs")]
    q.say("API, run the tests again")
    assert (title(q), q.view["text"], q.sending, q.engine.escape) == ("→ api", "Run the tests again", True, True) and q.sent == []
    pump(q, 0.1)
    assert q.sent == [("api", "Run the tests again")] and not q.engine.escape and q.engine.said[-1] == "Sent to api"
    q.say("Fifty per page")  # the last one
    pump(q, 0.1)
    assert q.sent[-1] == ("api", "Fifty per page")


def test_escape_stops_it(q):
    q.running.append(agent("api"))
    q.say("Api, delete everything")
    q.stop()
    pump(q, 0.1)
    assert q.sent == [] and q.engine.said == ["Stopped. Not sent"] and not q.engine.escape


def test_who_is_asked_when_its_unclear(q):
    q.running += [agent("api"), agent("docs")]
    q.say("Run the tests")
    assert q.view["choices"] == ["api", "docs"] and not q.sending
    q.say("Bananas")
    assert q.view["choices"] == ["api", "docs"]
    q.say("Docs.")
    pump(q, 0.1)
    assert q.sent == [("docs", "Run the tests")]


def test_escape_while_saying_who(q):
    q.running += [agent("api"), agent("docs")]
    q.say("Run the tests")
    q.engine.hold()
    q.later()
    assert q.engine.session is None and title(q) == "" and q.sent == []


def test_two_agents_with_one_name(q):
    q.running += [agent("api", pane="/tmp/default:%1"), agent("api", pane="/tmp/default:%2")]
    q.say("Api, go on")
    assert q.view["choices"] == ["api (tmux default:%1)", "api (tmux default:%2)"]


def test_another_name_while_a_card_is_up(q):
    got = asks(q, "docs")
    q.running += [agent("api"), agent("docs", True)]
    q.view
    q.engine.hold()
    pump(q, 0.05)  # until the names are known
    q.engine.release("Api, run the tests")
    assert q.view["choices"] == ["api", "docs"] and got == []
    q.pick(1)
    assert got == [{"answers": ["Api, run the tests"]}]


def test_never_into_an_open_question(q):
    q.running.append(agent("api", True))
    q.say("Api, go on")
    pump(q, 0.1)
    assert q.sent == [] and "waiting for an answer" in q.engine.said[-1]
    q.running[0] = agent("api", None)  # tmux can't tell, and nothing has been heard from it
    q.say("Api, go on")
    pump(q, 0.1)
    assert q.sent == [] and q.view["choices"] == ["Send it anyway"]
    q.later()
    q.news({"event": "started", "pane": "tmux:s:api", "session": "x"}, lambda r: None)
    q.say("Api, go on")
    pump(q, 0.1)
    assert q.sent == [("api", "Go on")]


def test_a_question_that_opens_while_the_message_waits(q):
    q.running.append(agent("api"))
    q.say("Api, go on")
    asks(q, "api")
    pump(q, 0.1)
    assert q.sent == [] and "waiting for an answer" in q.engine.said[-1]


def test_no_agents(q):
    q.say("Api, go on")
    assert q.engine.said == ["No agent found in Herdr or tmux. Not sent"]
