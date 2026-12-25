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


def test_an_instruction_about_highlighted_text_waits_for_the_text_before_it(desk, monkeypatch):  # noqa: F811
    """Its Ctrl+C needs the clipboard too. A slow program then got what had been copied before instead of the words."""
    d, board = desk.desk, desk.board
    d.paste = lambda target: engine.QTimer.singleShot(700, lambda: d.pasted.append(board.text()))
    d.owns_primary, d.copy = lambda: False, lambda target: board.setMimeData(engine.plain("what is highlighted"))
    ready(desk, "Some words.")
    assert desk.wait(lambda: board.text() == "Some words.", 2)
    desk.wait(seconds=0.15)
    s = desk.engine._new_session(d.front, True)
    desk.engine._read_selection(s)
    assert desk.wait(s.selected.is_set, 4) and d.pasted == ["Some words."] and s.selection == "what is highlighted"
    assert desk.wait(lambda: board.text() == "OLD", 3) and not desk.engine.working
