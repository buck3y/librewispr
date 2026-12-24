"""The history as a file for each day in ~/.sotto."""
import json
import random
import shutil
import time

import pytest
from test_shelf import Desk
from test_shelf_recordings import settled

from sotto.shelf import history, swap

NOON = 1766520000  # December 23, 2025, whatever the time zone


@pytest.fixture
def desk(tmp_path, monkeypatch):
    if not hasattr(time, "tzset"):
        pytest.skip("Windows can't change the time zone of one program")
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    d = Desk(tmp_path)
    assert d.look()
    yield d
    monkeypatch.undo()
    time.tzset()


def say(desk, text, at=NOON, app="ghostty", folder="/x/my-project", raw="", **more):
    desk.store.add(raw or f"uh {text}", text, app, 1.5, 200, True, True, folder)
    id_ = desk.store._all("SELECT max(id) AS id FROM history")[0]["id"]
    # as if it had been said then
    for k, v in {"ts": at, **more}.items():
        desk.store.db.execute(f"UPDATE history SET {k}=? WHERE id=?", (v, id_))
    desk.store.db.execute("UPDATE lines SET day=strftime('%Y-%m-%d', ?1, 'unixepoch', 'localtime'), at=strftime('%H:%M:%S', ?1, 'unixepoch', 'localtime') WHERE id=?2", (at, id_))
    with desk.store.db:
        desk.store.db.execute("INSERT INTO shelf(name) SELECT 'history/' || day FROM lines WHERE id=? AND 'history/' || day NOT IN (SELECT name FROM shelf)", (id_,))
        desk.store.db.execute("UPDATE shelf SET dirty=dirty+1 WHERE name=(SELECT 'history/' || day FROM lines WHERE id=?)", (id_,))
    return id_


def texts(desk):
    return [r["text"] for r in reversed(desk.store.history())]


def whole(desk):
    return [{k: v for k, v in r.items() if k != "id"} for r in desk.store._all("SELECT * FROM history WHERE text<>'' ORDER BY ts, raw")]


def test_what_it_looks_like(desk):
    say(desk, "Fix the read selection function.")
    say(desk, "Hello.\n\nSecond paragraph.", NOON + 65.25, "slack", "")
    desk.store.add_failed("x", 1.0, "no server", "/x.wav")
    desk.round()
    assert desk.file("history/2025-12-23.md") == (
        "# Tuesday, December 23, 2025\n\n## 12:00:00 · ghostty · in my-project\n\nFix the read selection function.\n\n## 12:01:05 · slack\n\nHello.\n\nSecond paragraph.\n")
    assert json.loads(desk.file(".kept/history/2025-12-23.json"))["said"][0][:3] == ["12:00:00", NOON, "uh Fix the read selection function."]
    assert len(list((desk.home / "history").iterdir())) == 1  # a failed one waits until it has been transcribed


def test_changes_by_hand(desk):
    say(desk, "Meet Anushka tomorrow.")
    say(desk, "Delete me.", NOON + 60)
    say(desk, "Stays.", NOON + 120)
    desk.round()
    t = desk.file("history/2025-12-23.md").replace("Anushka", "Anoushka").replace("## 12:01:00 · ghostty · in my-project\n\nDelete me.\n\n", "") + "\n## 13:30 · by hand\n\nTyped in.\n"
    desk.put("history/2025-12-23.md", t)
    assert desk.look()
    assert texts(desk) == ["Meet Anoushka tomorrow.", "Stays.", "Typed in."] and "Anoushka" in desk.words()  # it learns from it, as in the window
    assert "Delete me" not in desk.file(".kept/history/2025-12-23.json") and "uh Meet" in desk.file(".kept/history/2025-12-23.json")
    assert desk.file("history/2025-12-23.md") == t  # the user's own spacing and all
    say(desk, "Next.", NOON + 180)
    desk.round()
    assert desk.file("history/2025-12-23.md").index("Next.") < desk.file("history/2025-12-23.md").index("Typed in.")


def test_deleting_really_deletes(desk):
    one = say(desk, "Secret.")
    say(desk, "Other day.", NOON + 86400)
    desk.round()
    desk.store.delete_history(one)
    desk.round()
    assert not (desk.home / "history/2025-12-23.md").exists() and not [f for f in desk.home.rglob("*") if f.is_file() and b"Secret" in f.read_bytes()]
    (desk.home / "history/2025-12-24.md").unlink()
    desk.look()
    assert texts(desk) == [] and not [f for f in desk.home.rglob("*") if f.is_file() and b"Other day" in f.read_bytes()]
    assert not desk.store._all("SELECT * FROM shelf WHERE name LIKE 'history/%'") and not desk.store._all("SELECT * FROM lines")


def test_delete_after_some_days(desk):
    say(desk, "Old.", time.time() - 40 * 86400)
    say(desk, "New.", time.time() - 86400)
    desk.round()
    assert len(list((desk.home / "history").iterdir())) == 2
    desk.store.prune(30)
    desk.round()
    assert len(list((desk.home / "history").iterdir())) == 1 and len(list((desk.home / ".kept/history").iterdir())) == 1


