"""The engine without a window: when it says something, and when it ends."""
import time
from types import SimpleNamespace

import pytest

from test_cards import q  # noqa: F401
from test_strict import ASKS

from sotto import headless, project


class Notes:
    def __init__(self):
        self.up = {}

    def show(self, key, title, body, whole):
        self.up[key] = (title, body, whole)

    def close(self, key):
        self.up.pop(key, None)


@pytest.fixture
def h(q, monkeypatch):  # noqa: F811
    q.strict = True
    front = {"terminal": True, "pid": 1}
    q.engine.desktop = SimpleNamespace(focused=lambda: front)
    h = SimpleNamespace(cards=q, engine=q.engine, notifier=Notes(), _announced={}, stay=False, _last=time.monotonic(), qt=SimpleNamespace(quit=lambda: h.__dict__.update(ended=True)), ended=False,
                        notes=SimpleNamespace(active=False, waiting=0))
    q.engine.pending = []
    for name in ("_news", "_announce", "_told", "_rest", "_used"):
        setattr(h, name, getattr(headless.Headless, name).__get__(h))
    q.changed.connect(h._news)
    monkeypatch.setattr(project, "agent_in_front", lambda pid, terminal="": terminal == "/dev/pts/7")
    return h


def test_a_notification_only_when_they_are_somewhere_else(h):
    h.cards.news({**ASKS, "terminal": "/dev/pts/3", "questions": [{"text": "Keep it?"}, {"text": "Sure?"}]}, lambda got: None)
    assert [t[0] for t in h.notifier.up.values()] == ["api asks"]
    card = h.cards._cards[0]
    h.cards._answer(card, "Yes")
    assert [t[1].split("\n")[0] for t in h.notifier.up.values()] == ["Sure?"]  # the next question takes its place
    h.cards.drop(card)
    assert not h.notifier.up
    card = h.cards.news({**ASKS, "terminal": "/dev/pts/7", "event": "permission", "does": "run", "text": "npm test"}, lambda got: None)
    assert not h.notifier.up and card.told  # they are looking at it


def test_only_a_notification_that_came_up_counts(h):
    card = h.cards.news({**ASKS, "terminal": "/dev/pts/3", "event": "permission", "does": "run", "text": "npm test"}, lambda got: None)
    assert not card.told
    (key, (*_, whole)), = h.notifier.up.items()
    h._told(key, whole)
    assert card.told


def test_it_ends_when_nobody_needs_it(h, monkeypatch):
    monkeypatch.setattr(project, "live", lambda *a: False)
    h._rest()
    assert not h.ended
    h._last -= headless.REST_S + 1
    card = h.cards.news({**ASKS, "questions": [{"text": "Keep it?"}]}, lambda got: None)
    h._rest()
    assert not h.ended  # somebody waits for an answer
    h.cards.drop(card)
    monkeypatch.setattr(project, "live", lambda *a: True)
    h._rest()
    assert not h.ended  # an agent is open
    monkeypatch.setattr(project, "live", lambda *a: False)
    h.stay = True
    h._rest()
    assert not h.ended
    h.stay = False
    h._rest()
    assert h.ended
