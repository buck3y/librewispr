"""The sound of one app during a capture, when the sound system hiccups. With real programs: tests/tools/hearing.py."""
import sys
import threading
import time

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("PulseAudio and PipeWire only", allow_module_level=True)

from sotto.playing import linux

ZOOM = [{"index": 7, "properties": {"application.name": "Zoom"}}]


@pytest.fixture
def zoom(monkeypatch):
    """A call that is being recorded. `answer` is what the sound system says is being played: None for no answer at all."""
    class Stream:
        def __init__(self, which, lane, ended):
            self.which, self.ended = which, ended
            running.append(which)

        def stop(self):
            if self.which in running:
                running.remove(self.which)

    class Events:
        """pactl subscribe"""
        def __init__(self, *_, **__):
            self.over, self.stdout = threading.Event(), self
            listening.append(self)

        def __iter__(self):
            self.over.wait(20)
            return iter(())

        def terminate(self):
            self.over.set()

        def wait(self):
            pass
    running, listening = [], []
    monkeypatch.setattr(linux, "_Stream", Stream)
    monkeypatch.setattr(linux.subprocess, "Popen", Events)
    monkeypatch.setattr(linux, "_streams", lambda: p.answer)
    p = linux.Playing(1, "Zoom", 5)
    p.answer, p.running, p.listening = ZOOM, running, listening
    p.start(lambda: None)
    assert until(lambda: running == ["--monitor-stream=7"])
    yield p
    p.stop()


def until(what, seconds=4.0):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        time.sleep(0.01)
    return what()


def test_no_answer_ends_no_recording(zoom):
    zoom.answer = None
    zoom._news.set()  # a notification makes a sound
    time.sleep(0.1)
    assert zoom.running == ["--monitor-stream=7"]
    zoom.answer = []
    assert until(lambda: not zoom.running), "but one that has really gone does, without any more news"
    time.sleep(0.1)
    assert not zoom.running, "and then it's silent, rather than everything else being recorded"


def test_the_sound_system_starts_again(zoom):
    zoom.answer = None
    zoom._over(7)  # its recording ends by itself
    zoom.running.clear()
    zoom.listening[0].terminate()
    zoom.answer = []
    time.sleep(0.5)
    zoom.answer = [{**ZOOM[0], "index": 3}]  # the call is back, under another number, before anybody listens for news again
    assert until(lambda: zoom.running == ["--monitor-stream=3"]) and until(lambda: len(zoom.listening) == 2)


def test_a_failure_is_not_nothing(monkeypatch, tmp_path):
    (tmp_path / "pactl").write_text("#!/bin/sh\nexit 1\n")
    (tmp_path / "pactl").chmod(0o755)
    monkeypatch.setattr(linux, "_ENV", {"PATH": str(tmp_path)})  # never the real one
    assert linux._streams() is None and linux.mic_in_use() is False
    (tmp_path / "pactl").write_text("#!/bin/sh\necho []\n")
    assert linux._streams() == []
