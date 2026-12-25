"""What somebody said is kept, also when nothing was understood, and nobody is cut off without a word."""
import time
from types import SimpleNamespace

from test_paste import desk  # noqa: F401

from sotto import engine


def heard(desk, raw, seconds, voice=True, session=None):
    e = desk.engine
    s = session or e._new_session(desk.desk.front)
    s.talked, s.seconds, s.pcm = voice, seconds, [b"\0\0" * 1600]
    if s not in e.pending:
        e.pending.append(s)
    e._on_done(s, {"raw": raw, "text": raw, "polished": False})
    return s


def test_a_long_dictation_that_was_not_understood_waits_in_the_history(desk):
    s = heard(desk, "", 12)
    e = desk.engine
    assert (e.notice, e.action) == ("Didn't catch that", "Try again") and "history" in e.detail
    row = next(iter(e.store.history(limit=1)))
    assert row["failed"] and row["id"] == s.kept and engine.Path(row["audio"]).exists()


def test_trying_again_in_vain_does_not_keep_it_for_ever(desk, monkeypatch):
    s = heard(desk, "", 12)
    path = engine.Path(next(iter(desk.engine.store.history(limit=1)))["audio"])
    again = desk.engine._new_session(desk.desk.front)
    again.kept = s.kept
    heard(desk, "", 12, voice=False, session=again)
    assert desk.engine.notice == "Didn't catch that" and not desk.engine.action and not path.exists()


def test_a_cough_and_silence_are_not_kept(desk):
    heard(desk, "", 2)
    assert not desk.engine.action
    heard(desk, "", 60, voice=False)
    assert not desk.engine.action and not list(desk.engine.store.history(limit=5))


def test_what_was_taken_back_on_purpose_is_gone(desk):
    e, s = desk.engine, desk.engine._new_session(desk.desk.front)
    s.talked, s.seconds = True, 12
    e.pending.append(s)
    e._on_done(s, {"raw": "Send it. Scratch that.", "text": "", "polished": False})
    assert not e.action


def test_the_last_of_twenty_minutes_is_announced(desk, monkeypatch):
    e, stopped = desk.engine, []
    e.recorder = SimpleNamespace(seconds=1140, muted=False, source=SimpleNamespace(name=""), vad=SimpleNamespace(spoke=True, quiet_ms=0))
    e.session, e._state, e._free = SimpleNamespace(asking=False, remark="", reply=None), "recording", True
    monkeypatch.setattr(e, "stop", lambda: stopped.append(1))
    e._started = time.monotonic() - 18 * 60
    e._watchdog()
    assert not e.ending
    e._started = time.monotonic() - 19 * 60 - 1
    e._watchdog()
    assert e.ending and not stopped
    e._started = time.monotonic() - 20 * 60 - 1
    e._watchdog()
    assert stopped and "20 minutes" in e.session.remark
    e.recorder = None


def test_playing_with_the_key_is_no_dictation(desk, monkeypatch):
    """Tap, tap, tap: hands-free goes on and off again before anybody could say a word. All the microphone hears is the key and our own sounds."""
    e, asked = desk.engine, []
    monkeypatch.setattr(e, "_start", lambda free, **more: setattr(e, "recorder", object()))
    monkeypatch.setattr(e, "_settle", lambda: None)
    monkeypatch.setattr(e, "stop", lambda: asked.append("stop"))
    monkeypatch.setattr(e, "cancel", lambda silent=False: asked.append(("cancel", silent)))
    e.session = SimpleNamespace(reply=None, asking=False)
    for gap, what in ((0.15, ("cancel", True)), (0.49, ("cancel", True)), (0.6, "stop"), (5, "stop")):
        asked.clear()
        e.recorder, e._free = object(), False
        e._tap.start()
        e._on_key("down", 100.0)  # the second tap
        assert e._free and not asked
        e._on_key("down", 100.0 + gap)
        assert asked == [what], gap
    e.recorder, e._free = None, False
