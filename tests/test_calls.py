"""The notes of a call end with it, also when its window stays. And what is dictated meanwhile isn't in them."""
import time

import pytest
from test_capture import Silent, made, qt, window  # noqa: F401

from sotto import calls, capture, playing

MEET, MAIL = "Meet - Planning - Google Chrome", "Inbox - Mail - Google Chrome"


@pytest.fixture
def call(made, qt, monkeypatch):  # noqa: F811
    """Notes of a call in a browser. Time goes by a hundred times faster."""
    c, engine, notes, config, tmp = made
    monkeypatch.setattr(calls, "OVER_S", 0.2)
    monkeypatch.setattr(calls, "ENDS_S", 0.3)
    monkeypatch.setattr(calls, "SHORT_S", 0)
    monkeypatch.setattr(capture, "SHORT_S", 0)
    monkeypatch.setattr(capture, "ASK_LATER_S", 0.05)
    config.data["calls_asked"] = True
    w = type("Call", (), {"c": c, "engine": engine, "notes": notes, "config": config, "mic": True})()
    monkeypatch.setattr(playing, "mic_in_use", lambda: w.mic)
    engine.desktop.here, engine.desktop.one = [window(3, "google-chrome", MEET)], 3
    c._over._look.setInterval(20)

    def title(t):
        engine.desktop.here = [window(3, "google-chrome", t)]

    def until(what, seconds=2):
        end = time.monotonic() + seconds
        while not what() and time.monotonic() < end:
            qt.processEvents()
            time.sleep(0.005)
        return what()

    def wait(seconds):
        until(lambda: False, seconds)
    w.title, w.until, w.wait = title, until, wait
    c.toggle()
    assert notes.active and c._over.running
    wait(0.15)
    return w


def test_the_notes_end_with_the_call(call):
    call.wait(0.4)
    assert call.engine.offers == [], "nothing is said while it goes on"
    call.title(MAIL)
    call.mic = False
    assert call.until(lambda: call.engine.offers)
    assert call.engine.offers[-1][:2] == ("The call seems to be over", "Keep going") and call.notes.active and call.notes.paused
    assert call.until(lambda: not call.notes.active) and "call is over" in call.engine.said[-1] and not call.c._over.running


def test_another_tab_is_not_the_end(call):
    """The title is gone, but the microphone is still in use. And the other way round, somebody is only muted."""
    call.title(MAIL)
    call.wait(0.5)
    call.title(MEET)
    call.mic = False
    call.wait(0.5)
    assert call.engine.offers == [] and call.notes.active and not call.notes.paused


def test_both_gone_for_a_moment(call):
    call.title(MAIL)
    call.mic = False
    call.wait(0.1)
    call.mic = True
    call.wait(0.1)
    call.mic = False
    call.wait(0.1)
    assert call.engine.offers == []


def test_keep_going(call):
    call.title(MAIL)
    call.mic = False
    assert call.until(lambda: call.engine.offers)
    call.engine.do()
    assert not call.notes.paused
    call.wait(0.7)
    assert call.notes.active and len(call.engine.offers) == 1, "it isn't asked again"
    call.title(MEET)
    call.wait(0.1)
    call.title(MAIL)
    assert call.until(lambda: len(call.engine.offers) == 2), "until the call has come back and ends once more"


@pytest.mark.parametrize("sign", ["title", "microphone", "by hand"])
def test_it_was_not_over_after_all(call, sign):
    call.title(MAIL)
    call.mic = False
    assert call.until(lambda: call.notes.paused)
    if sign == "title":
        call.title(MEET)
    elif sign == "microphone":
        call.mic = True
    else:
        call.notes.pause()
    call.wait(0.6)
    assert call.notes.active and not call.notes.paused


def test_somebody_who_only_listens(made, qt, monkeypatch):  # noqa: F811
    """No microphone was ever in use, so that nobody uses one now says nothing. It asks, and ends nothing by itself."""
    c, engine, notes, config, tmp = made
    monkeypatch.setattr(calls, "OVER_S", 0.1)
    monkeypatch.setattr(calls, "ENDS_S", 0.1)
    monkeypatch.setattr(playing, "mic_in_use", lambda: False)
    engine.desktop.here, engine.desktop.one = [window(3, "google-chrome", MEET)], 3
    c._over._look.setInterval(20)
    c.toggle()
    end = time.monotonic() + 0.8
    engine.desktop.here = [window(3, "google-chrome", MAIL)]
    while time.monotonic() < end:
        qt.processEvents()
        time.sleep(0.005)
    assert [o[:2] for o in engine.offers] == [("Is the call over?", "End the notes")] and notes.active and not notes.paused
    engine.do()
    assert not notes.active


def test_not_into_the_middle_of_a_dictation(call):
    call.engine.recorder = object()
    call.title(MAIL)
    call.mic = False
    call.wait(0.5)
    assert call.engine.offers == [] and not call.notes.paused
    call.engine.recorder = None
    assert call.until(lambda: call.engine.offers)


def test_a_lecture_is_not_watched(made):  # noqa: F811
    c, *_ = made
    c.toggle()
    assert c.running and not c._over.running


def test_every_call_is_offered_after_one_question(call):
    call.config.data["calls_asked"] = False
    call.notes.stop()
    assert call.until(lambda: call.engine.offers) and call.engine.offers[-1][:2] == ("Offer this for every call?", "Yes")
    assert call.config["calls_asked"] and not call.config["offer_calls"]
    call.engine.do()
    assert call.config["offer_calls"] and call.c._calls.isActive()


def test_the_question_comes_once(call):
    call.notes.stop()
    call.wait(0.3)
    assert call.engine.offers == []


def test_what_is_dictated_is_not_in_the_notes(made, monkeypatch):  # noqa: F811
    """The microphone goes to the dictation, and to the others in the call. In the notes, there's silence at that point, so the times stay right."""
    c, engine, *_ = made
    now = [100.0]
    monkeypatch.setattr(capture.time, "monotonic", lambda: now[0])
    assert not c._dictating()
    engine.recorder = object()
    assert c._dictating()
    engine.recorder = None
    now[0] += 0.2
    assert c._dictating(), "the last syllable"
    now[0] += 0.3
    assert not c._dictating()


def test_silence_takes_the_place_of_the_microphone():
    aside, chunks = [False], iter([b"\1\0" * 320, b"\2\0" * 320, b"\3\0" * 320, b""])

    class Mic:
        def read(self):
            c = next(chunks)
            aside[0] = c[:1] == b"\2"
            return c

        stop = close = lambda self: None
    m, got = playing.Mixed(aside=lambda: aside[0]), []
    m._pump(Mic(), type("Lane", (), {"put": lambda self, c: got.append(c)})())
    assert [c[:1] for c in got] == [b"\1", b"\0", b"\3"] and {len(c) for c in got} == {640}
