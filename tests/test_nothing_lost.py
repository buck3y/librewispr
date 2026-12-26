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


def cancelled(desk, words, seconds=5):
    """A dictation that Escape has ended. Its sound says these words, if somebody listens to it after all."""
    e = desk.engine
    e.session = e._new_session(desk.desk.front)
    e.session.spool = e._untranscribed() / "live-1.pcm"
    e.session.spool.write_bytes(b"\0\0")
    e.recorder = SimpleNamespace(seconds=seconds, stop=lambda: words.encode(), source=SimpleNamespace(name=""))
    path = e.session.spool
    e.cancel()
    assert desk.wait(lambda: not path.exists(), 2), "it isn't on the disk"


def listens(monkeypatch):
    monkeypatch.setattr(engine.Session, "run", lambda s: None)
    monkeypatch.setattr(engine.Session, "finish", lambda s, pcm, *a: s.done(s, {"raw": pcm.decode(), "text": pcm.decode(), "polished": False}))


def test_a_cancelled_dictation_comes_back_with_the_key(desk, monkeypatch):
    """The button to undo it is gone after eight seconds. Who notices later pressed the key for the last one, and got the one before."""
    listens(monkeypatch)
    desk.say("Before.")
    cancelled(desk, "It is needed after all.")
    e = desk.engine
    e._dismiss()
    e.pasteLast()
    assert desk.wait(lambda: desk.desk.pasted[-1].strip() == "It is needed after all.", 2)
    desk.wait(lambda: not e.working, 3)
    e.pasteLast()
    assert desk.wait(lambda: len(desk.desk.pasted) == 3, 2) and "after all" in desk.desk.pasted[-1], "from then on it is the last one"


def test_the_next_dictation_drops_it(desk, monkeypatch):
    listens(monkeypatch)
    cancelled(desk, "Not this.")
    desk.engine._dismiss()
    desk.say("The next one.")
    desk.wait(lambda: not desk.engine.working, 3)
    desk.engine.pasteLast()
    assert desk.wait(lambda: len(desk.desk.pasted) == 2, 2) and "Not this" not in "".join(desk.desk.pasted) and desk.engine._cancelled is None


def test_undo_and_the_key_do_not_bring_it_twice(desk, monkeypatch):
    listens(monkeypatch)
    cancelled(desk, "Once.")
    desk.engine.act()
    assert desk.wait(lambda: desk.desk.pasted == ["Once."], 2) and desk.engine._cancelled is None


def test_a_tap_on_the_key_leaves_it_there(desk, monkeypatch):
    """Less than a second isn't kept, and doesn't take the place of what was."""
    listens(monkeypatch)
    cancelled(desk, "Still here.")
    cancelled(desk, "", 0.2)
    desk.engine.pasteLast()
    assert desk.wait(lambda: desk.desk.pasted == ["Still here."], 2)
