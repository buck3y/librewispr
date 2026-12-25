"""What is particular to macOS, with stand-ins for its clipboard and its list of allowed apps. The real clipboard: tests/tools/clipboard.py, on GitHub."""
import pytest
from PySide6.QtCore import QMimeData

import fakemac
from sotto import engine


@pytest.fixture
def mac(monkeypatch, tmp_path):
    return fakemac.load(monkeypatch, tmp_path)


@pytest.mark.parametrize("version, page", [("15.7", "Accessibility"), ("26.4", "Accessibility"), ("27.0", "Device Control & Data Access"), ("27.2.1", "Device Control & Data Access"),
                                           ("27.3", "System & App Protection Override"), ("28", "System & App Protection Override")])
def test_the_page_is_called_what_this_mac_calls_it(mac, version, page):
    mac.version, mac.listed, mac.posts = version, False, False
    said = mac.start().permission()
    assert f"macOS calls it {page}." in said
    assert ("Choose Override System Protections. With Choose Apps, the key does nothing" in said) == (page.startswith("System"))
    mac.listed = mac.posts = True
    assert mac.start().permission() == ""


def test_an_update_that_took_the_permission_away(mac, monkeypatch):
    m = mac.start()
    assert m.permission() == "" and m._ALLOWED.read_text() == m.__version__
    mac.listed = mac.posts = False
    assert "Since the update" not in mac.start().permission(), "taken away by hand, so there's nothing to explain"
    m = mac.start()
    m.__version__ = "99.0"
    said = m.permission()
    assert said.startswith("Since the update") and "minus button" in said and "add it again with +" in said and "Accessibility" in said
    mac.version = "27.3"
    m = mac.start()
    m.__version__ = "99.0"
    assert "Choose Override System Protections" in m.permission()
    mac.listed = mac.posts = True
    assert m.permission() == "" and m._ALLOWED.read_text() == "99.0"


def test_somebody_who_comes_from_a_version_that_wrote_nothing_down(mac):
    mac.listed = mac.posts = False
    m = mac.start()
    m._before = True
    assert "If it's in the list already, take LibreWispr out" in m.permission()


def test_allowed_for_some_apps_only(mac):
    """From 27.3 on. macOS says yes when it's asked, but no key ever arrives."""
    mac.version, mac.posts = "27.3", False
    m = mac.start()
    assert "allowed for some apps only" in m.permission() and m._last_allowed() == ""
    mac.listed = False  # taken out of the list
    assert "macOS calls it" in m.permission()
    mac.listed = True  # and added again. macOS only says whether that's enough after a new start
    assert "quit LibreWispr and open it again" in m.permission()
    m._state["works"] = True  # but a key that arrives is proof
    assert m.permission() == ""
    mac.version = "26.4"
    assert mac.start().permission() == "", "before 27.3, there was no such choice"


@pytest.fixture
def desk(mac, window, monkeypatch):
    """The engine with the clipboard of a Mac."""
    w, m = window(), mac.start()
    real = m.Desktop()
    pasted = []

    class Desk:
        put, kept, put_back, clipboard_serial = real.put, real.kept, real.put_back, real.clipboard_serial
        front = {"class": "TextEdit", "title": "", "terminal": False, "window": 1, "pid": 0}
        focused = staticmethod(lambda: Desk.front)
        modifiers_down = clicked = staticmethod(lambda: False)
        key_down = staticmethod(lambda _: False)
        paste = staticmethod(lambda target: engine.QTimer.singleShot(20, lambda: pasted.append(mac.board.items[0].dataForType_("public.utf8-plain-text"))))
    w.engine.desktop, w.pasted, w.mac, w.module = Desk(), pasted, mac, m
    monkeypatch.setattr(engine, "QGuiApplication", type("App", (), {"clipboard": staticmethod(lambda: Qt(mac.board))}))
    return w


class Qt:
    """What Qt sees of it: the usual forms only."""

    def __init__(self, board):
        self.board = board

    def mimeData(self):
        data = QMimeData()
        for item in self.board.items:
            if text := item.forms.get("public.utf8-plain-text"):
                data.setText(text)
        return data

    def setMimeData(self, data, *_):
        self.board.copy({"public.utf8-plain-text": data.text(), "com.trolltech.anymime": b""})


def test_our_words_are_marked_and_what_was_copied_comes_back_as_it_was(desk):
    board = desk.mac.board
    copied = [{"public.utf8-plain-text": "hunter2", "org.nspasteboard.ConcealedType": b"", "com.example.own": b"\0\1"}, {"public.file-url": b"file:///a"}]
    board.copy(*copied)
    desk.engine.paste_text("Some words.")
    assert desk.wait(lambda: board.items and desk.module.TRANSIENT in board.items[0].forms, 2)
    assert list(board.items[0].forms) == ["public.utf8-plain-text", desk.module.TRANSIENT]
    assert desk.wait(lambda: desk.pasted == ["Some words."], 2), "and the words are handed over when somebody asks"
    assert desk.wait(lambda: desk.engine._ours is None, 3), "which is noticed, so it doesn't take the seven seconds"
    assert [i.forms for i in board.items] == copied


def test_when_marking_fails_the_words_arrive_all_the_same(desk, monkeypatch):
    desk.mac.board.copy({"public.utf8-plain-text": "OLD"})
    monkeypatch.setattr(desk.module._Words, "alloc", None)
    desk.engine.paste_text("Some words.")
    assert desk.wait(lambda: desk.pasted == ["Some words."], 2)