def test_all_days_gone_at_once_is_an_accident(desk, tmp_path):
    for i in range(6):
        say(desk, f"Day {i}", NOON + i * 86400)
    desk.round()
    (desk.home / "history").rename(tmp_path / "aside")
    assert not desk.look() and len(texts(desk)) == 6 and "6 of your days" in desk.mirror.trouble["history"]
    say(desk, "Meanwhile", NOON + 9 * 86400)
    assert not desk.round() and len(texts(desk)) == 7
    desk.mirror.decide("history", keep=True)
    assert desk.look(), desk.mirror.trouble
    assert len(list((desk.home / "history").iterdir())) == 7 == len(texts(desk))
    shutil.rmtree(desk.home / "history")
    desk.look()
    desk.mirror.decide("history", keep=False)
    assert desk.look() and texts(desk) == []


def test_an_emptied_or_cut_off_file_deletes_nothing(desk):
    for i in range(40):
        say(desk, f"Number {i}", NOON + i * 10)
    desk.round()
    was = desk.file("history/2025-12-23.md")
    for bad in ("", "\n", was[:200]):
        desk.put("history/2025-12-23.md", bad)
        assert not desk.look() and len(texts(desk)) == 40
    desk.put("history/2025-12-23.md", was)
    assert desk.look() and len(texts(desk)) == 40


def test_private_days(desk):
    say(desk, "Secret plans", folder="/x/p")
    say(desk, "Open plans", NOON + 86400, folder="/x/p")
    desk.round()
    desk.put("history/2025-12-23.md", "---\nprivate: true\n---\n" + desk.file("history/2025-12-23.md"))
    assert desk.look() and desk.store.private_days() == {"2025-12-23"}
    assert [h["text"] for h in desk.store.history("plans", private=False)] == ["Open plans"] and len(desk.store.history("plans")) == 2
    assert [x["text"] for s in desk.store.sessions("/x/p") for x in s["said"]] == ["Open plans"]
    desk.store.set_private_day("2025-12-23", False)
    desk.store.set_private_day("2025-12-24", True)
    desk.round()
    assert "private" not in desk.file("history/2025-12-23.md") and desk.file("history/2025-12-24.md").startswith("---\nprivate: true\n---\n\n# Wednesday")


@pytest.mark.parametrize("seed", range(30))
def test_any_day_comes_back_as_it_was(desk, seed):
    rng = random.Random(seed)
    bits = ["word", "## 10:00:00 · x · in y", "## heading", "\\", "\\## 10:00", "---", "- item", "", "日本 🎉", "in here", "· dot", "  indented", "a\tb", "private: true", "#", "`code`", "],["]
    for i in range(rng.randint(1, 25)):
        say(desk, "\n".join(rng.choice(bits) for _ in range(rng.randint(1, 6))).strip() or "x", NOON + rng.randint(0, 40), rng.choice(["", "ghostty", "in side", "a · b", "Google Chrome"]), rng.choice(["", "/x/my project", "C:\\a\\in b"]))
    before = [(r["ts"], r["raw"], r["app"], r["folder"]) for r in whole(desk)]
    text = [r["text"] for r in whole(desk)]
    desk.round()
    desk.mirror.db.execute("UPDATE shelf SET base='{}', look=''")
    assert desk.look(), desk.mirror.trouble
    assert [(r["ts"], r["raw"], r["app"], r["folder"]) for r in whole(desk)] == before and [" ".join(r["text"].split()) for r in whole(desk)] == [" ".join(t.split()) for t in text]


def test_the_folder_makes_the_same_history_somewhere_else(desk, tmp_path):
    for i in range(30):
        say(desk, f"Said {i}", NOON + i * 40000.123, raw=f"heard {i}", device="other" if i % 5 == 0 else "")
    say(desk, "Said 0", NOON)  # twice in one second
    desk.look()
    other = Desk(tmp_path, name="b")
    assert other.look() and whole(other) == whole(desk)
    files = {p: p.read_bytes() for p in desk.home.rglob("*.md")}
    assert desk.look() and files == {p: p.read_bytes() for p in desk.home.rglob("*.md")}


def test_two_computers_on_the_same_day(desk, tmp_path):
    say(desk, "From the laptop")
    desk.look()
    other = Desk(tmp_path, name="b")
    say(other, "From the desktop", NOON + 30)
    other.look()
    desk.look()
    assert texts(desk) == texts(other) == ["From the laptop", "From the desktop"]
    # Syncthing: both wrote at once
    desk.put("history/2025-12-23.sync-conflict-20261224-013000-ABCDEFG.md", "# Tuesday, December 23, 2025\n\n## 12:00:00 · ghostty · in my-project\n\nFrom the laptop\n\n## 12:00:45 · phone\n\nFrom the phone\n")
    desk.put(".kept/history/2025-12-23.sync-conflict-20261224-013000-ABCDEFG.json", json.dumps({"said": [["12:00:00", NOON, "uh From the laptop", "ghostty", "", 1.0, 5, 1, ""], ["12:00:45", NOON + 45.5, "uh phone", "phone", "", 1.0, 5, 1, ""]]}))
    desk.look()
    desk.look()
    assert texts(desk) == ["From the laptop", "From the desktop", "From the phone"] and desk.store.history("phone")[0]["raw"] == "uh phone"
    assert not list((desk.home / ".kept/history").glob("*conflict*")) and "From the phone" in desk.file("history/2025-12-23.md")


