"""One line for all texts: each is typed once, in the order in which it was said, and waits for nothing it doesn't need."""
import sqlite3
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from test_ahead import RATE, Ears, record, sound
from test_paste import desk  # noqa: F401

from sotto import audio, engine, presence
from sotto.learn import Personal
from sotto.store import Store


LOUD = b"\1\0" * RATE  # a second of it


def said(e, n):
    """So many dictations that are being worked on, in the order in which they were said."""
    out = [e._new_session(e.desktop.focused()) for _ in range(n)]
    e.pending += out
    return out


def ready(e, session, words, **more):
    e._on_done(session, {"raw": words, "text": words, "polished": False, **more})


@pytest.fixture
def held(desk, monkeypatch):
    """The key can be held, without a microphone."""
    e = desk.engine

    def hold(on, free=False):
        e.recorder, e._free = SimpleNamespace(stop=lambda: b"", source=SimpleNamespace(name="")) if on else None, free
    yield hold
    hold(False)


# --- whose turn it is -------------------------------------------------------------------------------------------

def test_what_waited_for_the_key_is_typed_when_it_goes_up(desk, held, monkeypatch):
    """It used to wait until the next dictation had been worked out as well: twelve seconds for the first of six."""
    e = desk.engine
    one, = said(e, 1)
    held(True)
    ready(e, one, "One.")
    desk.wait(seconds=0.2)
    assert not desk.desk.pasted
    s = e._new_session(e.desktop.focused())
    e.session, e.recorder = s, SimpleNamespace(said_all=True, over=True, muted=False, total=9, pause=0.0, loud=[], around=lambda at: "", stop=lambda: b"", source=SimpleNamespace(name=""))
    monkeypatch.setattr(s, "finish", lambda *a: None)
    e.stop()
    assert desk.wait(lambda: desk.desk.pasted == ["One."], 0.5) and e.pending == [s]


def test_listening_without_the_key_lets_the_text_before_it_go(desk, held):
    e = desk.engine
    one, = said(e, 1)
    held(True)
    ready(e, one, "One.")
    e._free, e._sure = True, True
    e._settle()
    assert desk.wait(lambda: desk.desk.pasted == ["One."], 0.5)


def test_the_order_is_the_one_in_which_it_was_said(desk):
    e = desk.engine
    one, two, three = said(e, 3)
    ready(e, three, "Three.")
    ready(e, two, "Two.")
    desk.wait(seconds=0.2)
    assert not desk.desk.pasted
    ready(e, one, "One.")
    assert desk.wait(lambda: len(desk.desk.pasted) == 3, 5) and desk.desk.pasted == ["One.", " Two.", " Three."]


def test_one_that_hangs_holds_the_others_up_for_a_few_seconds_only(desk, monkeypatch):
    monkeypatch.setattr(engine, "TURN_S", 0.4)
    e = desk.engine
    one, two = said(e, 2)
    ready(e, two, "Two.")
    begun = time.monotonic()
    assert desk.wait(lambda: desk.desk.pasted == ["Two."], 2) and 0.35 < time.monotonic() - begun < 1
    ready(e, one, "One.")
    assert desk.wait(lambda: len(desk.desk.pasted) == 2, 2), "late, but not lost"


def test_nothing_comes_between_the_beginning_and_the_end_of_a_long_one(desk, monkeypatch):
    monkeypatch.setattr(engine, "TURN_S", 0.1)
    e = desk.engine
    one, two = said(e, 2)
    one.sent, one.sent_to = "The beginning.", 1
    ready(e, two, "Two.")
    desk.wait(seconds=0.4)
    assert not desk.desk.pasted
    ready(e, one, "The beginning. The end.")
    assert desk.wait(lambda: len(desk.desk.pasted) == 2, 3) and desk.desk.pasted[0].strip() == "The end."


def test_an_agent_gets_its_answer_at_once(desk):
    e, got = desk.engine, []
    one, two = said(e, 2)
    two.reply = got.append
    ready(e, two, "Yes.")
    assert got == [{"text": "Yes."}]
    three, = said(e, 1)
    e.pending.remove(one)
    four = one
    four.reply = got.append
    e.pending.append(four)
    ready(e, three, "Three.")
    assert desk.wait(lambda: desk.desk.pasted == ["Three."], 1), "and holds nobody else up"


