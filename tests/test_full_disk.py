"""Dictating with a full disk: the words still arrive. For long recordings, see test_notes.py."""
import sqlite3
import sys

import pytest

from sotto import audio, engine
from test_notes import fill


class Sound:
    """One second."""
    left = 50

    def read(self):
        self.left -= 1
        return bytes(audio.CHUNK) if self.left >= 0 else b""

    def stop(self):
        pass
    close = stop


@pytest.mark.parametrize("spool", ["/dev/full", "/nowhere/live.pcm"])
def test_the_sound_does_not_depend_on_its_copy(spool):
    if spool == "/dev/full" and not sys.platform.startswith("linux"):
        pytest.skip("only Linux has a file that is always full")
    r = audio.Recorder(Sound(), None, lambda _: None, lambda _: None, spool=spool)
    r.start()
    r._thread.join()
    assert len(r.stop()) == 50 * audio.CHUNK


@pytest.fixture
def dictated(window, tmp_path, monkeypatch):
    """Something was said, and has just been turned into text or not."""
    monkeypatch.setattr(engine, "DATA_DIR", tmp_path)
    w = window()
    e, pasted = w.engine, []
    e.desktop.focused, e.desktop.clicked = lambda: {"class": "gedit", "title": "x", "terminal": False, "window": 1}, lambda: False
    monkeypatch.setattr(e, "_paste", lambda out, target, **_: pasted.append(out))

    def done(result, **more):
        s = e._new_session({"class": "gedit"})
        s.pcm, s.seconds = [bytes(32000)], 1.0
        for k, v in more.items():
            setattr(s, k, v)
        e.pending.append(s)
        e._on_done(s, result)
        return s
    fill(w.store)
    return w, done, pasted


SAID = {"raw": "a long story " * 600, "text": "A long story. " * 600, "polished": True}


def test_the_words_are_pasted_when_the_history_is_full(dictated):
    w, done, pasted = dictated
    done(SAID)
    assert pasted == [SAID["text"]] and w.store.history() == [] and w.engine.notice == "The disk is full, so this isn't in your history"
    answers = []
    done(SAID, reply=answers.append)
    assert answers == [{"text": SAID["text"].strip()}] and "isn't in your history" in w.engine.notice, "the same for a program that asked"


def test_without_a_history_nothing_is_missing(dictated, monkeypatch):
    w, done, pasted = dictated

    def full(*a):  # the count of words for the day doesn't fit either
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(w.store, "add", full)
    w.config.data["history"] = False
    done(SAID)
    assert pasted == [SAID["text"]] and not w.engine.notice


def test_a_failure_can_still_be_tried_again(dictated, tmp_path):
    w, done, pasted = dictated
    s = done({"error": "Can't reach the speech server " * 200})
    assert w.engine.last is s and w.engine.action == "Try again" and not s.kept and not list((tmp_path / "untranscribed").glob("*.wav"))
