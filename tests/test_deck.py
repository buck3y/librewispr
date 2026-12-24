"""One card at a time above the pill, and what waits underneath."""
import pytest

from sotto import asking, cards, route
from sotto.recall import Answer


@pytest.fixture
def w(window, monkeypatch):
    monkeypatch.setattr(cards, "LOOK_S", 0.05)
    monkeypatch.setattr(route, "agents", lambda: [])
    w = window(history=True)
    w.replies = []
    w.runs = lambda name="docs", words="npm test": w.cards.news({"event": "permission", "does": "run", "text": words, "name": name, "session": name, "ask": "1", "pane": name}, w.replies.append)

    def answer(stage="done"):
        w.asking._card = asking.Asked(stage, "Who has the key?", Answer("Who has the key?", "Mrs. Halloran.", True) if stage == "done" else None)
        w.asking.changed.emit()
    w.answer = answer

    def done():
        w.asking._card.stage, w.asking._card.answer = "done", Answer("?", "Mrs. Halloran.", True)
        w.asking.changed.emit()
    w.done = done
    w.store.add("ask kowalsky", "Ask Kowalsky.", "", 1, 1, False, True)
    return w


def test_the_one_that_came_last(w):
    assert w.deck.top == ""
    w.runs()
    assert w.deck.top == "agent"
    w.answer("listening")
    assert w.deck.top == "answer", "what the user is doing right now"
    w.runs("api")
    assert w.deck.top == "answer" and w.deck.waiting == "docs"
    w.done()
    assert w.deck.top == "answer", "its answer has only just come"
    w.asking.close()
    assert w.deck.top == "agent" and w.deck.waiting == ""


def test_an_agent_that_asks_while_an_answer_is_read_comes_first(w):
    w.answer()
    w.runs()
    assert w.deck.top == "agent" and not w.asking._leave.isActive(), "the answer's time stands still"
    w.wait(seconds=0.1)
    w.cards.later()
    assert w.deck.top == "answer" and w.asking._leave.isActive(), "and it comes back"


def test_what_is_being_typed_stays_on_top(w):
    w.runs(), w.answer()
    w.fix.open()
    assert w.deck.top == "fix"
    w.runs("api"), w.answer("listening")
    assert w.deck.top == "fix"
    w.fix.close()
    assert w.deck.top == "answer"


def test_nobody_allows_what_they_cannot_see(w):
    """Enter with the reply key means the card on the screen. One underneath may say anything."""
    w.fix.open()
    w.runs(words="rm -rf build")
    w.cards.view, w.wait(seconds=0.1)
    w.cards.allow(), w.cards.digit(1)
    assert w.replies == [] and w.cards.view["id"]
    w.fix.close()
    w.cards.view, w.cards.allow()
    assert w.replies == [], "it has only just come into view"
    w.wait(seconds=0.1)
    w.cards.allow()
    assert w.replies == [{"allow": True}]


def test_the_line_on_the_answer_brings_the_agent_up(w):
    w.runs(), w.answer()
    assert w.deck.top == "answer" and w.deck.waiting == "docs"
    w.deck.showAgent()
    assert w.deck.top == "agent"


def test_the_windows_take_turns(w):
    """The real ones."""
    from PySide6.QtCore import QUrl

    from sotto import app
    for name in ("Cards.qml", "AnswerCard.qml"):
        w.qml.load(QUrl.fromLocalFile(str(app.UI / name)))
    agent, answer = w.qml.rootObjects()[-2:]
    for one in (agent, answer):
        one.setProperty("base", 600)
    w.runs(), w.wait()
    assert (agent.isVisible(), answer.isVisible()) == (True, False)
    w.answer(), w.wait()
    assert (agent.isVisible(), answer.isVisible()) == (False, True)
    line = next(c for c in w.items(answer.contentItem()) if c.objectName() == "waiting")
    assert line.property("text") == "docs is waiting for you"
    w.fix.open(), w.wait()
    assert (agent.isVisible(), answer.isVisible()) == (False, False) and not w.cards.shown
    w.fix.close(), w.wait()
    assert answer.isVisible() and not w.complaints
