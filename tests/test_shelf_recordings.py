"""Recordings as folders in ~/.sotto."""
import json
import os
import shutil
import time

import pytest
from test_shelf import Desk

from sotto.shelf import mirror as m
from sotto.shelf import swap, tapes


@pytest.fixture
def desk(tmp_path):
    d = Desk(tmp_path)
    assert d.look()
    return d


def record(desk, title="Weekly call", started=1766500000.25, parts=("Hello, everyone.", "Hi."), slides=1, written="Short summary.\n\n### Numbers (0:10)\n\n- Up\n\n### Plans (12:40)\n\n- More", kind="meeting", **more):
    """A finished recording, the way notes.py leaves it."""
    s = desk.store
    note = s.new_note(kind)
    s.set_note(note, started=started)
    for i, p in enumerate(parts):
        s.add_part(note, i, i * 12.5, f"uh {p}", p, started + i * 12.5, ("you", "call")[i % 2])
    for i in range(1, slides + 1):
        f = desk.data / f"work/recordings/{note}/slides/{i:04}.jpg"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"picture %d" % i)
        s.set_slide(note, i, 11.0 * i, str(f), f"Slide {i}\n\n- up")
    s.set_note(note, title=title, seconds=75.5, written=written, **more)
    return note


def whole(desk):
    """Everything about the recordings that isn't a path or a number of ours."""
    out = []
    for n in desk.store._all("SELECT * FROM notes ORDER BY started"):
        parts = [{**{k: v for k, v in p.items() if k not in ("note", "n")}, "voice": desk.store._speakers(n["id"])["voices"].get(str(p["n"]))} for p in desk.store._all("SELECT * FROM parts WHERE note=? ORDER BY start, n", n["id"])]
        slides = [(s["start"], s["text"], os.path.basename(s["picture"])) for s in desk.store._all("SELECT * FROM slides WHERE note=? ORDER BY start", n["id"])]
        clocks = [(c["kind"], c["at"]) for c in desk.store._all("SELECT * FROM clocks WHERE note=? ORDER BY kind, at", n["id"])]
        out.append(({k: v for k, v in n.items() if k != "id"}, parts, slides, clocks))
    return out


def settled(desk):
    for f in desk.home.rglob("*"):
        os.utime(f, (time.time() - 60, time.time() - 60))
    return desk


def folder(desk):
    return next(iter((desk.home / "recordings").iterdir()))


def test_what_it_looks_like(desk):
    note = record(desk)
    desk.round()
    f = folder(desk)
    day = time.strftime("%Y-%m-%d", time.localtime(1766500000))
    assert f.name == f"{day} Weekly call" and {p.name for p in f.iterdir()} == {"transcript.md", "notes.md", "slides", ".recording.json"}
    at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(1766500000))
    assert (f / "transcript.md").read_text() == (
        f"---\ntitle: Weekly call\nstarted: {at}\nlength: 1:15\nkind: meeting\n---\n\n**0:00 You** Hello, everyone.\n\n**0:11 Slide** ![](slides/0.11.jpg)\n\n> Slide 1\n>\n> - up\n\n**0:12 Call** Hi.\n")
    assert "### Numbers (0:10)\n\n![Slide at 0:11](slides/0.11.jpg)\n\n- Up" in (f / "notes.md").read_text()
    assert (f / "slides/0.11.jpg").read_bytes() == b"picture 1" and desk.store.slides(note)[0]["picture"] == str(f / "slides/0.11.jpg")
    assert not (desk.data / f"work/recordings/{note}").exists()  # there's one of each, not two
    before = {p: p.stat().st_mtime_ns for p in f.rglob("*")}
    assert desk.look() and settled(desk).look() and desk.store.note(note)["written"].startswith("Short") and before.keys() == {p for p in f.rglob("*")}


