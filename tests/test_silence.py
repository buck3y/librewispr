"""What is said about a microphone that gives nothing, with stand-ins for the microphone and for what Windows allows."""
import time

import numpy as np
import pytest

from sotto import audio, engine, microphones

CHUNKS = {"nothing": b"\0" * audio.CHUNK, "room": (np.random.default_rng(1).integers(-20, 20, audio.CHUNK // 2)).astype("<i2").tobytes(),
          "voice": (np.sin(np.arange(audio.CHUNK // 2) / 5) * 9000).astype("<i2").tobytes()}


class Mic:
    """What it gives, one after the other: [("nothing", seconds), ("room", seconds)...]. The last one goes on."""
    name = "Desk Microphone"

    def __init__(self, *plan):
        self.plan, self.n, self.begun, self.over = plan, 0, time.monotonic(), False

    def read(self):
        self.n += 1
        time.sleep(max(0, self.begun + self.n * 0.02 - time.monotonic()))
        at, now = 0.0, self.n * 0.02
        for what, seconds in self.plan:
            at += seconds
            if now <= at:
                break
        return b"" if self.over else CHUNKS[what]

    def stop(self):
        self.over = True

    def close(self):
        pass


@pytest.fixture
def talk(window, monkeypatch):
    w = window()
    monkeypatch.setattr(microphones, "forbidden", lambda: False)
    monkeypatch.setattr(microphones, "shared", lambda: False)  # every plan is another microphone

    def begin(*plan):
        monkeypatch.setattr(engine.audio, "open_source", lambda *_: Mic(*plan))
        w.engine._on_key("down", time.monotonic())
        return w.engine
    w.begin = begin
    return w


def test_a_microphone_that_gives_nothing_is_noticed_at_once(talk):
    e, asked = talk.begin(("nothing", 9)), []
    begun = time.monotonic()
    assert talk.wait(lambda: e.quiet, 1.5) and time.monotonic() - begun < 1.2
    assert e.trouble == ["The microphone is silent", "Listening to Desk Microphone", "Choose a microphone"]
    e.chooseMicrophone.connect(lambda: asked.append(e.state))
    e.act()  # its button
    assert asked == ["idle"] and not e.recorder and not e.quiet


def test_letting_go_says_which_one_it_was(talk):
    e = talk.begin(("nothing", 9))
    talk.wait(seconds=0.8)
    e._on_key("up", time.monotonic())
    assert talk.wait(lambda: e.notice == "Your microphone is muted", 2)
    assert (e.detail, e.action) == ("Desk Microphone", "Choose a microphone")


def test_a_quiet_room_is_no_reason_to_worry(talk):
    e = talk.begin(("room", 9))
    assert not talk.wait(lambda: e.quiet, 1.5)
    e.cancel(silent=True)


def test_one_that_wakes_up_late_is_known_from_then_on(talk):
    e = talk.begin(("nothing", 1.2), ("room", 0.1), ("voice", 9))
    assert talk.wait(lambda: e.quiet, 1.1)
    assert talk.wait(lambda: not e.quiet, 1.5), "the warning goes when sound comes"
    e.cancel(silent=True)
    e = talk.begin(("nothing", 1.2), ("voice", 9))
    assert not talk.wait(lambda: e.quiet, 1.8)
    e.cancel(silent=True)
    e = talk.begin(("nothing", 9))
    assert not talk.wait(lambda: e.quiet, 1.5) and talk.wait(lambda: e.quiet, 2), "but it's told when it never does"
    e.cancel(silent=True)


def test_closing_the_warning_keeps_it_closed(talk):
    e = talk.begin(("nothing", 9))
    talk.wait(lambda: e.quiet, 1.5)
    e.dismiss()
    assert not e.quiet and not talk.wait(lambda: e.quiet, 1) and e.recorder
    e.cancel(silent=True)


def test_windows_doesnt_allow_it(talk, monkeypatch):
    opened = []
    monkeypatch.setattr(microphones, "forbidden", lambda: True)
    monkeypatch.setattr(microphones, "open_settings", lambda: opened.append(1))
    e = talk.begin(("nothing", 9))
    assert talk.wait(lambda: e.quiet, 1.5) and e.trouble[0] == engine.NOT_ALLOWED and e.trouble[2] == "Open settings"
    e.act()
    assert opened == [1] and not e.recorder

    def refused(*_):
        raise RuntimeError
    monkeypatch.setattr(engine.audio, "open_source", refused)
    e._on_key("down", time.monotonic())
    assert talk.wait(lambda: e.notice == engine.NOT_ALLOWED, 2), "and when it can't even be opened"
    e.act()
    assert opened == [1, 1]


def beep(seconds):
    """What a laptop's microphone hears of our own start sound."""
    x = engine.sounds.render("felt", "start")
    x = np.tanh(1.2 * x[:len(x) // 3 * 3].reshape(-1, 3).mean(1) / np.abs(x).max()) * 1500
    out = np.random.default_rng(1).normal(size=int(seconds * audio.RATE)) * 20
    out[1600:1600 + len(x)] += x[:len(out) - 1600]
    return out.astype("<i2")


@pytest.mark.parametrize("after", [0.3, 1.5, 4.0])
def test_the_pill_is_put_away_however_long_the_key_was_held_before(window, monkeypatch, after):
    """Our own sound was taken for somebody talking, so H had to come within a fraction of a second."""
    import wave
    from pathlib import Path
    from types import SimpleNamespace
    w = window()
    e, done = w.engine, []
    monkeypatch.setattr(e, "cancel", lambda silent=False: done.append(silent))
    monkeypatch.setattr(e, "togglePill", lambda: done.append("away"))
    sound = beep(after)
    e.session = SimpleNamespace(pcm=[], reply=None, asking=False)
    e.recorder = SimpleNamespace(vad=SimpleNamespace(spoke=True), so_far=sound.tobytes())
    e._on_key("hide", time.monotonic())
    assert done == [True, "away"]
    with wave.open(str(Path(__file__).parent / "data/speech.wav")) as f:
        speech = np.frombuffer(f.readframes(f.getnframes()), "<i2")
    done.clear()
    e.recorder.so_far = np.concatenate([sound, speech[:audio.RATE * 2]]).tobytes()
    e._on_key("hide", time.monotonic())
    assert done == ["away"], "but what was said goes on"
    e.recorder = None
