"""The dictation key on Windows, on a stand-in for its keyboard. With real keys: tests/tools/platform_e2e.py, on GitHub."""
import time

import pytest

import fakewindows


@pytest.fixture
def windows(monkeypatch):
    module, board = fakewindows.load(monkeypatch)
    said = []

    def watch(hotkey):
        """The watcher with its hook set, but without a loop: the test is the one that calls it."""
        k = module.KeyWatcher(hotkey, lambda what, at: said.append(what))
        module.user32.GetMessageW = lambda *a: 0
        module.user32.UnhookWindowsHookEx, unhook = (lambda h: 0), module.user32.UnhookWindowsHookEx
        k.run()
        module.user32.UnhookWindowsHookEx = unhook
        return k
    return module, board, said, watch


HOT = 0xA3


def test_a_hook_that_windows_took_away_is_set_again(windows, monkeypatch):
    module, board, said, watch = windows
    k = watch("Control_R")
    board.key(HOT, True)
    board.key(HOT, False)
    assert said == ["down", "up"]
    board.hooks.clear()  # Windows does that without a word
    board.key(HOT, True)
    board.key(HOT, False)
    assert said == ["down", "up"], "now the key is dead"
    k._renew()
    assert not board.hooks, "keys came through a moment ago, so there's no reason yet"
    k._seen -= 16
    k._renew()
    board.key(HOT, True)
    board.key(HOT, False)
    assert said == ["down", "up"] * 2


def test_after_sleeping_it_doesnt_take_that_long(windows, monkeypatch):
    module, board, said, watch = windows
    k = watch("Control_R")
    board.key(HOT, True)
    board.key(HOT, False)
    board.hooks.clear()
    began = time.time
    monkeypatch.setattr(module.time, "time", lambda: began() + 3600)
    k._renew()
    assert len(board.hooks) == 1


def test_there_is_never_more_than_one_and_never_none(windows):
    module, board, said, watch = windows
    k, there = watch("Control_R"), []
    unhook = module.user32.UnhookWindowsHookEx
    module.user32.UnhookWindowsHookEx = lambda h: (there.append(len(board.hooks)), unhook(h))
    for _ in range(5):
        k._seen -= 16
        k._renew()
        assert len(board.hooks) == 1
    assert there == [2] * 5, "the new one comes first"


CAPS, CTRL, WIN, SHIFT, ALT, NOTHING = 0x14, 0xA2, 0x5B, 0xA0, 0xA4, 0xE8


def test_caps_lock_is_kept_from_windows(windows):
    module, board, said, watch = windows
    k, desktop = watch("Caps_Lock"), module.Desktop()
    for n in range(200):
        board.key(CAPS, True)
        assert desktop.key_down("Caps_Lock") and not board.held, "Windows doesn't know that it's held, so it can't be asked"
        for _ in range(n % 4):
            board.key(CAPS, True)  # a held key repeats itself
        board.key(CAPS, False)
        assert not desktop.key_down("Caps_Lock") and not board.capitals
    assert said == ["down", "up"] * 200 and not board.reached
    assert k.held() is False


def test_with_shift_it_is_for_capitals(windows):
    module, board, said, watch = windows
    watch("Caps_Lock")
    for on in (True, False, True):
        board.key(SHIFT, True)
        board.key(CAPS, True)
        board.key(CAPS, True)  # held for a moment
        board.key(SHIFT, False)  # let go of in any order
        board.key(CAPS, False)
        assert board.capitals == on and not board.held
        assert set(said) == {"shift"}
        said.clear()
    board.key(CAPS, True)  # talking with capitals on leaves them on
    board.key(CAPS, False)
    assert said == ["down", "up"] and board.capitals
    said.clear()
    board.key(CAPS, True)  # and Shift afterwards is for editing by voice
    board.key(SHIFT, True)
    board.key(CAPS, False)
    board.key(SHIFT, False)
    assert said == ["down", "shift", "up"] and board.capitals