# --- the disk ---------------------------------------------------------------------------------------------------

def test_the_words_do_not_wait_for_the_disk(desk, monkeypatch):
    e, order, add = desk.engine, [], desk.engine.store.add
    monkeypatch.setattr(e.store, "add", lambda *a: (order.append("history"), time.sleep(0.5), add(*a))[2])
    paste = desk.desk.paste
    desk.desk.paste = lambda target: (order.append("keys"), paste(target))
    one, = said(e, 1)
    begun = time.monotonic()
    ready(e, one, "Some words.")
    assert desk.wait(lambda: order, 1) and time.monotonic() - begun < 0.3
    assert desk.wait(lambda: e.store.history(limit=1), 5) and order == ["keys", "history"] and desk.desk.pasted == ["Some words."]


def test_whoever_asks_for_the_last_text_finds_it_in_the_history(desk):
    e = desk.engine
    one, = said(e, 1)
    ready(e, one, "Some words.")
    id_, words, raw = e.last_text()
    assert id_ > 0 and (words, raw) == ("Some words.", "Some words.") and len(e.store.history(limit=5)) == 1


def test_somebody_else_who_is_writing_is_waited_for_without_standing_still(desk, tmp_path):
    e = desk.engine
    e.store = Store(tmp_path / "x.db")
    other = sqlite3.connect(tmp_path / "x.db", isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    one, = said(e, 1)
    begun = time.monotonic()
    ready(e, one, "Some words.")
    assert desk.wait(lambda: desk.desk.pasted, 0.5) and time.monotonic() - begun < 0.3
    desk.wait(seconds=0.6)
    assert not e.store.history(limit=1) and not e.notice
    other.execute("COMMIT")
    assert desk.wait(lambda: len(e.store.history(limit=5)) == 1, 2)
    other.close()


def test_the_sound_stays_until_the_words_are_in_the_history(desk, tmp_path, monkeypatch):
    """Killed in between, the next start still finds it."""
    e = desk.engine
    one, = said(e, 1)
    one.spool = tmp_path / "live-1.pcm"
    one.spool.write_bytes(b"x")
    there = []
    add = e.store.add
    monkeypatch.setattr(e.store, "add", lambda *a: (there.append(one.spool.exists()), add(*a))[1])
    ready(e, one, "Some words.")
    assert desk.wait(lambda: not one.spool.exists(), 3) and there == [True]


def test_an_old_database_gets_its_columns_once(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE dictionary(id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE, sounds TEXT NOT NULL DEFAULT '')")
    db.execute("INSERT INTO dictionary(word) VALUES('Kubernetes')")
    db.commit()
    db.close()
    wrong = []

    def start():
        try:
            Store(path).db.close()
        except sqlite3.Error as error:
            wrong.append(error)
    copies = [threading.Thread(target=start) for _ in range(6)]
    [t.start() for t in copies]
    [t.join() for t in copies]
    store = Store(path)
    assert not wrong and not store._missing() and [t.word for t in store.personal().terms] == ["Kubernetes"]


def test_nothing_on_the_disk_stands_before_the_microphone_or_the_keys(desk, monkeypatch, tmp_path):
    """The interface's thread may read what it has open. It opens, renames and deletes no file, and starts no program."""
    e, seen, watch = desk.engine, [], [False]
    here = threading.get_ident()

    def hook(event, args):
        if watch[0] and threading.get_ident() == here and event in ("open", "os.rename", "os.remove", "subprocess.Popen"):
            if event != "open" or isinstance(args[0], str) and not args[0].endswith((".pyc", ".py")) and args[2] & 3:  # only those that write
                seen.append((event, args[0]))
    sys.addaudithook(hook)
    monkeypatch.setattr(presence, "FILE", tmp_path / "state")
    monkeypatch.setattr(engine, "DATA_DIR", tmp_path)
    opened = []

    class Later:
        name, on = "", True

        def read(self):
            opened.append(1)
            time.sleep(0.02)
            return b"\1\0" * (audio.CHUNK // 2) if self.on else b""

        def stop(self):
            self.on = False
        close = stop
    monkeypatch.setattr(e, "_microphone", lambda since: Later())
    monkeypatch.setattr(engine.Session, "run", lambda self: None)
    watch[0] = True
    e._start(free=False)
    assert desk.wait(lambda: opened, 1)
    watch[0] = False
    e.cancel(silent=True)
    one, = said(e, 1)
    paste = desk.desk.paste
    desk.desk.paste = lambda target: (watch.__setitem__(0, False), paste(target))
    watch[0] = True
    ready(e, one, "Some words.")
    assert desk.wait(lambda: desk.desk.pasted, 1)
    watch[0] = False
    assert not seen


# --- what was heard ---------------------------------------------------------------------------------------------

@pytest.fixture
def heard(tmp_path, monkeypatch):
    voices = []
    monkeypatch.setattr(audio, "voice", lambda pcm, own=(), least=5: bool(np.frombuffer(pcm, dtype="<i2").any()) if voices == [] else voices.pop(0))
    ears, got, there = Ears(tmp_path), {}, threading.Event()
    s = engine.Session(ears, None, Personal(), [], lambda s, result: (got.update(result), there.set()))
    s.ears, s.got, s.there, s.voices = ears, got, there, voices
    s.start()
    yield s
    s.abandon()


def test_no_model_is_asked_about_a_silent_end(heard):
    asked = []
    heard.ears.transcribe = lambda pcm, talk="", over=None: asked.append(len(pcm)) or "Words that were said"
    heard.feed(LOUD * 12)
    heard.finish(bytes(RATE), time.monotonic(), said_all=True)
    assert heard.there.wait(2) and len(asked) == 1 and heard.got["text"] == "Words that were said"


def test_all_of_a_dictation_is_always_heard(heard):
    """Somebody who talks very quietly may not be taken for a voice. The model still gets to hear it, and what it understands counts."""
    heard.ears.transcribe = lambda pcm, talk="", over=None: "Whispered, but understood all the same"
    heard.finish(bytes(RATE * 6), time.monotonic(), said_all=True)
    assert heard.there.wait(2) and heard.got["text"].startswith("Whispered")


def test_nothing_understood_is_no_failure(heard):
    heard.ears.transcribe = lambda pcm, talk="", over=None: ""
    heard.finish(LOUD * 3, time.monotonic())
    assert heard.there.wait(2) and heard.got.get("text") == "" and heard.talked


def test_nor_is_much_of_it_left_out(heard):
    words = iter(["Words that were said", "and four more seconds, very quietly"])
    heard.ears.transcribe = lambda pcm, talk="", over=None: next(words)
    heard.feed(LOUD * 12)
    heard.finish(bytes(RATE * 8), time.monotonic(), said_all=True)
    assert heard.there.wait(2) and "very quietly" in heard.got["text"]


def test_a_quiet_last_word_is_still_heard(heard):
    asked = []
    heard.ears.transcribe = lambda pcm, talk="", over=None: asked.append(len(pcm)) or ("Words that were said" if len(asked) == 1 else "quietly")
    heard.feed(LOUD * 12)
    heard.finish(LOUD, time.monotonic(), said_all=True)
    assert heard.there.wait(2) and len(asked) == 2 and "quietly" in heard.got["text"]


def test_words_made_up_from_a_silent_piece_do_not_count(heard):
    words = iter(["Words that were said", "Okay.", "and some more words"])
    heard.ears.transcribe = lambda pcm, talk="", over=None: next(words)
    heard.feed(LOUD * 12)
    heard.feed(bytes(RATE * 2))
    heard.finish(LOUD * 3, time.monotonic())
    assert heard.there.wait(2) and "Okay" not in heard.got["text"] and "some more" in heard.got["text"]


def test_a_failure_waits_until_somebody_has_stopped_talking(heard):
    """It used to be reported at once, when nobody was waiting for it yet. Then the pill went on for ever, and nothing was kept."""
    def broken(pcm, talk="", over=None):
        raise RuntimeError
    heard.ears.transcribe = broken
    heard.feed(sound(12))
    assert not heard.there.wait(0.2)
    heard.look(sound(2))
    heard.feed(sound(9))
    heard.finish(sound(2), time.monotonic())
    assert heard.there.wait(2) and "went wrong" in heard.got["error"] and len(heard.pcm) == 3


def test_the_look_that_belongs_to_a_piece_is_known_however_late_its_turn_comes(heard):
    """The next piece may have been looked at by then. The words were thrown away, and heard once more."""
    slow, asked = threading.Event(), []
    heard.ears.peek = lambda pcm, talk, wanted: "Looked at before"
    heard.look(LOUD * 4)
    time.sleep(0.1)
    heard.ears.transcribe = lambda pcm, talk="", over=None: asked.append(len(pcm)) or "Heard once more"
    heard.ears.peek = lambda pcm, talk, wanted: slow.wait(1) and "The end"
    heard._hearing = None
    heard.feed(LOUD * 4 + bytes(RATE), said_all=True)
    heard.look(LOUD * 2)
    slow.set()
    time.sleep(0.05)
    heard.finish(LOUD * 2 + bytes(RATE), time.monotonic(), said_all=True)
    assert heard.there.wait(2) and heard.got["raw"] == "Looked at before The end" and not asked


# --- the microphone ---------------------------------------------------------------------------------------------

def test_a_microphone_that_begins_with_nothing_says_nothing_about_the_room():
    """20 ms of zeros made a room count as speech for seconds, so nobody's last word seemed to be the last."""
    vad = audio.PauseDetector()
    for db in [-180.0] * 3 + [-55.0] * 20:
        vad.feed(db)
    assert not vad.spoke and vad.quiet_ms == 23 * 20
    vad.feed(-30.0)
    assert vad.spoke and vad.quiet_ms == 0
    gate = audio.PauseDetector()
    for db in [-180.0] * 5 + [-35.0] * 3 + [-180.0] * 15:
        gate.feed(db)
    gate.feed(-62.0)
    assert gate.quiet_ms == 0, "one that is silent between the words lets nothing through that isn't speech"


def test_the_loudest_moment():
    tone = (3000 * np.sin(np.arange(RATE) / 5)).astype("<i2").tobytes()
    assert audio.loudest(b"") == audio.loudest(bytes(100)) == -180 and audio.loudest(bytes(RATE)) < -150 and -25 < audio.loudest(bytes(RATE) + tone) < -20


def test_an_offset_is_not_loud():
    x = np.full(320, 800, dtype=np.float32)
    assert audio.loudness(x) < audio.NOTHING_DB
    tone = 300 * np.sin(np.arange(320) / 5).astype(np.float32)
    assert abs(audio.loudness(tone + 800) - audio.loudness(tone)) < 0.5


def test_somebody_who_holds_the_key_in_silence_waits_for_nothing():
    r, looks, pieces = record((0, 2))
    assert r.said_all and not looks and not pieces


def test_an_agent_that_asks_at_once_hears_of_the_last_dictation(desk):  # noqa: F811
    """What was said goes into the history once it has been typed. Somebody who asks before that must not get the one before."""
    e = desk.engine
    one, = said(e, 1)
    ready(e, one, "The newest words.")
    assert not e.store.history(limit=5)
    answers = []
    hub = SimpleNamespace(answered=SimpleNamespace(emit=lambda key, line: answers.append(line)))
    a = SimpleNamespace(_serial=iter([1]), _asking={}, engine=e, hub=hub, store=e.store)
    from sotto import app
    app.App._request(a, SimpleNamespace(disconnected=SimpleNamespace(connect=lambda f: None)), '{"do": "nothing that exists"}')
    assert [h["text"] for h in e.store.history(limit=5)] == ["The newest words."]
    assert desk.wait(lambda: e._ours is None, 3)  # or it would go on in the middle of another test


def test_a_long_paragraph_leaves_little_for_the_end():
    """Somebody waits for the last piece only, so it should be a short one, however long they talked."""
    from test_ahead import HUSH, TALK
    r, _, pieces = record(*[part for _ in range(12) for part in ((TALK, 2.4), (HUSH, 0.35))], soon="long")
    seconds = [n / 2 / RATE for n, _ in pieces]
    assert len(pieces) >= 3 and all(6 <= s < 9 for s in seconds) and len(r.so_far) / 2 / RATE < 9
