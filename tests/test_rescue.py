"""A damaged database: whatever can still be read is there after the next start, and nothing else is ever taken for damage."""
import random
import sqlite3
from types import SimpleNamespace

import pytest

from sotto import app, items, memory, rescue, start
from sotto.store import Store
from test_start import place  # noqa: F401


def full_of(path, n=400):
    s = Store(path)
    with s.db:
        for i in range(n):
            s.db.execute("INSERT INTO history(ts,raw,text,words,speech_s,latency_ms,folder) VALUES(?,?,?,9,3,9,'')", (1.8e9 + i, f"said {i}", f"Said {i}. " + "The hinge is on the bench. " * 4))
        for n in (s.new_note(), s.new_note("meeting")):
            for k in range(30):
                s.add_part(n, k, k * 20.0, "x", f"Part {k}. " + "About the shed and its roof. " * 9)
    s.add("x", "Hello there.", "", 3, 500, True, True)
    s.add_word("Halloran", "hallow ran")
    s.add_snippet("my address", "12 Elm Street")
    s.db.executescript(items.SCHEMA)
    index = memory.Memory(path)
    index.refresh()
    index.close()
    s.db.close()
    return path


def root(path, table):
    with sqlite3.connect(path) as db:
        page = db.execute("SELECT rootpage FROM sqlite_master WHERE name=?", (table,)).fetchone()[0]
    db.close()
    return page


def zero(path, page):
    b = bytearray(path.read_bytes())
    b[(page - 1) * 4096:page * 4096] = bytes(4096)
    path.write_bytes(b)


def test_a_sound_one_is_left_alone(tmp_path):
    path = full_of(tmp_path / "sotto.db")
    store, why = rescue.opened(path)
    assert why == "" and len(store.history(limit=999)) == 401 and [f.name for f in tmp_path.glob("*.db")] == ["sotto.db"]


def test_one_bad_page_costs_only_what_was_on_it(tmp_path):
    path = full_of(tmp_path / "sotto.db")
    zero(path, root(path, "daily"))  # there the app used to start, and every dictation vanished
    waiting = tmp_path / "untranscribed" / "1.wav"
    waiting.parent.mkdir()
    waiting.write_bytes(bytes(64000))
    store, why = rescue.opened(path)
    assert "402 dictations and 2 recordings" in why and store.words()[0]["word"] == "Halloran" and store.snippets()[0]["text"] == "12 Elm Street"
    assert len(store.parts(1)) == len(store.parts(2)) == 30 and store.kept_audio() == {str(waiting)}  # what was waiting for another try still is
    assert store.add("a", "A new one.", "", 1, 1, True, True) and not store._all("SELECT 1 FROM sqlite_master WHERE name='sync_items'")
    assert len(list(tmp_path.glob("sotto.damaged-*.db"))) == 1 and not list(tmp_path.glob("sotto.new*"))
    index = memory.Memory(path)
    assert index.refresh() > 460 and rescue.opened(path)[1] == ""  # the index is made again


def test_whatever_the_damage_it_starts(tmp_path):
    good, rnd = full_of(tmp_path / "good.db").read_bytes(), random.Random(3)
    pages, kept = len(good) // 4096, []
    for i in range(25):
        folder = tmp_path / str(i)
        folder.mkdir()
        b, at = bytearray(good), rnd.randrange(pages) * 4096
        if i % 3 == 0:
            b = b[:max(4096, at)]  # cut off
        else:
            b[at:at + 4096] = bytes(4096) if i % 3 == 1 else rnd.randbytes(4096)
        (folder / "sotto.db").write_bytes(b)
        store, why = rescue.opened(folder / "sotto.db")
        store.personal(), store.notes(), store.habits(), store.sessions(), store.words_said()
        kept.append(len(store.history(limit=999)))
        assert store.add("a", "A new one.", "", 1, 1, True, True)
        store.learn_use("A new one.")
        store.delete_history()
        store.db.close()
    assert sorted(kept)[5] > 350  # one bad page costs little


def test_a_locked_one_is_not_damaged(tmp_path, monkeypatch):
    path = full_of(tmp_path / "sotto.db", 5)

    def locked(*a):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(rescue, "Store", locked)
    with pytest.raises(sqlite3.OperationalError):
        rescue.opened(path)
    assert [f.name for f in tmp_path.glob("*.db")] == ["sotto.db"]


def test_without_room_for_a_new_one_the_damaged_one_stays(tmp_path, monkeypatch):
    path = full_of(tmp_path / "sotto.db", 50)
    zero(path, root(path, "daily"))
    before = path.read_bytes()

    def full(*a):
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(rescue, "_rows", full)
    with pytest.raises(sqlite3.OperationalError):
        rescue.opened(path)
    assert path.read_bytes() == before and [f.name for f in tmp_path.glob("*.db")] == ["sotto.db"]


@pytest.mark.parametrize("room, words", [(0, "the disk is full. Make some room"), (10**10, "can't use its files in")])
def test_a_start_that_fails_says_why(place, monkeypatch, room, words):  # noqa: F811
    said = []

    def no(*a, **k):
        raise sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(app, "send", lambda what, wait: None)
    monkeypatch.setattr(app, "App", no)
    monkeypatch.setattr(start.shutil, "disk_usage", lambda at: SimpleNamespace(free=room))
    monkeypatch.setattr(start, "say", lambda why: said.append(why) or 1)
    assert start.run(["librewispr"]) == 1 and words in said[0]
    start.lock(place).close()  # and it's no longer in the way


def test_the_reason_is_in_a_window(monkeypatch, capsys):
    from PySide6.QtWidgets import QMessageBox
    shown = []
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, why: shown.append((title, why)))
    assert start.say("It doesn't work.") == 1 and shown == [("LibreWispr", "It doesn't work.")] and "It doesn't work." in capsys.readouterr().err


def test_a_full_disk_doesnt_keep_the_window_from_opening(window, monkeypatch):
    def full(*a, **k):
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(app.Store, "prune", full)
    w = window(keep_days=30, tidied={"last": 0, "from": 0})
    w.hub.prune(sure=True)
    assert w.complaints == [] and w.win.isVisible()
