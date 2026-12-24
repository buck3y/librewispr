"""The index when things go wrong: a full disk, two programs at once, and an end without a warning."""
import json
import random
import signal
import sqlite3
import subprocess
import sys
import textwrap
import time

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
        print("fine")
    """)
    others = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path / "sotto.db"), str(i)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(3)]
    n = 0
    while any(p.poll() is None for p in others):
        say(s, f"The walrus number {n} is on the beach", "2026-08-01 08:40")
        if n % 5 == 4:
            s.delete_history(s.history()[0]["id"])
        n += 1
        time.sleep(0.02)
    said = [p.communicate() for p in others]
    assert [out for out, _ in said] == ["fine\n"] * 3, said
    m.refresh()
    rows = whole(tmp_path / "sotto.db")
    assert len(rows) == len(s.history(limit=9999)) + 1 and n > 20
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
