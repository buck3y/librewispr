"""A microphone that stays open for a while after a dictation: nothing of the next one may be lost, and nothing may stay open for longer than it should."""
import threading
import time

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
