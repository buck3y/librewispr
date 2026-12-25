"""One paste after the other: who has the clipboard, when the next may begin, and what is left when something comes in between."""
import pytest

from sotto import engine
from test_paste import desk  # noqa: F401


def ready(w, words, **more):
    """What was said is ready to be typed."""
    s = w.engine._new_session(w.desk.front)
    w.engine.pending.append(s)
    w.engine._on_done(s, {"raw": words, "text": words, "polished": False, **more})
    return s


def test_what_was_copied_comes_back_when_the_next_press_gave_nothing(desk):  # noqa: F811
    ready(desk, "First one.")
    ready(desk, "")
    assert desk.wait(lambda: desk.desk.pasted, 2) and desk.wait(lambda: desk.board.text() == "OLD", 3)
    assert not desk.engine.holding, "or the next thing that is copied would be replaced as well"
