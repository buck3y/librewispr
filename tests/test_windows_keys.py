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
