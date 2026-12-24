import threading
import time

from sotto import audio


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
