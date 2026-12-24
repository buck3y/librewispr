"""What a paste leaves behind: on the clipboard, and before the next words. The clipboard here is a stand-in. The real one: tests/tools/platform_e2e.py."""
import pytest
from PySide6.QtCore import QMimeData, QTimer
from PySide6.QtGui import QClipboard

from sotto import app, engine


class Board:
    """A clipboard that belongs to this program, as on X11 after a paste."""
    Mode = QClipboard.Mode

    def __init__(self):
        self.on = {self.Mode.Clipboard: QMimeData(), self.Mode.Selection: QMimeData()}

    def setMimeData(self, data, mode=QClipboard.Mode.Clipboard):
        self.on[mode] = data

    def mimeData(self, mode=QClipboard.Mode.Clipboard):
        return self.on[mode]

    def text(self, mode=QClipboard.Mode.Clipboard):
        return self.on[mode].text()

    def clear(self):
        self.on[self.Mode.Clipboard] = QMimeData()

    def ownsClipboard(self):
        return True


class Desk:
    """One app in front, which fetches what is pasted a moment later."""
    def __init__(self, board):
        self.board, self.pasted, self.enters = board, [], 0
        self.front = {"class": "gedit", "title": "", "terminal": False, "window": 1, "pid": 0}

    def focused(self):
        return self.front

    def read_clipboard(self, found, until):
        found["UTF8_STRING"] = b"OLD"
        return True

    def paste(self, target):
        QTimer.singleShot(20, lambda: self.pasted.append(self.board.text()))

    def press_enter(self):
        self.enters += 1

    def modifiers_down(self):
        return False

    def clicked(self):
        return False

    def clipboard_serial(self):
        return 0

    def key_down(self, _):
        return False

    def shift_down(self):
        return False


@pytest.fixture
def desk(window, monkeypatch):
    w = window()
    board = Board()
    for module in (engine, app):
        monkeypatch.setattr(module, "QGuiApplication", type("App", (), {"clipboard": staticmethod(lambda: board)}))
    w.board, w.desk = board, Desk(board)
    w.engine.desktop = w.desk

    def say(words, **more):
        e, n = w.engine, len(w.desk.pasted)
        s = e._new_session(w.desk.front)
        e.pending.append(s)
        e._on_done(s, {"raw": words, "text": words, "polished": False, **more})
        assert w.wait(lambda: len(w.desk.pasted) > n, 2)
        return w.desk.pasted[-1]
    w.say = say
    return w


def test_what_was_copied_before_comes_back(desk):
    desk.say("Some words.")
    assert desk.board.text() == "Some words." and desk.wait(lambda: desk.board.text() == "OLD", 3)


def test_what_is_copied_in_sottos_own_window_soon_after_stays(desk):
    desk.say("Some words.")
    desk.wait(seconds=0.2)
    desk.hub.copy("NEW")  # the copy button of another dictation
    desk.wait(seconds=1.4)
    assert desk.board.text() == "NEW"


def test_what_could_not_be_typed_soon_after_a_paste_stays_too(desk):
    desk.say("Some words.")
    desk.wait(seconds=0.2)
    desk.engine._leave("The next words.")
    desk.wait(seconds=1.4)
    assert desk.board.text() == "The next words." and not desk.engine._pasting


def test_xterm_pastes_what_is_highlighted_so_that_has_to_be_the_words(desk):
    desk.board.setMimeData(engine.plain("something else that is highlighted"), QClipboard.Mode.Selection)
    desk.say("Some words.")
    assert desk.board.text(QClipboard.Mode.Selection) == "something else that is highlighted"  # nobody else needs it
    desk.desk.front = {**desk.desk.front, "class": "XTerm", "xterm": True}
    desk.say("Some words.")
    assert desk.board.text(QClipboard.Mode.Selection) == "Some words."


def test_a_space_only_where_the_last_words_stand(desk):
    assert desk.say("One.") == "One." and desk.say("Two.") == " Two."
    first, desk.desk.front = desk.desk.front, {**desk.desk.front, "window": 2}  # another window of the same app
    assert desk.say("Three.") == "Three." and desk.say("Four.") == " Four."
    desk.desk.front = first
    assert desk.say("Five.") == "Five."


def test_no_space_after_press_enter(desk):
    desk.say("On my way.", enter=True)
    assert desk.wait(lambda: desk.desk.enters == 1, 2)
    assert desk.say("See you there.") == "See you there."
