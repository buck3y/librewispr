"""The index when things go wrong: a full disk, two programs at once, and an end without a warning."""
import json
import random
import signal
import sqlite3
import subprocess
import sys
import textwrap
import time
from contextlib import suppress

import pytest

from sotto import memory, recall
from sotto.client import Client
from sotto.config import Config
from sotto.memory import Memory
from sotto.recall import Recall
from sotto.store import Store
from tests.test_memory import NOW, record, say
from tests.test_notes import fill
from tests.test_recall import Model, citing


@pytest.fixture
def old(tmp_path):
    """Something was said, and is in the index."""
    s = Store(tmp_path / "sotto.db")
    say(s, "The spare key is with Mrs. Halloran", "2026-07-23 08:40", "WhatsApp")
    record(s, "Tides", "lecture", "2026-09-14 18:00", (0, "Barnacles sit high"))
    m = Memory(tmp_path / "sotto.db")
    m.refresh()
    yield s, m
    m.close()
    s.db.close()


def whole(path) -> list:
    """What the index says, after making sure that it's sound."""
    db = sqlite3.connect(path)
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    db.execute("INSERT INTO said(said) VALUES('integrity-check')")  # raises if it isn't
    rows = db.execute("SELECT m.source, m.ref, m.n, m.kind, s.words, s.about FROM moments m JOIN said s ON s.rowid=m.id ORDER BY 1, 2, 3").fetchall()
    assert len(rows) == db.execute("SELECT COUNT(*) FROM said").fetchone()[0] == db.execute("SELECT COUNT(*) FROM moments").fetchone()[0]
    db.close()
    return rows


def test_a_full_disk_does_not_keep_anybody_from_asking(old, tmp_path, monkeypatch):
    s, m = old
    say(s, "The new spare key is under the mat", "2026-08-01 08:40")
    for full in (s, m):
        fill(type("Has", (), {"db": full.db}))
    monkeypatch.setattr(m, "refresh", lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("database or disk is full")))
    monkeypatch.setattr(Client, "writer", property(lambda c: "builtin"))
    c = Client(Config(tmp_path / "c.json"))
    c.ask = Model(citing("Mrs. Halloran has it", "Halloran"))
    a = Recall(c, m).ask("Who has the spare key?", now=NOW)
    assert a.found and a.text == "Mrs. Halloran has it." and not a.trouble, "what is in the index is still found"


def test_what_was_switched_off_is_not_searched_on_a_full_disk_either(old, tmp_path, monkeypatch):
    s, m = old
    m._kinds = lambda: ("dictation",)
    monkeypatch.setattr(m, "rebuild", lambda: (_ for _ in ()).throw(sqlite3.OperationalError("database or disk is full")))
    assert not m.find("Where do barnacles sit?", now=NOW).moments and m.find("Who has the spare key?", now=NOW).moments


def test_an_answer_always_comes(old, tmp_path, monkeypatch):
    """Whatever goes wrong: otherwise the card would say "Looking" for ever."""
    s, m = old
    monkeypatch.setattr(m, "find", lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("disk I/O error")))
    a = Recall(Client(Config(tmp_path / "c.json")), m).ask("Who has the spare key?", now=NOW)
    assert a.trouble and not a.found and recall.as_text(a)


def test_no_room_for_the_index_on_the_first_start(tmp_path, monkeypatch):
    """It's made as soon as there is some, and as a whole: with a rule missing, deleted words would stay in the file."""
    path = tmp_path / "sotto.db"
    monkeypatch.setattr(memory, "prepare", lambda db: "")
    s = Store(path)
    say(s, "The spare key is with Mrs. Halloran", "2026-07-23 08:40")
    monkeypatch.undo()
    fill(s)
    assert "full" in memory.prepare(s.db) and not s.db.execute("SELECT 1 FROM sqlite_master WHERE name IN ('said', 'moments', 'unread', 'history_new')").fetchone()
    s.db.close()
    m = Memory(path)
    assert m.find("Who has the spare key?", now=NOW).moments and not m.trouble
    assert [tuple(r) for r in m.db.execute("SELECT * FROM said_config WHERE k='secure-delete'")] == [("secure-delete", 1)] or not memory.OVERWRITES
    m.close()


def test_two_programs_with_different_settings_agree(old, tmp_path):
    """A conversation in a terminal goes on while a kind is switched off in the app. The terminal must not bring it back."""
    from sotto import ask
    s, m = old
    config = Config(tmp_path / "config.json")
    config.save()
    here = Memory(tmp_path / "sotto.db", ask.kinds_now(tmp_path / "config.json"))
    assert here.find("barnacles", now=NOW).moments
    config.set("memory_recordings", False)
    m._kinds = lambda: recall.kinds(config)
    m.refresh()
    assert not here.find("barnacles", now=NOW).moments and not m.find("barnacles", now=NOW).moments
    assert not m.db.execute("SELECT 1 FROM moments WHERE source<>'history'").fetchone()
    here.close()


