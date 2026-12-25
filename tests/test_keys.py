"""Keys that LibreWispr keeps from other apps on X11, without a screen."""
import sys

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