def test_choosing_it_switches_capitals_off_once(windows):
    module, board, said, watch = windows
    k = watch("Control_R")
    board.key(CAPS, True)
    board.key(CAPS, False)
    assert board.capitals and said == ["other"]
    k.set_hotkey("Caps_Lock")
    board.key(HOT, False)  # whatever comes next
    assert not board.capitals and not board.held
    board.key(SHIFT, True)
    board.key(CAPS, True)
    board.key(CAPS, False)
    board.key(SHIFT, False)
    k.set_hotkey("Caps_Lock")  # as with every change in the settings
    board.key(HOT, False)
    assert board.capitals, "capitals that were wanted stay"


def test_a_release_of_caps_lock_that_got_lost(windows, monkeypatch):
    """Nobody can ask Windows about it. But a key that has repeated itself and stopped isn't held any more."""
    module, board, said, watch = windows
    k = watch("Caps_Lock")
    board.key(CAPS, True)
    began = time.monotonic
    monkeypatch.setattr(module.time, "monotonic", lambda: began() + 60)
    assert k.held(), "a key that a program presses never repeats itself, and may well be held for a minute"
    board.key(CAPS, True)
    assert k.held()
    monkeypatch.setattr(module.time, "monotonic", lambda: began() + 63)
    assert not k.held()
    board.key(CAPS, True)
    board.key(SHIFT, True)  # from here on, it's Shift that repeats itself
    monkeypatch.setattr(module.time, "monotonic", lambda: began() + 90)
    assert k.held()


@pytest.mark.parametrize("keys", [(CTRL, WIN), (WIN, CTRL), (0xA3, 0x5C)])
def test_ctrl_and_win(windows, keys):
    module, board, said, watch = windows
    watch("Control_Super")
    desktop = module.Desktop()
    for n in range(100):
        board.key(keys[0], True)
        assert said[-1:] != ["down"] and not desktop.key_down("Control_Super")
        board.key(keys[1], True)
        assert said[-1] == "down" and desktop.key_down("Control_Super")
        board.key(keys[1], True)
        first, second = keys if n % 2 else keys[::-1]
        board.key(first, False)
        assert said[-1] == "up"
        board.key(second, False)
    assert said == ["down", "up"] * 100, "and Ctrl alone isn't told either, because it moves no cursor"
    assert not board.held
    downs = [vk for vk, down in board.reached if down]
    assert downs.count(NOTHING) == 100, "so that the Start menu stays closed"
    at = board.reached.index((NOTHING, True))
    assert (keys[1], True) in board.reached[:at] and (WIN if WIN in keys else 0x5C, False) in board.reached[at:]


def test_ctrl_and_win_with_other_keys(windows):
    module, board, said, watch = windows
    k = watch("Control_Super")
    k.set_letters({"n": "notes"})
    board.key(CTRL, True)
    board.key(0x43, True)
    board.key(0x43, False)
    board.key(CTRL, False)
    board.key(WIN, True)
    board.key(0x45, True)
    board.key(0x45, False)
    board.key(WIN, False)
    assert said == ["other", "other"], "Ctrl + C and Win + E are what they always were"
    said.clear()
    board.reached.clear()
    for vk in (CTRL, WIN, 0x44):  # a new desktop
        board.key(vk, True)
    assert said == ["down", "other"] and (0x44, True) in board.reached, "the engine takes this for a shortcut"
    board.key(0x44, False)
    board.key(0x4E, True)
    board.key(0x4E, False)
    assert said[-1] == "notes" and (0x4E, True) not in board.reached
    board.key(ALT, True)
    assert said[-1] == "reply"
    for vk in (ALT, WIN, CTRL):
        board.key(vk, False)
    assert said[-1] == "up" and not board.held


def test_the_other_keys_work_as_before(windows):
    module, board, said, watch = windows
    k = watch("Control_R")
    k.capture_escape(True)
    board.key(HOT, True)
    board.key(HOT, True)
    assert module.Desktop().key_down("Control_R")
    board.key(0x20, True)
    board.key(0x20, False)
    board.key(0x1B, True)
    board.key(0x1B, False)
    board.key(HOT, False)
    assert said == ["down", "space", "escape", "up"] and board.reached == [(HOT, True), (HOT, True), (HOT, False)]
