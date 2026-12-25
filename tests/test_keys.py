"""Keys that LibreWispr keeps from other apps on X11, without a screen."""
import os
import struct
import sys
from types import SimpleNamespace

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("X11 only", allow_module_level=True)

from Xlib import XK, X

from sotto.desktop import x11

CODES = {"Control_R": 105, "F9": 75, "space": 65, "n": 57, "Control_L": 37, "Super_L": 133, "Super_R": 134, "Caps_Lock": 66, "Shift_L": 50}


class Server:
    """Writes down what it is asked to keep back, and how much had been asked for each time something was sent."""
    def __init__(self):
        self.kept, self.sent = [], []
        self.first = {}  # what a key is by itself, where that isn't what it's called above

    def keysym_to_keycode(self, sym):
        return next((code for name, code in CODES.items() if XK.string_to_keysym(name) == sym), 0)

    def keycode_to_keysym(self, code, _):
        return XK.string_to_keysym(self.first.get(code) or next(name for name, c in CODES.items() if c == code))

    def get_modifier_mapping(self):
        return [[50, 62], [66], [37, 105], [64], [77], [], [133], []]

    def grab_key(self, code, held, *_, **__):
        self.kept.append((code, held))

    def ungrab_key(self, code, held, **_):
        self.kept.remove((code, held))

    def flush(self):
        self.sent.append(len(self.kept))
    sync = flush


@pytest.mark.parametrize("key, held", [("Control_R", X.ControlMask), ("F9", 0)])
def test_the_keys_as_they_come_with_the_dictation_key_are_asked_for_first(key, held):
    """Someone may press both at almost the same moment, and all the other combinations take a while."""
    w = x11.KeyWatcher.__new__(x11.KeyWatcher)
    w.d = w.root = server = Server()
    w.set_hotkey(key)
    keys = [XK.XK_space, XK.string_to_keysym("n")]
    w._grab(keys, True)
    first = server.kept[:server.sent[0]]
    assert set(first) == {(code, held | lock) for code in (65, 57) for lock in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)}
    assert len(server.kept) == len(set(server.kept)) == 2 * 4 * 10  # and none of the others is forgotten
    w._grab(keys, False)
    assert not server.kept


@pytest.mark.parametrize("key, shift, by_word, what", [
    ("back", False, False, "back"), ("back", True, False, "back"), ("back", False, True, "word_back"), ("delete", False, True, "word_delete"), ("delete", True, False, ""),
    ("left", True, False, "mark_left"), ("left", True, True, "mark_word_left"), ("right", False, True, "word_right"), ("home", False, False, "home"), ("end", True, False, "mark_end"), ("end", False, True, "")])
def test_what_a_key_does_to_a_text(key, shift, by_word, what):
    from sotto.desktop import stroke
    from sotto.retouch import EDITS
    assert stroke(key, shift, by_word) == what and what in EDITS | {""}


def test_a_key_that_is_held_down_counts_every_time():
    w, done = x11.KeyWatcher.__new__(x11.KeyWatcher), []
    w.on_edit, w._follow, w._down, w._pressed_last = done.append, True, False, (22, "back")
    r = x11.Repeats.__new__(x11.Repeats)
    r.again, r.down, r.d = w._again, set(), None
    presses = [(X.KeyPress, 22)] * 4 + [(X.KeyRelease, 22), (X.KeyPress, 22), (X.KeyRelease, 22), (X.KeyPress, 38), (X.KeyPress, 38)]
    for kind, code in presses:
        r.told(kind, code)
    assert done == ["back"] * 3, "the first time, raw events have told already, and 38 isn't the last key that did something"
    w._follow = False
    r.told(X.KeyPress, 22), r.told(X.KeyPress, 22)
    assert len(done) == 3


def watcher(key):
    w = x11.KeyWatcher.__new__(x11.KeyWatcher)
    w.d = w.root = server = Server()
    w._mods, w._xkb, w.down = set(), 1, set()
    w.d.pending_events = lambda: 0
    w._pressed = lambda codes: bool(w.down & codes)
    w.locks = []
    w._lock = lambda: w.locks.append(w._capitals)
    w.set_hotkey(key)
    return w, server


def test_ctrl_and_super_keep_the_other_keys_too():
    w, server = watcher("Control_Super")
    w._grab([XK.XK_space], True)
    both = X.ControlMask | X.Mod4Mask
    assert set(server.kept[:server.sent[0]]) == {(65, both | lock) for lock in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)}, "first the ones that come with these two"
    assert (65, both | X.ShiftMask) in server.kept and len(server.kept) == len(set(server.kept))
    w._grab([XK.XK_space], False)
    assert not server.kept