def test_travelling_does_not_move_anything(desk, monkeypatch):
    say(desk, "Late in California", NOON + 11 * 3600)
    desk.round()
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    say(desk, "Breakfast in Berlin", NOON + 23 * 3600)
    desk.round()
    desk.store.edit_history(1, "Later in California")
    assert desk.look() and settled(desk).look()
    assert "## 23:00:00" in desk.file("history/2025-12-23.md") and "Later in California" in desk.file("history/2025-12-23.md") and len(texts(desk)) == 2 and len(list((desk.home / "history").iterdir())) == 2


def test_other_files_in_there(desk):
    for name in ("2025-13-45.md", "notes.md", ".2025-12-23.md", "2025-12-23.txt"):
        desk.put(f"history/{name}", "## 10:00\n\nx\n")
    assert desk.look() and texts(desk) == []


def test_the_power_goes_while_a_day_is_written(desk, monkeypatch):
    class Off(BaseException):
        pass
    steps = 0
    while True:
        say(desk, f"Said {steps}", NOON + steps)
        desk.put("history/2025-12-23.md", (desk.file("history/2025-12-23.md") if steps else "") + f"\n## 14:{steps:02}\n\nTyped {steps}\n")
        left = [steps]
        with monkeypatch.context() as c:
            for name in ("read", "_exchange", "_settle", "remove", "look"):
                def go(*a, fn=getattr(swap, name), **k):
                    if left[0] == 0:
                        raise Off
                    left[0] -= 1
                    return fn(*a, **k)
                c.setattr(swap, name, go)
            try:
                desk.mirror.round(look=True)
                done = True
            except Off:
                done = False
        desk.open()
        assert desk.look(), desk.mirror.trouble
        steps += 1
        assert sorted(texts(desk)) == sorted([f"Said {i}" for i in range(steps)] + [f"Typed {i}" for i in range(steps)])
        assert len(history.read((desk.home / "history/2025-12-23.md").read_bytes())[2]) == 2 * steps
        if done:
            break
    assert steps > 15


def test_several_in_one_second_do_not_get_mixed_up(desk, tmp_path):
    say(desk, "One", NOON + 0.1)
    say(desk, "Two", NOON + 0.2)
    say(desk, "Same", NOON + 0.3)
    say(desk, "Same", NOON + 0.4)
    desk.look()
    other = Desk(tmp_path, name="b")
    say(other, "Mine", NOON + 0.15)
    other.look()
    desk.look()
    assert sorted(texts(desk)) == sorted(texts(other)) == ["Mine", "One", "Same", "Same", "Two"] and whole(desk) == whole(other)
    desk.put("history/2025-12-23.md", desk.file("history/2025-12-23.md").replace("One\n", "First\n").replace("## 12:00:00 · ghostty · in my-project\n\nTwo\n\n", ""))
    desk.look()
    other.look()
    assert whole(desk) == whole(other) and {(r["text"], r["raw"]) for r in whole(desk)} == {("First", "uh One"), ("Mine", "uh Mine"), ("Same", "uh Same")} and len(whole(desk)) == 4
    (desk.home / ".kept/history/2025-12-23.json").unlink()  # it helps, but nothing depends on it
    desk.put("history/2025-12-23.md", desk.file("history/2025-12-23.md").replace("Mine\n", "Yours\n"))
    desk.look()
    assert sorted(texts(desk)) == ["First", "Same", "Same", "Yours"] and {r["raw"] for r in whole(desk)} == {"uh One", "uh Mine", "uh Same"}


def test_an_editor_that_did_not_notice(desk):
    """The file was open in Notepad while they went on dictating, and then they saved."""
    now = time.time() - 300
    for i in range(3):
        say(desk, f"Said {i}", now + i)
    desk.round()
    day = next((desk.home / "history").iterdir()).name
    opened = desk.file(f"history/{day}")
    for i in range(3, 6):
        say(desk, f"Said {i}", now + i)
    desk.round()
    desk.put(f"history/{day}", opened.replace("Said 1\n", "Said one\n"))
    desk.look()
    assert texts(desk) == ["Said 0", "Said one", "Said 2", "Said 3", "Said 4", "Said 5"] and "Said 5" in desk.file(f"history/{day}") and "Said one" in desk.file(f"history/{day}")
    text = desk.file(f"history/{day}")  # but whoever deletes the last thing they said means it
    desk.put(f"history/{day}", text[:text.rindex("\n## ")] + "\n")
    desk.look()
    assert texts(desk) == ["Said 0", "Said one", "Said 2", "Said 3", "Said 4"]