def test_changes_by_hand(desk):
    note = record(desk)
    desk.round()
    f = folder(desk)
    t = (f / "transcript.md").read_text()
    t = t.replace("Hello, everyone.", "Hello, everybody.\n\nA thought of my own.").replace("title: Weekly call", "title: Monthly call\ntags: work").replace("**0:12 Call** Hi.\n", "**0:30** Somebody else, who says rather more than that in here.\n")
    (f / "transcript.md").write_text(t)
    (f / "notes.md").write_text((f / "notes.md").read_text().replace("- Up", "- Down"))
    assert desk.look()
    assert [(p["who"], p["text"]) for p in desk.store.parts(note)] == [("You", "Hello, everybody.\n\nA thought of my own."), ("", "Somebody else, who says rather more than that in here.")]
    info = desk.store.note(note)
    assert info["title"] == "Monthly call" and "- Down" in info["written"] and "![" not in info["written"]
    g = folder(desk)
    assert g.name.endswith(" Monthly call") and "tags: work" in (g / "transcript.md").read_text() and "uh Hi." not in (g / ".recording.json").read_text()
    assert desk.store.slides(note)[0]["picture"] == str(g / "slides/0.11.jpg") and (g / "slides/0.11.jpg").exists() and "notes" in str(list(g.iterdir()))


def test_renamed_and_deleted_by_hand(desk):
    note, other = record(desk), record(desk, "Other", 1766600000.5)
    desk.round()
    one = next(f for f in (desk.home / "recordings").iterdir() if "Weekly" in f.name)
    one.rename(one.with_name("Kick-off"))
    settled(desk).look()
    assert desk.store.note(note)["title"] == "Kick-off" and (desk.home / "recordings/Kick-off/transcript.md").exists() and desk.store.slides(note)[0]["picture"].endswith("Kick-off/slides/0.11.jpg")
    shutil.rmtree(desk.home / "recordings/Kick-off")
    (desk.data / f"work/recordings/{note}").mkdir(parents=True)
    (desk.data / f"work/recordings/{note}/Kick-off.md").write_text("for an agent")
    desk.look()
    assert not (desk.data / f"work/recordings/{note}").exists()
    assert [n["id"] for n in desk.store.notes()] == [other]


def test_deleted_in_sotto(desk):
    note = record(desk)
    desk.round()
    f = folder(desk)
    (f / "agenda.pdf").write_bytes(b"theirs")
    desk.store.delete_note(note)
    again = record(desk, "New", 1766700000)
    assert again == note  # the number is used again
    desk.round()
    assert [p.name for p in f.iterdir()] == ["agenda.pdf"] and len(list((desk.home / "recordings").iterdir())) == 2
    assert desk.look() and len(desk.store.notes()) == 1 and desk.store.notes()[0]["title"] == "New"


def test_private_on_top_of_either_file_is_enough(desk):
    note = record(desk)
    desk.round()
    f = folder(desk)
    (f / "notes.md").write_text("---\nprivate: true\n---\n" + (f / "notes.md").read_text())
    desk.look()
    assert desk.store.note(note)["private"] == 1 and all("private: true" in (f / n).read_text() for n in ("notes.md", "transcript.md"))
    desk.store.set_note(note, private=0)
    desk.round()
    assert not any("private" in (f / n).read_text() for n in ("notes.md", "transcript.md"))
    desk.store.set_note(note, private=1)
    desk.round()
    for n in ("notes.md", "transcript.md"):
        (f / n).write_text((f / n).read_text().replace("private: true\n", ""))
    desk.look()
    assert desk.store.note(note)["private"] == 0


def test_a_recording_that_is_not_finished_waits(desk):
    note = record(desk)
    desk.mirror.busy = lambda: {note}
    desk.round()
    assert not (desk.home / "recordings").exists()
    desk.mirror.busy = set
    desk.round()
    assert folder(desk)


def test_two_with_the_same_name(desk):
    record(desk)
    record(desk, started=1766500100)
    desk.round()
    assert len(list((desk.home / "recordings").iterdir())) == 2 and any(f.name.endswith("Weekly call (2)") for f in (desk.home / "recordings").iterdir())
    assert settled(desk).look() and len(desk.store.notes()) == 2


@pytest.mark.parametrize("text", ["**0:12** inside", "a\n**0:12 You** b", "\\back\n\\**1:00** slash", "> quote\n\n> more", "---\nx: y\n---", "日本 🎉 ß", "![](slides/x.jpg)", "a\n\n\nb", "# head\n\n- list"])
def test_any_text_comes_back_as_it_was(desk, text):
    note = record(desk, parts=("First.", text), written=f"{text}\n\n### Topic (0:10)\n\n{text}")
    desk.round()
    before = whole(desk)
    desk.mirror.db.execute("UPDATE shelf SET base='{}', look='' WHERE name LIKE 'recordings/%'")
    assert desk.look(), desk.mirror.trouble
    assert whole(desk) == before and desk.store.note(note)


