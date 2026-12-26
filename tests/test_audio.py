import sys
import threading
import time
import types
import wave
from pathlib import Path

import numpy as np
import pytest

from sotto import audio, microphones, sounds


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


def test_a_command_for_the_microphone(monkeypatch):
    """Windows breaks it into words itself. Done here, the quotes would become part of the program's name."""
    monkeypatch.setattr(audio, "CommandSource", lambda command: command)
    line = '"/opt/my tools/record" --rate 16000'
    assert audio.open_source("", line) == (line if audio.WINDOWS else ["/opt/my tools/record", "--rate", "16000"])
    monkeypatch.setattr(audio, "WINDOWS", True)
    assert audio.open_source("", line) == line


def test_a_file_with_an_unknown_kind_of_sound_is_refused(tmp_path):
    damaged = bytearray(audio.wav_bytes(b"\1\0" * 4000))
    damaged[20:22] = b"\x34\x12"  # what kind of sound it says that it holds
    (tmp_path / "odd.wav").write_bytes(damaged)
    with pytest.raises(RuntimeError, match="no sound in that file"):
        audio.FileSource(str(tmp_path / "odd.wav"))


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


@pytest.mark.parametrize("bends", [1.2, 3])
@pytest.mark.parametrize("style", [s for s in sounds.CHOICES if s != "off"])
def test_its_own_sounds_are_not_a_voice(style, bends):
    """Tapping the key wrote "Okay" and "Mm-hmm" on a laptop, whose microphone hears the start sound from the speakers."""
    def heard(name):  # by a microphone: 16 kHz, from a small speaker that distorts, much louder than the room
        x = sounds.render(style, name)
        x = np.tanh(bends * x[:len(x) // 3 * 3].reshape(-1, 3).mean(1) / np.abs(x).max())
        return x / np.sqrt((x * x).mean()) * 900
    sound = room(1.2, 1)
    for name, at in (("stop", 0), ("start", 0.2), ("stop", 0.8)):
        x = heard(name)[:int((1.2 - at) * audio.RATE)]
        sound[int(at * audio.RATE):][:len(x)] += x
    assert not audio.voice(sound.astype("<i2").tobytes(), sounds.bands(style))
    with wave.open(str(Path(__file__).parent / "data/speech.wav")) as f:
        speech = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float)
    sound[4000:16000] += speech[4000:16000]
    assert audio.voice(sound.clip(-32767, 32767).astype("<i2").tobytes(), sounds.bands(style)), "but somebody who talks over it is heard"


def test_a_sound_that_a_full_disk_cut_short_is_made_again(monkeypatch, tmp_path):
    played, real = [], wave.Wave_write.writeframes
    monkeypatch.setattr(sounds, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(sounds, "_play", played.append)

    def full(w, data):
        real(w, data[:4000])
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(wave.Wave_write, "writeframes", full)
    sounds.play("start")
    assert not played and not list(tmp_path.iterdir())
    monkeypatch.setattr(wave.Wave_write, "writeframes", real)
    sounds.play("start")
    with wave.open(str(played[0])) as f:
        assert f.getnframes() == len(sounds.render("felt", "start")) and list(tmp_path.iterdir()) == played


# --- microphones that come and go (macOS and Windows), with a stand-in for PortAudio ---------------------------------------------

class Port:
    """PortAudio, as far as it's needed: it knows the microphones that were there when it was started."""
    class PortAudioError(Exception):
        pass

    def __init__(self, *there):
        self.there, self.default_one = list(there), 0
        self._initialized, self.starts, self.open = 0, 0, []
        self._initialize()
        port = self

        class Stream:
            def __init__(self, device=None, **_):
                name = port.known[port.default_one if device is None else device]["name"]
                if name not in port.there:
                    raise port.PortAudioError("Invalid device")
                self.name = name

            def start(self):
                port.open.append(self)

            def stop(self):
                pass

            def close(self):
                if self in port.open:
                    port.open.remove(self)
        self.RawInputStream = Stream

    def _initialize(self):
        self._initialized += 1
        self.starts += 1
        self.known = [{"name": n[:31], "max_input_channels": 1, "hostapi": 0} for n in self.there]
        self.default = type("default", (), {"hostapi": 0, "device": {"input": self.default_one if self.there else -1}})

    def _terminate(self):
        assert not self.open, "that would have ended a recording"
        self._initialized -= 1

    def query_devices(self):
        return self.known


@pytest.fixture
def port(monkeypatch):
    p = Port("Built-in", "Webcam")
    monkeypatch.setitem(sys.modules, "sounddevice", p)
    monkeypatch.setattr(microphones, "LINUX", False)
    monkeypatch.setattr(microphones, "WINDOWS", False)
    monkeypatch.setattr(microphones, "state", lambda: (tuple(p.there), p.default_one))
    monkeypatch.setattr(microphones, "_open", [])
    monkeypatch.setattr(microphones, "_whole", {})
    p.watch, watches = lambda changed: watches.append(microphones.watch(changed, every=0.02)), []
    yield p
    for w in watches:
        w.set()
    time.sleep(0.05)


def eventually(what, seconds=2.0):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(0.005)
    return what()


def test_a_headset_that_is_connected_later_is_there_without_a_restart(port):
    changes = []
    port.watch(lambda: changes.append(microphones.found()))
    assert eventually(lambda: port.starts == 1)
    time.sleep(0.15)
    assert port.starts == 1 and not changes, "nothing has changed, so nothing is started again"
    port.there, port.default_one = ["Built-in", "Webcam", "Headset"], 2
    assert eventually(lambda: changes)
    assert [m["value"] for m in changes[-1]] == ["", "Built-in", "Webcam", "Headset"]
    s = audio.DeviceSource("")
    assert s.name == "Headset" == port.open[0].name, "and it is the one that's used, because the system says so"
    s.close()


def test_never_while_something_is_being_recorded(port):
    port.watch(lambda: None)
    time.sleep(0.1)
    s = audio.DeviceSource("Webcam")
    port.there = [*port.there, "Headset"]
    time.sleep(0.2)
    assert port.starts == 1 and port.open and not microphones.renew()
    s.close()
    assert eventually(lambda: port.starts == 2), "but as soon as it's over"


def test_a_recording_that_begins_just_then_waits_for_it(port, monkeypatch):
    slow = port._initialize
    monkeypatch.setattr(port, "_initialize", lambda: (time.sleep(0.2), slow()))
    port.there = ["Headset"]
    t = threading.Thread(target=microphones.renew)
    t.start()
    time.sleep(0.05)
    s = audio.DeviceSource("")
    assert s.name == "Headset"
    s.close()
    t.join()


def test_a_microphone_that_has_just_gone(port):
    port.there = ["Built-in"]
    s = audio.DeviceSource("Webcam")  # before anybody has noticed
    assert s.name == "Built-in"
    s.close()
    port.there = []
    with pytest.raises(RuntimeError):
        audio.DeviceSource("")
    assert not microphones._open


@pytest.mark.parametrize("late", [True, False])
def test_every_microphone_is_closed_once(port, late):
    """A headset can take longer to open than anybody waits for it. For as long as one counts as open, no other is found."""
    ready, got = threading.Event(), []
    source = audio.Later(lambda: ready.wait(2) and audio.DeviceSource(""))
    reader = threading.Thread(target=lambda: got.append(source.read()))
    reader.start()
    if not late:
        ready.set()
        assert eventually(lambda: port.open)
    source.stop()
    source.close()
    ready.set()
    reader.join(2)
    assert got == [b""] and not port.open and not microphones._open and microphones.renew()
    source.close()  # and a second time does nothing


def test_names_that_windows_cuts_off(port, monkeypatch):
    long = ["Headset Microphone (Jabra Evolve2 65 Flex)", "Headset Microphone (Jabra Evolve2 65 Mono)", "Microphone (USB)"]
    asked = []
    windows = types.ModuleType("sotto.playing.windows")
    windows.microphone_names = lambda: asked.append(1) or list(port.there)
    monkeypatch.setitem(sys.modules, "sotto.playing.windows", windows)
    monkeypatch.setattr(microphones, "WINDOWS", True)
    port.there = long
    monkeypatch.setattr(port, "RawInputStream", lambda device, **_: types.SimpleNamespace(start=lambda: None, close=lambda: None, device=device))
    microphones.renew()
    assert port.known[0]["name"] == port.known[1]["name"] == "Headset Microphone (Jabra Evolv"
    found = microphones.found()
    assert [m["label"] for m in found[1:]] == long
    assert [m["value"] for m in found[1:]] == long, "two that begin the same can only be told apart by the whole name"
    s = audio.DeviceSource(long[1])
    assert (s._stream.device, s.name) == (1, long[1])
    s.close()
    port.there = long[1:]
    microphones.renew()
    assert microphones.found()[1] == {"value": "Headset Microphone (Jabra Evolv", "label": long[1]}, "what older versions remembered still fits"
    assert audio.DeviceSource("Headset Microphone (Jabra Evolv").name == long[1]
    assert len(asked) == 2, "Windows is only asked again when something has changed"


def test_the_log_shows_how_loud_it_was_around_the_key():
    r = audio.Recorder(None, lambda pcm: None, lambda bands: None, print)
    r.loud.extend([-60.0] * 60 + [-30.0, -31.0, -58.0])
    r._room.extend(r.loud)
    assert r.around(61) == "3 is a word: " + " ".join(["0"] * 49 + ["30"]) + " | 29 2"
    assert audio.Recorder(None, lambda pcm: None, lambda bands: None, print).around(0).endswith(" | ")  # nothing recorded at all
