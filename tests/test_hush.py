import threading
import time
from types import SimpleNamespace

import pytest
from test_paste import desk  # noqa: F401

from sotto import hush


class Speakers:
    """A computer with one pair of speakers, or none."""

    def __init__(self):
        self.there, self.muted, self.call, self.did = True, False, False, []

    def speakers(self):
        return "box" if self.there and not self.muted else ""

    def in_call(self):
        return self.call

    def mute(self, name, on):
        if not self.there or name != "box":
            raise OSError
        self.muted = on
        self.did.append(on)


def until(what, seconds=3):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(0.005)
    return what()


@pytest.fixture
def box(tmp_path):
    s = Speakers()
    s.note = tmp_path / "x" / "muted"
    s.hush = hush.Hush(s, s.note)
    yield s
    s.hush.close()


def test_other_sounds_are_off_until_the_end(box):
    order = []
    box.hush.begin("a")
    assert until(lambda: box.muted) and box.note.read_text() == "box"
    box.hush.end("a", lambda: order.append(box.muted))
    assert until(lambda: order) and order == [False] and box.did == [True, False] and not box.note.exists()


def test_a_tap_mutes_nothing(box):
    done = threading.Event()
    box.hush.begin("a", 0.3)
    box.hush.end("a", done.set)
    assert done.wait(1)
    time.sleep(0.4)
    assert box.did == []


def test_two_dictations_in_a_row(box):
    """The first one ends a moment after the second has begun. It stays quiet for the second."""
    box.hush.begin("a")
    assert until(lambda: box.muted)
    box.hush.begin("b")
    box.hush.end("a")
    time.sleep(0.1)
    assert box.muted and box.did == [True]
    box.hush.end("b")
    assert until(lambda: not box.muted) and box.did == [True, False]


@pytest.mark.parametrize("why", ["call", "muted already", "no speakers"])
def test_when_nothing_is_muted(box, why):
    box.call, box.muted, box.there = why == "call", why == "muted already", why != "no speakers"
    done = threading.Event()
    box.hush.begin("a")
    time.sleep(0.1)
    box.hush.end("a", done.set)
    assert done.wait(1) and box.did == [] and box.muted == (why == "muted already") and not box.note.exists()
    box.call, box.muted, box.there = False, False, True  # and the next time it works again
    box.hush.begin("b")
    assert until(lambda: box.muted)


def test_ending_and_starting_again(box):
    box.hush.begin("a")
    assert until(lambda: box.muted)
    box.hush.close()
    assert not box.muted and not box.note.exists()


def test_a_crash_leaves_nobody_in_silence(box):
    box.note.parent.mkdir()
    box.note.write_text("box")
    box.muted = True
    again = hush.Hush(box, box.note)
    assert until(lambda: not box.muted) and until(lambda: not box.note.exists())
    again.close()


def test_speakers_that_come_back_are_on_again(box, monkeypatch):
    monkeypatch.setattr(hush, "AGAIN_S", 0.02)
    done = threading.Event()
    box.hush.begin("a")
    assert until(lambda: box.muted)
    box.there = False
    box.hush.end("a", done.set)
    time.sleep(0.05)
    assert box.note.exists()
    box.there = True
    assert until(lambda: not box.muted) and done.wait(1) and until(lambda: not box.note.exists())


def test_at_random(box):
    """However they begin and end, it's quiet exactly while somebody dictates."""
    import random
    r, on = random.Random(5), set()
    for n in range(300):
        if on and r.random() < 0.5:
            box.hush.end(on.pop())
        else:
            on.add(n)
            box.hush.begin(n, r.choice((0, 0, 0.002)))
        if r.random() < 0.3:
            assert until(lambda: box.muted == bool(on)), n
    for n in on:
        box.hush.end(n)
    assert until(lambda: not box.muted)


@pytest.mark.parametrize("how", ["stop", "cancel"])
@pytest.mark.parametrize("wanted", [True, False])
def test_a_dictation(desk, box, monkeypatch, how, wanted):  # noqa: F811
    e, played = desk.engine, []
    monkeypatch.setattr("sotto.engine.sounds.play", lambda name, style: style != "off" and played.append((name, box.muted)))
    monkeypatch.setattr("sotto.engine.HUSH_S", 0)
    monkeypatch.setitem(e.config.data, "hush", wanted)
    monkeypatch.setitem(e.config.data, "sound", "felt")
    monkeypatch.setattr(e, "_hush", box.hush)
    e.session = s = e._new_session(e.desktop.focused())
    monkeypatch.setattr(s, "finish", lambda *a: None)
    recorded = []
    e.recorder = SimpleNamespace(said_all=True, over=True, muted=False, total=9, seconds=2, pause=0.0, loud=[], around=lambda at: "", stop=lambda: recorded.append(box.muted) or b"", source=SimpleNamespace(name=""))
    e._live = e._sure = True
    e._chime()
    if wanted:
        assert until(lambda: box.muted)
    getattr(e, how)()
    assert desk.wait(lambda: recorded and not box.muted, 2) and recorded == [wanted]  # still quiet while the last syllable was recorded
    desk.wait(seconds=0.3)
    assert played == [("start", False)] + [("stop", False)] * (how == "stop")