def test_the_folder_makes_the_same_recordings_somewhere_else(desk, tmp_path):
    record(desk, private=1)
    record(desk, "", 1766600000.123456, kind="lecture", written="", parts=("One thing. Then another thing that is rather long and goes on.", "", "two", "same second"), slides=3)
    desk.store.set_note(2, file="/x/y.md", filed=3)
    desk.round()
    settled(desk)
    other = Desk(tmp_path, name="b")
    assert other.look(), other.mirror.trouble
    mine, theirs = whole(desk), whole(other)
    for (_, parts, _, clocks) in mine:
        parts[:] = [p for p in parts if p["text"]]
    assert [x[:3] for x in theirs] == [x[:3] for x in mine]
    files = {p: p.read_bytes() for p in desk.home.rglob("*") if p.is_file() and "recordings" in p.parts}
    assert desk.look() and other.look() and files == {p: p.read_bytes() for p in desk.home.rglob("*") if p.is_file() and "recordings" in p.parts}


def test_a_recording_made_by_hand(desk):
    desk.put("recordings/2025-01-02 Old notes/transcript.md", "**0:00** What we said.\n\n**1:05 Anna** And then.\n").put("recordings/2025-01-02 Old notes/notes.md", "Only this.\n").put("recordings/junk/readme.txt", "x")
    settled(desk).look()
    got = desk.store.notes()
    assert len(got) == 1 and got[0]["title"] == "Old notes" and got[0]["written"] == "Only this." and [p["text"] for p in desk.store.parts(got[0]["id"])] == ["What we said.", "And then."] and "2025" in got[0]["when"]
    settled(desk).look()
    assert len(desk.store.notes()) == 1


def test_a_copy_of_a_folder_is_not_a_second_recording(desk):
    record(desk)
    desk.round()
    f = folder(desk)
    shutil.copytree(f, f.with_name(f.name + " - Copy"))
    settled(desk).look()
    assert len(desk.store.notes()) == 1 and len(list((desk.home / "recordings").iterdir())) == 2


def test_all_recordings_gone_at_once_is_an_accident(desk, tmp_path):
    for i in range(6):
        record(desk, f"Call {i}", 1766500000 + i * 1000)
    desk.round()
    (desk.home / "recordings").rename(tmp_path / "aside")
    assert not desk.look() and len(desk.store.notes()) == 6 and "6 of your recordings" in desk.mirror.trouble["recordings"]
    desk.mirror.decide("recordings", keep=True)
    assert desk.look() and len(list((desk.home / "recordings").iterdir())) == 6
    shutil.rmtree(desk.home / "recordings")
    desk.look()
    desk.mirror.decide("recordings", keep=False)
    assert desk.look() and desk.store.notes() == []


def test_sound_that_is_kept_goes_along(desk):
    note = record(desk)
    for name in ("00000-0-1766500000000-you.wav", "00001-12500-1766500012500-call.wav", "00002-3725000.wav"):
        (desk.data / f"work/recordings/{note}/{name}").write_bytes(name.encode())
    desk.round()
    assert sorted(p.name for p in (folder(desk) / "sound").iterdir()) == ["00.00.00 You 00000.wav", "00.00.12 Call 00001.wav", "01.02.05 00002.wav"] and not (desk.data / f"work/recordings/{note}").exists()


def test_an_emptied_file_deletes_nothing(desk):
    note = record(desk)
    desk.round()
    for name in ("notes.md", "transcript.md"):
        was = (folder(desk) / name).read_bytes()
        (folder(desk) / name).write_bytes(b"")
        assert not desk.look() and desk.store.parts(note) and desk.store.note(note)["written"]
        (folder(desk) / name).write_bytes(was)
        assert desk.look()


