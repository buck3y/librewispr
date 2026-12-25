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
        while what == "hangs" and not self.over:
            time.sleep(0.005)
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


def test_the_start_sound_waits_for_one_that_wakes_up_late(talk, monkeypatch):
    """It says that it's safe to talk now, and what is said before that is lost."""
    played = []
    monkeypatch.setattr(engine, "LATE_S", 1.2)
    monkeypatch.setattr(engine.sounds, "play", lambda name, style: played.append((name, e.recorder.seconds)))
    e = talk.begin(("nothing", 0.8), ("room", 9))
    assert talk.wait(lambda: played, 0.8) and played[0][1] < 0.5, "nobody knows it yet, and a filter for noise gives nothing either until somebody talks"
    assert talk.wait(lambda: e.quiet, 1.5) and talk.wait(lambda: not e.quiet, 1.5)
    e.cancel(silent=True)
    played.clear()
    e = talk.begin(("nothing", 0.8), ("room", 9))
    assert talk.wait(lambda: played, 3) and 0.8 <= played[0][1] < 1.1 and e.live
    e.cancel(silent=True)
    played.clear()
    e = talk.begin(("nothing", 9))
    assert talk.wait(lambda: played, 4) and 1.1 < played[0][1] < 1.5, "but never for longer than that"
    e.cancel(silent=True)


def test_sound_that_stops_coming_is_told(talk, monkeypatch):
    """When the sound system of Linux hangs, the program that records just waits."""
    monkeypatch.setattr(engine, "GONE_S", 0.6)
    monkeypatch.setattr(engine, "BEGINS_S", 0.6)
    monkeypatch.setattr(Mic, "name", "")  # as on Linux, where the sound system would have to be asked, and that hangs
    monkeypatch.setattr(microphones, "called", lambda mic: time.sleep(5) or "Desk Microphone")
    e = talk.begin(("voice", 0.5), ("hangs", 9))
    assert talk.wait(lambda: e.quiet, 2.5) and e.trouble == ["No more sound comes from the microphone", "", ""]
    assert e.recorder and 0.4 < e.recorder.seconds < 0.6, "what was said until then is still there"
    e.cancel(silent=True)
    e = talk.begin(("hangs", 9))
    assert not talk.wait(lambda: e.quiet, 1) and talk.wait(lambda: e.quiet, 1.5), "one that has yet to begin gets longer"
    assert e.trouble == ["The microphone isn't ready yet", "", "Choose a microphone"]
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


def test_a_question_isnt_over_before_somebody_has_asked_it(talk, monkeypatch):
    """The start sound comes out of a laptop's speakers and into its microphone, and then somebody thinks for a while."""
    import wave
    from pathlib import Path
    with wave.open(str(Path(__file__).parent / "data/speech.wav")) as f:
        speech = np.frombuffer(f.readframes(f.getnframes()), "<i2")[:audio.RATE * 2]
    looks, real = [], audio.voice
    monkeypatch.setattr(engine.audio, "voice", lambda *a: looks.append(1) or real(*a))
    monkeypatch.setattr(engine, "ASKED_MS", 400)
    monkeypatch.setattr(audio.Recorder, "pause_needed", classmethod(lambda cls, seconds, soon=False: float("inf") if seconds < 0.8 else 200))  # it has been silent for whole pieces
    room = beep(9)[8 * audio.RATE:]
    for sound, ends in ((np.concatenate([room[:8000], beep(8)]), False), (np.concatenate([room[:8000], beep(1.5), speech, *[room] * 5]), True)):
        CHUNKS["tape"] = sound.tobytes()
        mic = Mic(("tape", 99))
        read = mic.read
        mic.read = lambda mic=mic, read=read: read()[(mic.n - 1) * audio.CHUNK:mic.n * audio.CHUNK]
        monkeypatch.setattr(engine.audio, "open_source", lambda *_, mic=mic: mic)
        talk.engine.asked = lambda: lambda got: None
        looks.clear()
        talk.engine.ask_hands_free()
        assert talk.wait(lambda: not talk.engine.recorder, 7 if ends else 2.5) == ends
        assert ends or 1 <= len(looks) <= 8, "each pause is looked at once"
        talk.engine.cancel(silent=True)
