import threading
import time
import wave
from pathlib import Path

import numpy as np

import pytest

from sotto import audio, sounds


class Mic:
    def __init__(self):
        self.stopped = threading.Event()

    def read(self) -> bytes:
        return b"" if self.stopped.wait(0.005) else b"\1\0" * (audio.CHUNK // 2)

    def stop(self) -> None:
        self.stopped.set()

    def close(self) -> None:
        pass


def record(open_):
    errors = []
    r = audio.Recorder(audio.Later(open_), lambda pcm: None, lambda bands: None, errors.append)
    begun = time.monotonic()
    r.start()
    assert time.monotonic() - begun < 0.1  # whoever starts it never waits for the device
    return r, errors


def slow() -> Mic:
    time.sleep(0.3)
    return Mic()


def test_a_slow_microphone():
    r, errors = record(slow)
    time.sleep(0.5)
    assert len(r.stop()) == r.total > 0 and not errors


def test_let_go_before_the_microphone_was_on():
    r, errors = record(slow)
    r.stop()
    assert r.total <= audio.CHUNK and not errors and not r._thread.is_alive()


def test_a_microphone_that_cant_be_opened():
    def none():
        raise OSError
    r, errors = record(none)
    r._thread.join(1)
    assert errors == ["Can't open the microphone"]
    r.stop()


def room(seconds, clicks=0):
    r = np.random.default_rng(1)
    x = r.normal(size=int(seconds * audio.RATE)) * 30
    for at in np.linspace(0.02, seconds - 0.05, clicks):  # the dictation key, much louder than the room
        i = int(at * audio.RATE)
        x[i:i + 200] += r.normal(size=200) * np.exp(-np.arange(200) / 40) * 9000
    return x


def test_a_key_click_is_not_a_voice():
    assert not audio.voice(b"") and not audio.voice(b"\0\0" * 100)
    assert not audio.voice(np.zeros(audio.RATE, "<i2").tobytes())
    assert not audio.voice(room(3).astype("<i2").tobytes())
    assert not audio.voice(room(3, 12).astype("<i2").tobytes())


def test_a_hum_is_not_a_voice():
    t = np.arange(audio.RATE * 2) / audio.RATE
    for pitch in (100, 120, 180):  # a power supply, a fan
        hum = sum(np.sin(2 * np.pi * pitch * n * t) / n for n in range(1, 9)) * 150
        assert not audio.voice((hum + room(2, 1)).astype("<i2").tobytes())


def test_a_voice_is_found_however_quiet_and_late():
    with wave.open(str(Path(__file__).parent / "data/speech.wav")) as f:
        speech = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float)
    assert audio.voice(speech.astype("<i2").tobytes()) and audio.voice((speech / 30).astype("<i2").tobytes())
    first = speech[:audio.RATE]
    assert audio.voice(np.concatenate([room(7), first, room(1)]).astype("<i2").tobytes())


@pytest.mark.parametrize("style", [s for s in sounds.CHOICES if s != "off"])
def test_its_own_sounds_are_not_a_voice(style):
    """Tapping the key wrote "Okay" and "Mm-hmm" on a laptop, whose microphone hears the start sound from the speakers."""
    def heard(name):  # by a microphone: 16 kHz, from a small speaker that distorts, much louder than the room
        x = sounds.render(style, name)
        x = np.tanh(1.2 * x[:len(x) // 3 * 3].reshape(-1, 3).mean(1) / np.abs(x).max())
        return x / np.sqrt((x * x).mean()) * 900
    sound = room(1.2, 1)
    for name, at in (("stop", 0), ("start", 0.2), ("stop", 0.8)):
        x = heard(name)[:int((1.2 - at) * audio.RATE)]
        sound[int(at * audio.RATE):][:len(x)] += x
    assert audio.voice(sound.astype("<i2").tobytes()), "this is what went wrong"
    assert not audio.voice(sound.astype("<i2").tobytes(), sounds.bands(style))
    with wave.open(str(Path(__file__).parent / "data/speech.wav")) as f:
        speech = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float)
    sound[4000:16000] += speech[4000:16000]
    assert audio.voice(sound.clip(-32767, 32767).astype("<i2").tobytes(), sounds.bands(style)), "but somebody who talks over it is heard"