def test_the_power_goes_while_a_recording_is_put_away(desk, monkeypatch):
    class Off(BaseException):
        pass
    names, steps = ("write", "_exchange", "remove", "mark"), 0
    real_replace, real_mkdir, real_rename = os.replace, os.mkdir, os.rename
    while True:
        note = record(desk, f"Call {steps}", 1766500000 + steps * 1000)
        if steps % 2:
            desk.round()
            desk.store.set_note(note, title=f"Renamed {steps}")
        left = [steps // 2]

        def tick(fn):
            def go(*a, **k):
                if left[0] == 0:
                    raise Off
                left[0] -= 1
                return fn(*a, **k)
            return go
        with monkeypatch.context() as c:
            for name in names:
                c.setattr(swap, name, tick(getattr(swap, name)))
            for name, fn in (("replace", real_replace), ("mkdir", real_mkdir), ("rename", real_rename)):
                c.setattr(os, name, tick(fn))
            try:
                desk.mirror.round()
                done = True
            except Off:
                done = False
        settled(desk).open()
        assert desk.look(), desk.mirror.trouble
        if desk.mirror.waiting:  # it has just cleared up after itself in there, which looks like something that is still arriving
            assert settled(desk).look()
        steps += 1
        here = [f for f in (desk.home / "recordings").iterdir()]
        assert len(here) == steps == len(desk.store.notes()), sorted(f.name for f in here)
        for f in here:
            assert (f / "transcript.md").exists() and (f / "slides/0.11.jpg").read_bytes() == b"picture 1" and json.loads((f / ".recording.json").read_text())["parts"], (steps, f.name, [str(x) for x in f.rglob("*")])
        assert all(os.path.exists(s["picture"]) for n in desk.store.notes() for s in desk.store.slides(n["id"]))
        if done and steps > 1 and not steps % 2:
            break
    assert steps > 10


def test_times_and_names():
    assert tapes.titled("2026-12-23 A (b)") == "A (b)" and tapes.titled("2026-12-23 A (2)") == "A" and tapes.titled("Plain") == "Plain" and tapes.titled("2026-12-23") == ""
    assert tapes.keys(["a", "b", "a"]) == ["a", "b", "a #2"] and m.FEW == 3


def test_who_said_what(desk, tmp_path):
    note = record(desk, "Interview", parts=("How did it begin for you, back then?", "In a garage, as such things do, with two friends.", "And when did you leave it?", "Years later, when it had grown too large for us."), slides=0,
                  written="Speaker 2 tells how it began.\n\n### The garage (0:10)\n\n- Speaker 2 had two friends")
    desk.store._set_speakers(note, voices={"0": "s1", "1": "s2", "2": "s1", "3": "s2"})
    desk.round()
    t = lambda: (folder(desk) / "transcript.md").read_text()
    assert "**0:12 Speaker 2** In a garage" in t() and "**0:00 Speaker 1** How" in t()
    desk.store.name_speaker(note, "s2", "Priya")
    desk.round()
    assert "**0:12 Priya** In a garage" in t() and "- Priya had two friends" in (folder(desk) / "notes.md").read_text()
    (folder(desk) / "transcript.md").write_text(t().replace("Speaker 1**", "Anna**"))  # by hand, everywhere: that's her name
    desk.look()
    assert desk.store.speakers(note) == {"s1": "Anna", "s2": "Priya"}
    (folder(desk) / "transcript.md").write_text(t().replace("**0:25 Anna**", "**0:25 Priya**").replace("**0:37 Priya**", "**0:37 Tom**"))  # and in one place: it was somebody else
    desk.look()
    assert [p["who"] for p in desk.store.parts(note)] == ["Anna", "Priya", "Priya", "Tom"] and desk.store._speakers(note)["names"] == {"s1": "Anna", "s2": "Priya", "s3": "Tom"}
    settled(desk)
    other = Desk(tmp_path, name="b")
    assert other.look() and whole(other) == whole(desk)
    assert "Speaker 2" in other.store._all("SELECT written FROM notes")[0]["written"]  # so that another name still goes everywhere
    other.store.name_speaker(1, "s2", "Priyanka")
    other.round()
    assert "- Priyanka had" in (folder(desk) / "notes.md").read_text()


def test_names_that_somebody_writes_into_a_recording_of_one_voice(desk):
    note = record(desk, parts=("I talk.", "And I answer."), slides=0)
    desk.store._set_speakers(note, voices={})
    desk.round()
    f = folder(desk) / "transcript.md"
    f.write_text(f.read_text().replace("**0:12**", "**0:12 Tom**"))
    desk.look()
    assert desk.look() and "**0:12 Tom** And I answer." in f.read_text() and desk.store._speakers(note)["names"] == {"s1": "Tom"}
