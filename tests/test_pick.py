"""Pick mode: what is under the pointer, with the mouse and with the keyboard."""
import pytest
from PySide6.QtCore import QPointF, Qt

from sotto.pick import Picker, box, under

WINDOWS = [{"id": 1, "app": "zoom", "title": "Zoom Meeting", "rect": (100, 100, 300, 200)}, {"id": 2, "app": "firefox", "title": "A film", "rect": (50, 50, 700, 500)}]


class Desktop:
    def composited(self):
        return True

    def overlay(self, i):
        pass


@pytest.fixture
def picker():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    p = Picker(Desktop(), lambda w: w.get("title") or "This screen")
    p.got = []
    p.chosen.connect(p.got.append)
    p.left.connect(lambda: p.got.append(None))
    p.open([dict(w) for w in WINDOWS])
    yield p
    p.leave()
    app.processEvents()


def test_the_topmost_window_counts():
    assert under(150, 150, WINDOWS)["id"] == 1 and under(60, 60, WINDOWS)["id"] == 2 and under(10, 10, WINDOWS) is None
    assert under(400, 150, WINDOWS)["id"] == 2, "the right edge is no longer part of it"
    assert box(QPointF(50, 90), QPointF(10, 20)) == (10, 20, 40, 70), "dragged up and to the left"


def test_pointing_and_clicking(picker):
    cover = picker.covers[0]
    picker.point(cover, QPointF(150, 150), False)
    assert picker.hot["id"] == 1 and picker.words == "Zoom Meeting: click to take notes" and not picker.got
    picker.point(cover, QPointF(5, 5), False)
    picker.release(cover, QPointF(5, 5))
    assert picker.hot == {} and picker.is_open, "a click on the desktop chooses nothing"
    picker.press(cover, QPointF(60, 60))
    assert not picker.got, "when the button comes up, not before"
    picker.release(cover, QPointF(60, 60))
    assert [g["id"] for g in picker.got] == [2] and not picker.is_open


def test_by_keyboard(picker):
    picker.point(picker.covers[0], QPointF(5, 5), False)
    for key, want in ((Qt.Key.Key_Tab, 1), (Qt.Key.Key_Tab, 2), (Qt.Key.Key_Right, 1), (Qt.Key.Key_Left, 2)):
        picker.key(key)
        assert picker.hot["id"] == want
    picker.key(Qt.Key.Key_1)
    assert picker.mode == "screen" and picker.hot["area"] == "screen"
    picker.key(Qt.Key.Key_2)
    picker.key(Qt.Key.Key_Tab)
    picker.key(Qt.Key.Key_Return)
    assert picker.got[0]["id"] in (1, 2) and not picker.is_open
    picker.open(WINDOWS)
    picker.key(Qt.Key.Key_Escape)
    assert picker.got[-1] is None and not picker.is_open


def test_dragging_a_rectangle(picker):
    cover = picker.covers[0]
    picker.key(Qt.Key.Key_3)
    assert picker.mode == "selection" and picker.hot == {}
    picker.press(cover, QPointF(200, 200))
    picker.point(cover, QPointF(210, 230), True)
    picker.release(cover, QPointF(210, 230))
    assert picker.is_open and not picker.got, "too small to be meant"
    picker.press(cover, QPointF(400, 300))
    picker.point(cover, QPointF(120, 100), True)
    picker.release(cover, QPointF(120, 100))
    assert picker.got == [{"area": "selection", "rect": (120, 100, 280, 200)}]
