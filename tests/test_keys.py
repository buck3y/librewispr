"""Keys that LibreWispr keeps from other apps on X11, without a screen."""
import sys

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("X11 only", allow_module_level=True)

from Xlib import XK, X

from sotto.desktop import x11

CODES = {"Control_R": 105, "F9": 75, "space": 65, "n": 57}


class Server:
    """Writes down what it is asked to keep back, and how much had been asked for each time something was sent."""
    def __init__(self):
        self.kept, self.sent = [], []

    def keysym_to_keycode(self, sym):
        return next((code for name, code in CODES.items() if XK.string_to_keysym(name) == sym), 0)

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