def test_a_dictation_does_not_wait_until_everything_is_read(tmp_path, monkeypatch):
    """After an update a long history goes into the index. In between, the database is left alone for as long as it was held: others only look now and then whether it's free."""
    s, m, pauses, real = Store(tmp_path / "sotto.db"), Memory(tmp_path / "sotto.db"), [], time.sleep
    with s.db:
        s.db.executemany("INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms) VALUES(?,'',?,'Slack',1,1,1)", ((NOW - i * 900, f"The walrus number {i} is on the beach") for i in range(1100)))
    monkeypatch.setattr(memory.time, "sleep", lambda s: (pauses.append(s), real(s)))
    began = time.monotonic()
    assert m.refresh() == 1100
    held = time.monotonic() - began - sum(pauses)
    assert len(pauses) == 5 and all(0 < p <= 0.12 for p in pauses) and sum(pauses) > min(0.3, held / 2)
    m.close()


@pytest.mark.parametrize("what", ["recording", "dictation", "slide", "too old"])
def test_deleting_while_another_program_writes(tmp_path, what):
    """When the tables were made again, SQLite reads up on them in the middle of deleting. If somebody writes in that moment, it used to say "database is locked" at once."""
    s, m, seen = Store(tmp_path / "sotto.db"), Memory(tmp_path / "sotto.db"), []
    for _ in range(2):
        say(s, "The spare key is with Mrs. Halloran", "2025-07-23 08:40")
        n = record(s, "Tides", "lecture", "2025-09-14 18:00", (0, "Barnacles sit high"))
        s.set_slide(n, 1, 0, "0001.jpg", "Spring tides")
    m.refresh()
    other = sqlite3.connect(tmp_path / "sotto.db", timeout=0, isolation_level=None)

    def meanwhile(statement: str) -> None:
        if "said_config" in statement:
            seen.append(statement)
            with suppress(sqlite3.OperationalError):  # it has to wait
                other.execute("INSERT INTO inbox VALUES(?, 1)", (len(seen),))

    def delete(n: int) -> None:
        {"recording": s.delete_note, "dictation": s.delete_history, "slide": lambda n: s.drop_slide(n, 1), "too old": lambda n: s.prune(30)}[what](n)
    delete(1)
    m.rebuild()
    s.db.set_trace_callback(meanwhile)
    delete(2)
    s.db.set_trace_callback(None)
    assert seen
    m.close()


def test_two_programs_at_once(old, tmp_path):
    """The app, a terminal and the program of an agent: each reads what is new, and one of them makes the index again now and then."""
    s, m = old
    code = textwrap.dedent("""
        import sys, time
        from sotto.memory import Memory
        m, end = Memory(sys.argv[1]), time.time() + 4
        while time.time() < end:
            if sys.argv[2] == "1":
                m.rebuild()
            for q in ("Who has the spare key?", "What about the walrus?", "What did we tell them about barnacels?"):
                m.find(q)
            time.sleep(0.05)
        print("fine")
    """)
    others = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path / "sotto.db"), str(i)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(3)]
    n = 0
    while any(p.poll() is None for p in others):
        began = time.monotonic()
        try:
            say(s, f"The walrus number {n} is on the beach", "2026-08-01 08:40")
            if n % 5 == 4:
                s.delete_history(s.history()[0]["id"])
        except sqlite3.Error as e:
            raise AssertionError(f"round {n}, after {time.monotonic() - began:.2f} s: {e.sqlite_errorname}") from e
        n += 1
        time.sleep(0.02)
    said = [p.communicate() for p in others]
    assert [out for out, _ in said] == ["fine\n"] * 3, said
    m.refresh()
    rows = whole(tmp_path / "sotto.db")
    assert len(rows) == len(s.history(limit=9999)) + 1 and n > 5
    assert [tuple(r) for r in m.db.execute("SELECT * FROM said_config WHERE k='secure-delete'")] == [("secure-delete", 1)] or not memory.OVERWRITES


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no such signal")
def test_killed_while_the_index_is_written(tmp_path):
    """At any moment. The next start goes on where that one ended, and has all of it."""
    path = tmp_path / "sotto.db"
    s = Store(path)
    with s.db:
        s.db.executemany("INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms) VALUES(?,'',?,'Slack',1,1,1)", ((NOW - i * 900, f"The walrus number {i} is on the beach with {i % 7} others") for i in range(3000)))
    for i in range(5):
        record(s, f"Tides {i}", "lecture", f"2026-09-1{i} 18:00", *((k * 9, f"Barnacles sit high, part {k}") for k in range(60)), written="### Shore (0:00)\n\n- Barnacles")
    code = textwrap.dedent("""
        import sys
        from sotto.memory import Memory
        m = Memory(sys.argv[1])
        print("go", flush=True)
        while True:
            m.refresh()
            m.rebuild()
    """)
    dice = random.Random(7)
    for i in range(12):
        p = subprocess.Popen([sys.executable, "-c", code, str(path)], stdout=subprocess.PIPE)
        p.stdout.readline()
        time.sleep(dice.random() * 0.5)
        p.send_signal(signal.SIGKILL)
        p.wait()
        if i % 3 == 0:
            s.delete_history(s.history(limit=1)[0]["id"])
            say(s, f"Said after the end number {i}", "2026-12-01 09:00")
    m = Memory(path)
    m.refresh()
    rows = whole(path)
    assert len(rows) == 3000 + 5 * 61
    m.rebuild()
    m.refresh()
    assert whole(path) == rows and json.loads(m.db.execute("SELECT made FROM memory").fetchone()[0])[0] == memory.FORMAT
    m.close()
