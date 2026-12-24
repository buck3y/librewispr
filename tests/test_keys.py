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
