"""The first start with ~/.sotto, for somebody who has used Sotto for a while."""
import json
import os
import shutil
import subprocess
import sys

import pytest

from sotto.shelf import moving
from sotto.store import Store


@pytest.fixture
def before(tmp_path, monkeypatch):
    """What an earlier version left behind: words, dictations, a failed one with its sound, and a recording with a slide."""
    data, config = tmp_path / "data", tmp_path / "config"
    for name, path in {"DATA_DIR": data, "CONFIG_DIR": config, "INDEX": data / "index.db", "SETTINGS": data / "settings.json", "WORK": data / "work", "OLD_INDEX": data / "sotto.db", "OLD_SETTINGS": config / "config.json", "REMAKE": data / "make-new-index"}.items():
        monkeypatch.setattr(moving, name, path)
    (data / "untranscribed").mkdir(parents=True)
    (data / "recordings/1/slides").mkdir(parents=True)
    config.mkdir()
    s = Store(data / "sotto.db")
    s.add_word("Zed", "set")
    s.add("raw", "Text", "app", 1.0, 100, True, True, "/x")
    (data / "untranscribed/7.wav").write_bytes(b"sound")
    s.add_failed("app", 1.0, "no server", str(data / "untranscribed/7.wav"))
    s.add_failed("app", 1.0, "no server", "/somewhere/else/8.wav")
    n = s.new_note()
    s.add_part(n, 0, 0.0, "raw", "Said")
    (data / "recordings/1/slides/0001.jpg").write_bytes(b"picture")
    (data / "recordings/1/00001-0-1.wav").write_bytes(b"piece")
    s.set_slide(n, 1, 0.0, str(data / "recordings/1/slides/0001.jpg"), "words")
    s.db.close()
    (config / "config.json").write_text(json.dumps({"sound": "off", "setup_done": True}))
    return data


def everything(folder):
    return {str(p.relative_to(folder)): (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.rglob("*")) if p.is_file() and not p.name.endswith(("-shm", "-wal"))}


def test_everything_comes_along_and_the_old_places_stay(before):
    was = everything(before.parent)
    assert moving.begin() == "ready"
    s = Store(moving.INDEX)
    assert [w["word"] for w in s.words()] == ["Zed"] and len(s.history()) == 3
    assert {r["audio"] for r in s.history()} == {"", str(before / "work/untranscribed/7.wav"), "/somewhere/else/8.wav"}
    assert s.slides(1)[0]["picture"] == str(before / "work/recordings/1/slides/0001.jpg")
    assert (before / "work/recordings/1/00001-0-1.wav").read_bytes() == b"piece" and json.loads(moving.SETTINGS.read_text())["sound"] == "off"
    s.add_word("Later")
    (before / "work/untranscribed/7.wav").unlink()
    now = everything(before.parent)
    assert {k: v for k, v in now.items() if k in was} == was
    assert moving.old() == [before / "sotto.db", before.parent / "config/config.json", before / "recordings", before / "untranscribed"]


def test_it_happens_once(before):
    moving.begin()
    s = Store(moving.INDEX)
    s.delete_word(s.words()[0]["id"])
    s.db.close()
    assert moving.begin() and Store(moving.INDEX).words() == []
    for f in before.glob("index.db*"):  # thrown away, to have a new one made from the folder: not from what there was before
        f.unlink()
    assert moving.begin() == "again" and not moving.INDEX.exists()


