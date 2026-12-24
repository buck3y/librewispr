import os
import shutil
import time
from pathlib import Path

from sotto.inbox import Inbox
from sotto.store import Store

SPEECH = Path(__file__).parent / "data/speech.wav"


def arrive(folder, name, age=60.0):
    shutil.copy(SPEECH, folder / name)
    os.utime(folder / name, (time.time() - age,) * 2)
    return str(folder / name)


def test_only_what_arrives_later_is_given_out_and_only_once(tmp_path):
    store = Store(":memory:")
    arrive(tmp_path, "old.m4a")
    box = Inbox(store)
    box.begin(str(tmp_path))
    first, second = arrive(tmp_path, "b.wav", 90), arrive(tmp_path, "a.MP4", 60)
    (tmp_path / "letter.txt").write_text("x")
    arrive(tmp_path, ".hidden.wav")
    (tmp_path / "empty.wav").write_bytes(b"")
    def look(box):
        return box.take(box.look(str(tmp_path)))
    assert look(box) == "", "it may still be growing"
    assert [look(box) for _ in range(3)] == [first, second, ""], "the oldest first"
    again = Inbox(store)
    assert [look(again) for _ in range(2)] == ["", ""], "not after a restart either"


def test_a_file_that_is_still_arriving_waits(tmp_path):
    box, folder = Inbox(Store(":memory:")), str(tmp_path)
    path = arrive(tmp_path, "zoom.mp4", age=0)
    assert box.look(folder) == [] and box.look(folder) == [], "changed a moment ago"
    with open(path, "ab") as f:
        f.write(b"more")
    os.utime(path, (time.time() - 60,) * 2)
    assert box.look(folder) == [] and [p for p, _ in box.look(folder)] == [path]
    assert box.look(str(tmp_path / "gone")) == []


def test_it_becomes_a_recording_by_itself(window, tmp_path):
    folder = tmp_path / "memos"
    folder.mkdir()
    w = window(inbox=str(folder))
    arrive(folder, "Boat ideas.wav")
    w.notes._look_in()
    assert w.wait(lambda: not w.notes._looking, 5)
    w.notes._look_in()
    assert w.wait(lambda: not w.notes._looking, 5)
    assert [n["name"] for n in w.store.notes()] == ["Boat ideas"]
    assert w.wait(lambda: not w.notes._files, 5)
