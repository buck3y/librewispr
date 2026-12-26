"""A microphone that stays open for a while after a dictation: nothing of the next one may be lost, and nothing may stay open for longer than it should."""
import importlib
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from sotto import audio


class Mic:
    """Counts: every 20 ms of its sound carries its number."""
    opened: list = []

    def __init__(self, step=0.004):
        self.n, self.step, self.over, self.closed, self.name = 0, step, threading.Event(), threading.Event(), "Desk"
        Mic.opened.append(self)

    def read(self):
        if self.over.wait(self.step):
            return b""
        self.n += 1
        return self.n.to_bytes(4, "little") * (audio.CHUNK // 4)

    def stop(self):
        self.over.set()

    def close(self):
        self.closed.set()


@pytest.fixture
def awake():
    Mic.opened = []
    a = audio.Awake()
    yield a
    a.close()


def numbers(share, count):
    return [int.from_bytes(share.read()[:4], "little") for _ in range(count)]


def test_the_next_dictation_has_its_first_sound(awake, monkeypatch):
    monkeypatch.setattr(audio, "BEFORE_S", 0.04)
    one = awake.take("", Mic, time.monotonic())
    assert numbers(one, 3) == [1, 2, 3] and one.name == "Desk"
    one.stop()
    while one.read():
        pass
    awake._ended -= 5  # a while ago
    time.sleep(0.1)
    mic, since = Mic.opened[0], time.monotonic()
    at = mic.n
    two = awake.take("", Mic, since)
    begun = time.monotonic()
    heard = numbers(two, 3)
    assert time.monotonic() - begun < 0.02, "there is something to hear at once"
    assert len(Mic.opened) == 1 and at - 14 <= heard[0] <= at, "and a little from before the key"
    assert heard == list(range(heard[0], heard[0] + 3))
    more = numbers(two, 20)
    assert more == list(range(heard[-1] + 1, heard[-1] + 21)), "without a gap"


def test_the_sound_that_ended_the_last_one_is_left_out(awake):
    one = awake.take("", Mic, time.monotonic())
    numbers(one, 10)
    one.stop()
    time.sleep(0.05)
    at = Mic.opened[0].n
    assert numbers(awake.take("", Mic, time.monotonic()), 1)[0] >= at


def test_two_at_once_both_hear_everything(awake):
    """The key goes down again while the end of the last dictation is still being recorded."""
    one = awake.take("", Mic, time.monotonic())
    numbers(one, 5)
    two = awake.take("", Mic, time.monotonic())
    a, b = numbers(one, 10), numbers(two, 10)
    assert a == list(range(6, 16)) and b == list(range(b[0], b[0] + 10)) and len(Mic.opened) == 1
    one.stop()
    assert numbers(two, 5) == list(range(b[-1] + 1, b[-1] + 6)), "the end of one doesn't end the other"


def test_it_closes_after_a_while(awake, monkeypatch):
    monkeypatch.setattr(audio, "KEEP_S", 0.1)
    one = awake.take("", Mic, time.monotonic())
    numbers(one, 2)
    one.stop()
    assert not Mic.opened[0].closed.is_set() and Mic.opened[0].closed.wait(2)
    assert numbers(awake.take("", Mic, time.monotonic()), 2) == [1, 2] and len(Mic.opened) == 2


def test_it_closes_at_once_if_it_may_not_stay(awake):
    one = awake.take("", Mic, time.monotonic(), keep=lambda: False)
    numbers(one, 2)
    one.stop()
    assert Mic.opened[0].closed.wait(1)


def test_another_microphone_is_opened(awake):
    awake.take("", Mic, time.monotonic()).stop()
    share = awake.take("headset", Mic, time.monotonic())
    assert numbers(share, 1) == [1] and len(Mic.opened) == 2 and Mic.opened[0].closed.wait(1)


def test_one_that_was_unplugged_or_hangs_is_opened_anew(awake, monkeypatch):
    one = awake.take("", Mic, time.monotonic())
    numbers(one, 2)
    Mic.opened[0].stop()
    while one.read():
        pass
    one.stop()
    assert numbers(awake.take("", Mic, time.monotonic()), 1) == [1] and len(Mic.opened) == 2
    monkeypatch.setattr(audio, "_FRESH_S", 0.05)
    Mic.opened[1].step = 1  # the sound server has gone to sleep with it
    time.sleep(0.15)
    share = awake.take("", Mic, time.monotonic())
    assert numbers(share, 1) == [1] and len(Mic.opened) == 3


def test_the_recorder_gets_all_of_it(awake):
    got = {}
    r = audio.Recorder(audio.Later(lambda: awake.take("", Mic, time.monotonic())), lambda pcm: None, lambda bands: None, lambda why: got.update(why=why))
    r.start()
    time.sleep(0.2)
    pcm = r.stop()
    seen = [int.from_bytes(pcm[i:i + 4], "little") for i in range(0, len(pcm), audio.CHUNK)]
    assert len(seen) > 10 and seen == list(range(1, len(seen) + 1)) and not got


# --- macOS and Windows, where PortAudio only finds a new microphone when none is open ---------------------------------

def test_a_headset_that_is_connected_meanwhile_is_found(monkeypatch):
    """One that is only kept ready must not hide it for half a minute."""
    from sotto import microphones
    devices, changed, awake = [["Desk"]], [], audio.Awake()
    monkeypatch.setattr(microphones, "LINUX", False)
    monkeypatch.setattr(microphones, "_open", [])
    monkeypatch.setattr(microphones, "found", lambda: devices[0])
    monkeypatch.setattr(microphones, "state", lambda: [*devices[0], *(["recording"] if microphones._open else [])])  # what is recorded with can show up as well
    monkeypatch.setattr(microphones, "renew", lambda: not microphones._open)
    microphones.kept_by(awake)

    class Known(Mic):
        def __init__(self):
            super().__init__()
            microphones._open.append(self)

        def close(self):
            microphones._open.remove(self)
            super().close()
    over = microphones.watch(lambda: changed.append(list(devices[0])), every=0.02)
    try:
        share = awake.take("", Known, time.monotonic())
        time.sleep(0.15)
        devices[0] = ["Desk", "Headset"]
        time.sleep(0.15)
        assert awake._source and not changed, "not while somebody is talking"
        share.stop()
        time.sleep(0.15)
        assert awake.resting and not changed, "nothing has changed since then"
        devices[0] = ["Desk", "Headset", "Another"]
        end = time.monotonic() + 3
        while not changed and time.monotonic() < end:
            time.sleep(0.01)
        assert changed == [["Desk", "Headset", "Another"]] and not awake.resting and not microphones._open
    finally:
        over.set()
        awake.close()
        microphones.kept_by(None)


@pytest.mark.parametrize(("by", "wireless"), [("bltn", False), ("usb ", False), ("blue", True), ("blea", True), ("ccwl", True), ("airp", True), ("", True), (OSError, True)])
def test_a_wireless_one_is_let_go_of_on_a_mac(monkeypatch, by, wireless):
    """AirPods sound like a telephone while their microphone is open, and an iPhone that serves as one runs down."""
    _goes_by(monkeypatch, "MAC", "sotto.desktop.macos", by)
    assert microphones_module().wireless("") is wireless


@pytest.mark.parametrize(("by", "name", "wireless"), [("HDAUDIO", "", False), ("USB", "Yeti", False), ("BTHHFENUM", "", True), ("BTHENUM", "", True), ("", "", True), ("SWD", "Headset (WH-1000XM4 Hands-Free AG Audio)", True), (OSError, "", True)])
def test_and_on_windows(monkeypatch, by, name, wireless):
    _goes_by(monkeypatch, "WINDOWS", "sotto.playing.windows", by)
    assert microphones_module().wireless(name) is wireless


def microphones_module():
    from sotto import microphones
    return microphones


def _goes_by(monkeypatch, system, module, by):
    def goes_by(name):
        if by is OSError:
            raise OSError
        return by
    m = microphones_module()
    for s in ("LINUX", "MAC", "WINDOWS"):
        monkeypatch.setattr(m, s, s == system)
    monkeypatch.setitem(sys.modules, module, SimpleNamespace(microphone_goes_by=goes_by))
    parent, _, name = module.rpartition(".")
    monkeypatch.setattr(importlib.import_module(parent), name, sys.modules[module], raising=False)
