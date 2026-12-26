"""What is particular to macOS, with stand-ins for its clipboard and its list of allowed apps. The real clipboard: tests/tools/clipboard.py, on GitHub."""
import sys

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


@pytest.mark.parametrize("why", ["an error", "macOS says no"])
def test_when_marking_fails_the_words_arrive_all_the_same(desk, monkeypatch, why):
    """macOS did say no while 0.10 was being made: the class didn't say that it can hand something over. No word arrived anywhere, and nothing noticed."""
    desk.mac.board.copy({"public.utf8-plain-text": "OLD"})
    monkeypatch.setattr(desk.module._Words, *(("alloc", None) if why == "an error" else ("protocols", ())))
    desk.engine.paste_text("Some words.")
    assert desk.wait(lambda: desk.pasted == ["Some words."], 2)


KEY = ("com.apple.HIToolbox", "AppleFnUsageType")


def test_the_globe_key_does_nothing_else_while_it_is_the_dictation_key(mac):
    mac.prefs[KEY] = 2
    k = mac.start().KeyWatcher("Alt_R", lambda *a: None)
    assert k.quiet_globe() is None and mac.prefs[KEY] == 2
    k.set_hotkey("Fn")
    said, back = k.quiet_globe()
    assert said == "The globe key no longer opens the emoji window" and mac.prefs[KEY] == 0
    assert k.quiet_globe() is None, "with every other change in the settings"
    k.set_hotkey("Alt_R")
    assert k.quiet_globe() is None and mac.prefs[KEY] == 2, "it is as it was"
    k.set_hotkey("Fn")
    assert k.quiet_globe() and mac.prefs[KEY] == 0
    back()  # Undo
    assert mac.prefs[KEY] == 2
    k = mac.start().KeyWatcher("Fn", lambda *a: None)
    assert k.quiet_globe() is None and mac.prefs[KEY] == 2, "and it isn't done again behind anybody's back"


def test_what_somebody_sets_in_the_settings_of_macos_stays(mac):
    mac.prefs[KEY] = 3
    k = mac.start().KeyWatcher("Fn", lambda *a: None)
    assert k.quiet_globe()[0] == "The globe key no longer starts Apple's dictation"
    mac.prefs[KEY] = 1
    k.set_hotkey("Alt_R")
    k.quiet_globe()
    assert mac.prefs[KEY] == 1
    mac.prefs[KEY] = 0  # chosen by hand, long before
    k.set_hotkey("Fn")
    assert k.quiet_globe() is None
    k.set_hotkey("Alt_R")
    k.quiet_globe()
    assert mac.prefs[KEY] == 0, "so there's nothing to give back"


def test_it_is_said_with_a_way_back(window, monkeypatch):
    w, undone = window(), []
    monkeypatch.setattr(w.engine.keys, "quiet_globe", lambda: ("The globe key no longer opens the emoji window", lambda: undone.append(1)), raising=False)
    w.engine.recorder = object()
    w.hub.set("hotkey", "Fn")
    assert not w.engine.notice, "not while somebody is talking"
    w.engine.recorder = None
    w.engine._globe.setInterval(20)
    w.engine._globe.start()
    assert w.wait(lambda: w.engine.notice, 1) and w.engine.notice.startswith("The globe key") and w.engine.action == "Undo"
    w.engine.act()
    assert undone == [1]


US, GERMAN, FRENCH = ([("/", 44), ("m", 46), ("a", 0), ("-", 27), ("?", 44)], [("ß", 27), ("m", 46), ("a", 0), ("-", 44), ("?", 27), ("_", 44)],
                      [("a", 12), ("q", 0), ("m", 41), (",", 46), ("?", 46)])


@pytest.mark.parametrize("layout, sign, key, other", [(US, "?", 44, 27), (GERMAN, "?", 27, 44), (FRENCH, "?", 46, 44), (FRENCH, "a", 12, 0), (FRENCH, "m", 41, 46), ([("ф", 0)], "?", 44, 27), ([], "m", 46, 41)])
def test_the_key_for_asking_is_where_its_sign_is(mac, monkeypatch, layout, sign, key, other):
    """On a German keyboard, ? was taken for a shortcut and ended the dictation, and the key with the - on it asked."""
    m, q, said, clock = mac.start(), mac.quartz, [], [1000.0]
    monkeypatch.setattr(m.time, "monotonic", lambda: clock[0])
    k = m.KeyWatcher("Alt_R", lambda what, at: said.append(what))
    k.set_ask(sign)
    monkeypatch.setattr(m, "_signs", lambda *states: layout)  # switched to another layout since the start
    held = 0x40 | q.kCGEventFlagMaskAlternate
    for code in (key, other):
        k.capture_escape(False)
        k._handle(q.kCGEventFlagsChanged, {"flags": held, q.kCGKeyboardEventKeycode: 61})
        k.capture_escape(True)
        clock[0] += 0.4
        kept = k._handle(q.kCGEventKeyDown, {"flags": held | q.kCGEventFlagMaskShift, q.kCGKeyboardEventKeycode: code})
        k._handle(q.kCGEventFlagsChanged, {"flags": 0, q.kCGKeyboardEventKeycode: 61})
        assert kept == (code == key) and said == ["down", "ask" if kept else "other", "up"]
        said.clear()


@pytest.mark.skipif(sys.platform != "darwin", reason="asks macOS")
def test_macos_says_what_is_on_the_keys():
    from sotto.desktop import macos
    there = macos._signs(0, 2)
    assert {("v", 9), ("m", 46), ("?", 44)} <= set(there) and macos.key_for("v") == 9, there  # CI has a US keyboard