def test_no_room_means_the_old_places_for_now(before, monkeypatch):
    was = everything(before.parent)
    monkeypatch.setattr(moving, "_settle", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    assert moving.begin() == "old" and everything(before.parent).keys() - was.keys() <= {"data/work/untranscribed/7.wav", "data/work/recordings/1/00001-0-1.wav", "data/work/recordings/1/slides/0001.jpg"}
    monkeypatch.undo()


def test_a_damaged_old_database_is_not_taken(before):
    (before / "sotto.db").write_bytes(b"not a database" * 1000)
    assert moving.begin() == "old" and not moving.INDEX.exists()


def test_nothing_from_before(tmp_path, monkeypatch):
    for name in ("DATA_DIR", "CONFIG_DIR", "WORK"):
        monkeypatch.setattr(moving, name, tmp_path / "new")
    for name in ("INDEX", "SETTINGS", "OLD_INDEX", "OLD_SETTINGS"):
        monkeypatch.setattr(moving, name, tmp_path / "new" / name)
    assert moving.begin() == "ready" and list((tmp_path / "new").iterdir()) == [] and moving.old() == []


@pytest.mark.skipif(os.name == "nt", reason="needs a signal")
def test_killed_in_the_middle(before):
    """kill -9 at any point of it, and then once more in peace."""
    script = """
import os, signal, sys
from pathlib import Path
from sotto.shelf import moving
at, data = int(sys.argv[1]), Path(sys.argv[2])
moving.DATA_DIR, moving.CONFIG_DIR, moving.WORK = data, data.parent / "config", data / "work"
moving.INDEX, moving.SETTINGS, moving.OLD_INDEX, moving.OLD_SETTINGS = data / "index.db", data / "settings.json", data / "sotto.db", data.parent / "config/config.json"
n = 0
def tick(event, args):
    global n
    if event in ("open", "os.rename", "os.link", "os.remove", "os.mkdir", "os.chmod", "sqlite3.connect", "sqlite3.connect/handle"):
        n += 1
        if n == at:
            os.kill(os.getpid(), signal.SIGKILL)
sys.addaudithook(tick)
assert moving.begin()
print("done")
"""
    was, at = everything(before.parent), 0
    while True:
        at += 1
        r = subprocess.run([sys.executable, "-c", script, str(at), str(before)], capture_output=True, text=True)
        if r.returncode == 0:
            break
        assert r.returncode == -9, r.stderr
        now = everything(before.parent)
        assert {k: v for k, v in now.items() if k in was} == was
        assert moving.begin()
        s = Store(moving.INDEX)
        assert len(s.words()) == 1 and len(s.history()) == 3 and s.slides(1) and (before / "work/recordings/1/slides/0001.jpg").read_bytes() == b"picture" and "off" in moving.SETTINGS.read_text()
        s.db.close()
        shutil.rmtree(before / "work")
        for f in (*before.glob("index*"), *before.glob("settings*")):
            f.unlink()
    assert at > 8


def test_a_new_index_is_made_when_the_old_one_is_damaged_or_somebody_wants_one(before):
    moving.begin()
    moving.INDEX.write_bytes(b"not a database" * 1000)
    assert moving.begin() == "again" and not moving.INDEX.exists() and (before / "index-before.db").read_bytes().startswith(b"not a")
    s = Store(moving.INDEX)
    assert s.words() == []  # the folder has them
    s.add_word("Later")
    s.db.close()
    moving.finished()
    assert not list(before.glob("index-before*"))
    assert moving.begin() == "ready"
    moving.REMAKE.touch()
    assert moving.begin() == "again" and moving.begin() == "again" and not moving.REMAKE.exists()
    Store(moving.INDEX).db.close()
    assert moving.begin() == "ready"


def test_sound_that_waits_for_its_text_survives_a_new_index(before):
    moving.begin()
    work = before / "work"
    (work / "untranscribed/1766500000000000000.wav").write_bytes(b"x" * 32044)
    for note, name in (("2", "00003-1000-1766500100000-you.wav"), ("1", "00001-0-1.wav")):
        (work / f"recordings/{note}").mkdir(exist_ok=True)
        (work / f"recordings/{note}/{name}").write_bytes(b"x" * 44)
    (work / "recordings/9/slides").mkdir(parents=True)
    moving.again()
    assert moving.begin() == "again"
    s = Store(moving.INDEX)
    moving.leftovers(s)
    failed = s.history()
    assert {f["audio"] for f in failed} == {str(work / "untranscribed/7.wav"), str(work / "untranscribed/1766500000000000000.wav")} and any(f["ts"] == 1766500000 and f["speech_s"] == 1 for f in failed)
    assert len(s.notes()) == 2 and {f.name for n in s.notes() for f in (work / f"recordings/{n['id']}").glob("*.wav")} == {"00001-0-1.wav", "00003-1000-1766500100000-you.wav"} and 1766500100 in [n["started"] for n in s.notes()]