def test_ctrl_and_super_count_when_both_are_down():
    w, _ = watcher("Control_Super")
    control, super_, letter = 37, 133, 57
    assert w._dictates(letter, True) is None
    w._mods, w.down = {control}, {control}
    assert w._dictates(control, True) is False
    w._mods, w.down = {control, super_}, {control, super_}
    assert w._dictates(super_, True) is True
    assert w._dictates(control, False) is False
    w._mods, w.down = {control, super_}, {super_}  # the release of Ctrl got lost
    assert w._dictates(super_, True) is False and w._mods == {super_}
    w._mods, w.down, w.d.pending_events = {control, super_}, set(), lambda: 1  # both were let go of already, and that is still on its way
    assert w._dictates(super_, True) is True


def test_caps_lock_leaves_capitals_as_they_were_chosen():
    w, _ = watcher("Caps_Lock")
    shifts = {50}
    assert w.code == 66 and w.locks == [False], "choosing it switches them off"
    w.set_hotkey("Caps_Lock")
    assert w.locks == [False], "once"
    assert not w._for_capitals(True, shifts) and not w._for_capitals(False, shifts) and w.locks == [False] * 3
    for on in (True, False):
        w._mods, w.down = set(shifts), set(shifts)
        assert w._for_capitals(True, shifts) and w._for_capitals(True, shifts), "holding it changes nothing"
        w._mods, w.down = set(), set()
        assert w._for_capitals(False, shifts), "with Shift let go of first"
        assert w._capitals == on == w.locks[-1]
        assert not w._for_capitals(True, shifts) and w.locks[-1] == on, "a dictation doesn't change them"
        w._for_capitals(False, shifts)


def test_a_caps_lock_that_changes_the_language_is_left_alone(monkeypatch):
    first = {66: "ISO_Next_Group"}
    monkeypatch.setattr(Server, "keycode_to_keysym", lambda self, code, _: XK.string_to_keysym(first.get(code, "a")) or 1)
    assert watcher("Caps_Lock")[0].code == 0


def run(monkeypatch, key, steps):
    """The watcher's own loop. `steps`: (code, "down" or "up", the keys that are down then), with "old" for the news that comes while a key is kept from other apps, or
    something to do once it waits. What it said, and what it still keeps."""
    w, server = watcher(key)
    said, steps = [], list(steps)
    w.on_key, w.letters, w._ask, w._pretend, w._running = lambda what, at: said.append(what), {"n": "notes"}, "", set(), True
    w._down = w._holding = w._follow = w.watch_paste = w._want_escape = w._has_escape = w._want_last = w._has_last = False
    w._muted_until = w.touched = 0.0
    w._wake_r, w._wake_w = os.pipe()

    def next_event():
        code, what, w.down = steps.pop(0)
        if what.startswith("old"):
            return SimpleNamespace(type=X.KeyRelease if what == "old up" else X.KeyPress, detail=code)
        return SimpleNamespace(type=35, evtype=13 if what == "down" else 14, _data={"data": struct.pack("=HIIH", 2, 0, code, 9)})

    def wait(*_):
        steps.pop(0)(w) if steps else setattr(w, "_running", False)
        return [], [], []
    server.fileno, server.next_event, server.pending_events = lambda: 0, next_event, lambda: bool(steps) and not callable(steps[0])
    monkeypatch.setattr(x11, "select", SimpleNamespace(select=wait))
    w.run()
    return said, server.kept


def test_the_dictation_key_comes_up_before_the_key_pressed_with_it(monkeypatch):
    """While Space is kept from other apps, only the old kind of news tells about any key."""
    said = run(monkeypatch, "Control_R", [(105, "down", {105}), (65, "down", {105, 65}), (105, "old up", {65}), (65, "old up", {65}), (65, "old down", {65}), (65, "old up", set()),
                                          (65, "down", {65}), (65, "up", set()), (105, "down", {105}), (105, "up", set())])
    assert said == (["down", "space", "up", "other", "down", "up"], [])


@pytest.mark.parametrize("key, code", [("Control_R", 105), ("Caps_Lock", 66), ("F9", 75)])
def test_a_release_that_was_never_told_gives_the_other_keys_back(monkeypatch, key, code):
    assert run(monkeypatch, key, [(code, "down", {code}), lambda w: w.down.clear()]) == (["down", "up"], [])


def test_saving_a_setting_while_the_key_is_held(monkeypatch):
    assert run(monkeypatch, "Control_R", [(105, "down", {105}), lambda w: w.set_hotkey("Control_R"), (105, "up", set())]) == (["down", "up"], [])
    both = [(37, "down", {37}), (133, "down", {37, 133})]
    assert run(monkeypatch, "Control_Super", [*both, lambda w: w.set_hotkey("F9")]) == (["down", "up"], []), "also with another key chosen"
