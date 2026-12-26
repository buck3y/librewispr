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
CTRL_, SHIFT_ = 0x11, 0x10  # either side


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


def test_capitals_that_a_busy_computer_let_through_are_switched_off_again(windows):
    module, board, said, watch = windows
    k = watch("Caps_Lock")
    board.busy = True
    board.key(CAPS, True)
    board.key(CAPS, False)
    board.busy = False
    assert board.capitals and k._check is not None and said == ["down", "up"]
    k._put_back()  # a moment later
    board.key(HOT, False)  # whatever comes next
    assert not board.capitals and said == ["down", "up"], "and that wasn't taken for the dictation key"
    board.key(SHIFT, True)
    board.key(CAPS, True)
    board.key(CAPS, True)
    board.key(CAPS, False)
    board.key(SHIFT, False)
    board.key(CAPS, True)
    board.key(CAPS, False)
    k._put_back()
    board.key(HOT, False)
    assert board.capitals, "those that were wanted stay"
    board.key(CAPS, True)
    k._put_back()
    assert not board.queue, "not while it's held"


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


@pytest.mark.parametrize("name", ["Menu", "Insert", "Pause", "Scroll_Lock", "F1", "F13", "F24"])
def test_a_key_that_does_something_by_itself_is_kept_from_the_program_in_front(windows, name):
    """Menu opened one each time, and F13 wrote ~~~~ into a shell."""
    module, board, said, watch = windows
    watch(name)
    vk, desktop = module._VK[name], module.Desktop()
    for _ in range(20):
        for _ in range(5):
            board.key(vk, True)
            assert desktop.key_down(name)
        board.key(vk, False)
        assert not desktop.key_down(name)
    assert said == ["down", "up"] * 20 and not board.reached
    module.Desktop().paste({"mintty": True})  # our own Shift + Insert still gets there
    board.key(SHIFT, False)
    assert (0x2D, True) in board.reached


def test_right_alt_opens_no_menu(windows):
    module, board, said, watch = windows
    watch("Alt_R")
    board.key(0xA5, True)
    board.key(0xA5, True)
    board.key(0xA5, False)
    assert said == ["down", "up"] and not board.held, "but it reaches the program, because AltGr is needed for signs such as @"
    assert (NOTHING, True) in board.reached[board.reached.index((0xA5, True)):board.reached.index((0xA5, False))]


TERMINAL = {1: (0, "explorer"), 10: (1, "windowsterminal"), 11: (10, "openconsole"), 12: (10, "powershell")}


def fill(value):
    return lambda window, buf, n: setattr(buf, "value", value) or len(value)


@pytest.mark.parametrize("processes, target, there", [
    ({**TERMINAL, 13: (12, "claude")}, {"class": "WindowsTerminal", "pid": 10}, [{12: "powershell", 13: "claude"}]),
    ({**TERMINAL, 13: (12, "grok")}, {"class": "WindowsTerminal", "pid": 10}, [{12: "powershell", 13: "grok"}]),
    ({**TERMINAL, 13: (12, "claude"), 20: (1, "cmd"), 21: (20, "conhost")}, {"class": "cmd", "pid": 20}, [{20: "cmd", 21: "conhost"}])])
def test_what_runs_in_the_console_in_front(windows, monkeypatch, processes, target, there):
    module, *_ = windows
    monkeypatch.setattr(module, "_processes", lambda: processes)
    module.user32.GetClassNameW = fill("ConsoleWindowClass" if target["class"] == "cmd" else "CASCADIA_HOSTING_WINDOW_CLASS")
    assert module.in_front({"title": "", "window": 1, **target}) == there


@pytest.mark.parametrize("program, kind, keys", [("cmd", "ConsoleWindowClass", [CTRL_, SHIFT_, 0x43]), ("ubuntu", "ConsoleWindowClass", [CTRL_, SHIFT_, 0x43]), ("claude", "ConsoleWindowClass", [CTRL_, SHIFT_, 0x43]),
                                                 ("WindowsTerminal", "CASCADIA_HOSTING_WINDOW_CLASS", [CTRL_, SHIFT_, 0x43]), ("mintty", "mintty", [CTRL_, 0x2D]), ("notepad", "Notepad", [CTRL_, 0x43])])
def test_reading_what_is_highlighted_interrupts_no_program(windows, monkeypatch, program, kind, keys):
    """A console window belongs to whatever was started in it, and there Ctrl + C ends that."""
    module, board, *_ = windows
    module.user32.GetForegroundWindow, module.user32.GetClassNameW, module.user32.GetWindowTextW = (lambda: 7), fill(kind), fill("title")
    monkeypatch.setattr(module, "_program", lambda window: (program, 4711))
    desktop = module.Desktop()
    front = desktop.focused()
    desktop.copy(front)
    assert [vk for vk, down, _ in board.queue if down] == keys
    board.queue.clear()
    desktop.paste(front)
    assert [vk for vk, down, _ in board.queue if down] == ([SHIFT_, 0x2D] if program == "mintty" else [CTRL_, 0x56]), "pasting is what it was"


def test_a_clock_that_stands_still_for_a_moment_changes_nothing(windows, monkeypatch):
    """The one of Windows only moves every 16 ms."""
    module, board, said, watch = windows
    k = watch("Caps_Lock")
    monkeypatch.setattr(module.time, "monotonic", lambda: 5000.0)
    board.key(SHIFT, True)
    for _ in range(3):
        board.key(CAPS, True)
    board.key(CAPS, False)
    board.key(SHIFT, False)
    assert board.capitals and k._capitals
