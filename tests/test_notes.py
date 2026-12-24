"""Long recordings: nothing that was said may get lost."""
import os
import sys
import time

import pytest
from PySide6.QtWidgets import QApplication

from sotto import notes as notes_module
from sotto.client import ServerError
from sotto.config import Config
from sotto.notes import Notes
from sotto.store import Store


class FakeClient:
    down = False
    writer = ""

    def __init__(self):
        self.lengths = []

    def check(self, warm=False):
        return {}

    def transcribe(self, pcm):
        if self.down:
            raise ServerError("Can't reach the speech server")
        self.lengths.append(len(pcm))
        return f"piece {len(self.lengths)}"

    def clean(self, raw, *a):
        return raw.capitalize() + ".", True


@pytest.fixture(scope="module")
def qt():
    return QApplication.instance() or QApplication([])


def spin(qt, until, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qt.processEvents()
        if until():
            return True
        time.sleep(0.01)
    return False


def make(tmp_path, client, store, **settings):
    c = Config(tmp_path / "c.json")
    # Three bursts of noise with pauses between them, delivered as fast as the pipe allows.
    code = ("import sys,random,array\no=sys.stdout.buffer\n"
            "for k in range(3):\n o.write(array.array('h',[random.randint(-9000,9000) for _ in range(16000*13)]).tobytes()); o.write(bytes(32000))\n"
            "o.flush()\nimport time; time.sleep(30)")
    script = tmp_path / "mic.py"
    script.write_text(code)
    c.update({"sound": "off", "mic_command": f"{sys.executable} {script}", **settings})
    return Notes(c, store, client, tmp_path / "recordings")


def test_pieces_are_saved_in_order_and_audio_removed(qt, tmp_path):
    store, client = Store(":memory:"), FakeClient()
    n = make(tmp_path, client, store)
    n.start()
    assert spin(qt, lambda: len(store.parts(n.current)) >= 3)
    n.stop()
    assert spin(qt, lambda: n.waiting == 0)
    parts = store.parts(n.current)
    assert [p["text"] for p in parts][:3] == ["Piece 1.", "Piece 2.", "Piece 3."]
    assert parts[0]["start"] == 0 and 11 < parts[1]["start"] < 15
    assert sum(client.lengths) == n._take.bytes, "every second of audio reaches the transcriber exactly once"
    assert not list((tmp_path / "recordings").rglob("*.wav"))
    assert store.notes()[0]["seconds"] > 41
    n.shutdown()


def test_audio_waits_on_disk_while_the_server_is_down_and_survives_a_restart(qt, tmp_path, monkeypatch):
    monkeypatch.setattr(notes_module, "RETRY_S", 0.05)
    store, client = Store(":memory:"), FakeClient()
    client.down = True
    first = make(tmp_path, client, store)
    first.start()
    assert spin(qt, lambda: first.waiting >= 3 and first.trouble)
    first.shutdown()  # quit with nothing transcribed
    note = first.current
    assert store.parts(note) == [] and len(list((tmp_path / "recordings").rglob("*.wav"))) >= 3
    second = make(tmp_path, FakeClient(), store)
    assert spin(qt, lambda: second.waiting == 0)
    assert len(store.parts(note)) >= 3 and not list((tmp_path / "recordings").rglob("*.wav"))
    second.shutdown()


def fill(store):
    """No room for one more page: what SQLite says then is what it says on a full disk."""
    store.db.execute(f"PRAGMA max_page_count={store.db.execute('PRAGMA page_count').fetchone()[0]}")


def test_a_full_disk_ends_the_recording_and_says_until_when_it_goes(qt, tmp_path, monkeypatch):
    store, client, put, told = Store(tmp_path / "s.db"), FakeClient(), Notes._put, []
    n = make(tmp_path, client, store, keep_audio=True)
    n.failed.connect(told.append)

    def full(path, pcm):
        if int(path.name[:5]) >= 2:
            raise OSError(28, "No space left on device")
        return put(path, pcm)
    monkeypatch.setattr(Notes, "_put", staticmethod(full))
    n.start()
    assert spin(qt, lambda: not n.active), "by itself"
    assert spin(qt, lambda: n.waiting == 0)
    spin(qt, lambda: False, 0.05)
    parts = store.parts(n.current)
    until = store.note(n.current)["seconds"]
    assert len(parts) == 2 and 25 < until < 32 and told == [f"The disk is full, so the recording stopped at 0:{int(until)}. Everything until then is safe"] == [n.cut_short[n.current]]
    monkeypatch.undo()
    n.start()
    assert n.active and spin(qt, lambda: len(store.parts(n.current)) >= 3), "with room again, everything works as before"
    n.stop()
    n.shutdown()


def test_text_that_cannot_be_saved_waits_with_its_sound(qt, tmp_path, monkeypatch):
    monkeypatch.setattr(notes_module, "RETRY_S", 0.02)
    store, client = Store(tmp_path / "s.db"), FakeClient()
    client.transcribe = lambda pcm: "long words " * 1000
    n = make(tmp_path, client, store)
    n.start()
    fill(store)
    assert spin(qt, lambda: n.trouble == "The disk is full")
    n.stop()
    pieces = n.waiting
    assert pieces and len(list((tmp_path / "recordings").rglob("*.wav"))) == pieces and not n.active and not store.parts(n.current)
    store.db.execute("PRAGMA max_page_count=1000000")
    assert spin(qt, lambda: n.waiting == 0) and len(store.parts(n.current)) == pieces and not n.trouble and not list((tmp_path / "recordings").rglob("*.wav"))
    n.shutdown()


def test_little_room_is_said_before_it_starts(qt, tmp_path, monkeypatch):
    n, told = make(tmp_path, FakeClient(), Store(":memory:")), []
    n.failed.connect(told.append)
    monkeypatch.setattr(n, "room", lambda: 3)
    n.start()
    assert not n.active and told == ["The disk is full, so nothing can be recorded"]
    monkeypatch.setattr(n, "room", lambda: 120)
    n.start()
    assert n.active and told[1:] == ["Only 120 MB are left on the disk. When it's full, the recording ends"]
    n.shutdown()


def test_keeping_audio_does_not_transcribe_it_twice(qt, tmp_path):
    store, client = Store(":memory:"), FakeClient()
    n = make(tmp_path, client, store, keep_audio=True)
    n.start()
    assert spin(qt, lambda: len(store.parts(n.current)) >= 3)
    n.stop()
    assert spin(qt, lambda: n.waiting == 0)
    n.shutdown()
    kept = len(list((tmp_path / "recordings").rglob("*.wav")))
    again = make(tmp_path, client, store, keep_audio=True)
    assert kept >= 3 and again.waiting == 0
    again.delete(n.current)
    assert not list((tmp_path / "recordings").rglob("*.wav")) and store.notes() == []
    again.shutdown()


def test_old_things_are_deleted_only_when_asked():
    s = Store(":memory:")
    old, new = s.new_note(), s.new_note()
    s.add_part(old, 0, 0, "x", "x")
    s.add("a", "a", "", 1, 1, True, True)
    s.db.execute("UPDATE notes SET started=started-86400*8 WHERE id=?", (old,))
    s.db.execute("UPDATE history SET ts=ts-86400*8")
    assert s.prune(0) == [] and len(s.notes()) == 2 and len(s.history()) == 1
    assert s.prune(30) == [] and s.prune(7, skip=old) == [] and len(s.notes()) == 2
    s.new_note()
    assert s.prune(7) == [old] and [n["id"] for n in s.notes()].count(new) == 1
    assert s.db.execute("SELECT COUNT(*) FROM parts").fetchone()[0] == 0 and s.history() == [] and s.words_said() == 1


def test_a_file_becomes_a_recording(qt, tmp_path):
    from pathlib import Path
    store, client = Store(":memory:"), FakeClient()
    n = make(tmp_path, client, store)
    speech = Path(__file__).parent / "data/speech.wav"
    note = n.importFile(str(speech))
    assert note and spin(qt, lambda: store.parts(note) and n.waiting == 0)
    got = store.notes()[0]
    assert got["name"] == "speech" and 5 < got["seconds"] < 5.4
    assert abs(sum(client.lengths) / 32000 - got["seconds"]) < 0.05
    told = []
    n.failed.connect(told.append)
    (tmp_path / "letter.txt").write_text("no sound here")
    assert n.importFile(str(tmp_path / "letter.txt")) == 0 and told
    n.shutdown()


def test_long_sound_is_cut_without_losing_any():
    import numpy as np

    from sotto import audio
    rng = np.random.default_rng(1)
    pcm = b"".join((rng.normal(0, 4000, 16000 * 9).astype("<i2").tobytes() + bytes(16000 * 2 * 2 // 3)) for _ in range(14)) + b"\1\2\3\4"
    parts = audio.split(pcm)
    assert b"".join(parts) == pcm and len(parts) >= 3 and max(map(len, parts)) <= 61 * 32000
    assert audio.split(pcm[:32000]) == [pcm[:32000]]

    class Source:
        def __init__(self):
            self.rest = pcm + bytes(-len(pcm) % audio.CHUNK)

        def read(self):
            out, self.rest = self.rest[:audio.CHUNK], self.rest[audio.CHUNK:]
            return out

        def close(self):
            self.rest = None
    got = list(audio.pieces(Source()))
    assert b"".join(p for _, p in got).startswith(pcm) and len(got) >= 3 and max(len(p) for _, p in got) <= 61 * 32000
    assert [round(at * 32000) for at, _ in got] == [sum(len(p) for _, p in got[:i]) for i in range(len(got))], "each one knows when it began"


# --- the Markdown file, and written notes ---------------------------------------------------------------------
def recording(tmp_path, client=None, **settings):
    store = Store(":memory:")
    c = Config(tmp_path / "c.json")
    c.update({"sound": "off", **settings})
    n = Notes(c, store, client or FakeClient(), tmp_path / "recordings")
    note = store.new_note("lecture")
    return store, n, note


def say(n, note, i, words):
    n._left[note] += 1
    n._waiting += 1
    n._save(note, i, i * 30.0, words, words, "x")


def test_the_file_grows_and_keeps_what_the_user_types(qt, tmp_path):
    store, n, note = recording(tmp_path)
    path = tmp_path / "course" / "week 1.md"
    assert n.save_to(note, str(path)) == str(path)
    say(n, note, 0, "First part.")
    body = path.read_text()
    assert body.startswith("# Lecture, ") and body.endswith("## Transcript\n\n**0:00** First part.\n\n")
    path.write_text(body.replace("## Transcript", "remember the river diagram\n\n## Transcript"))  # the user types above it, and below
    path.write_text(path.read_text() + "my own line\n\n")
    say(n, note, 1, "Second part.")
    assert path.read_text().endswith("**0:00** First part.\n\nmy own line\n\n**0:30** Second part.\n\n")
    assert n._own(note) == "remember the river diagram"
    n._insert(note, "", "### Rivers\n\n- fast")
    store.set_note(note, written="### Rivers\n\n- fast")
    body = path.read_text()
    assert body.index("remember the river") < body.index("## Notes") < body.index("### Rivers") < body.index("## Transcript") < body.index("my own line")
    assert n._own(note) == "remember the river diagram", "our own notes don't count as the user's"
    n._insert(note, "### Rivers\n\n- fast", "### Rivers\n\n- slow")
    again = path.read_text()
    assert again.count("## Notes") == 1 and "- slow" in again and "- fast" not in again and "remember the river" in again
    n.shutdown()


def test_the_file_catches_up_after_its_folder_was_away(qt, tmp_path):
    store, n, note = recording(tmp_path)
    told = []
    n.failed.connect(told.append)
    path = tmp_path / "drive" / "talk.md"
    n.save_to(note, str(path))
    say(n, note, 0, "One.")
    path.unlink()
    path.parent.rmdir()
    path.parent.write_text("a file where the folder was")
    say(n, note, 1, "Two.")
    say(n, note, 2, "Three.")
    assert len(told) == 1, "said once, not for every part"
    path.parent.unlink()
    say(n, note, 3, "Four.")
    body = path.read_text()
    assert [w in body for w in ("One.", "Two.", "Three.", "Four.")] == [True] * 4 and body.count("# Lecture") == 1
    n.shutdown()


def test_a_folder_gets_a_new_file_each_time_and_an_existing_file_is_kept(qt, tmp_path):
    store, n, note = recording(tmp_path)
    first, second = n.save_to(note, str(tmp_path)), n.save_to(note, str(tmp_path))
    assert first != second and first.endswith(" Lecture.md") and second.endswith(" Lecture 2.md")
    mine = tmp_path / "mine.md"
    mine.write_text("# My course\n\nold things")
    n.save_to(note, str(mine))
    say(n, note, 0, "New.")
    body = mine.read_text()
    assert body.startswith("# My course\n\nold things\n\n# Lecture, ") and body.endswith("**0:00** New.\n\n")
    n._insert(note, "", "- noted")
    assert mine.read_text().startswith("# My course\n\nold things\n\n# Lecture, ") and "- noted" in mine.read_text()
    n.shutdown()


class Writing(FakeClient):
    writer = "server"
    busy = False

    def __init__(self):
        super().__init__()
        self.asked = []

    def ask(self, messages, limit):
        if self.busy:
            raise ServerError("The model for notes isn't available right now")
        said = messages[1]["content"]
        self.asked.append(said)
        if "Task: list" in said:
            return "TODO: Homework 4, due October 14"
        if "Task: write" in said:
            return f"### Topic {sum('Task: write' in a for a in self.asked)} (0:00)\n- a point"
        return "TITLE: Rivers\nSUMMARY: All about rivers."


def test_notes_are_written_while_it_runs_and_finished_at_the_end(qt, tmp_path):
    client = Writing()
    store, n, note = recording(tmp_path, client)
    path = tmp_path / "a.md"
    n.save_to(note, str(path))
    n._recorder, n.current = object(), note
    for i in range(3):
        say(n, note, i, "word " * 800)
    assert spin(qt, lambda: len(client.asked) == 2), "the first stretch is written during the recording"
    assert store.note(note)["written"] == "" and n.writing == [note]
    n._recorder = None
    n._ended[note] = True
    done = []
    n.written.connect(done.append)
    n._maybe_finished(note)
    assert spin(qt, lambda: done == [note])
    got = store.note(note)
    assert got["title"] == "Rivers" and len(client.asked) == 5 and n.writing == []
    assert got["written"].startswith("All about rivers.\n\n**To do**\n\n- [ ] Homework 4, due October 14\n\n### Topic 1") and "### Topic 2" in got["written"]
    assert got["written"] in path.read_text()
    assert "## Notes" in n.as_text(note, markdown=True)
    n.shutdown()


def test_a_busy_model_costs_nothing_but_the_notes(qt, tmp_path):
    client = Writing()
    client.busy = True
    store, n, note = recording(tmp_path, client)
    told = []
    n.failed.connect(told.append)
    n._ended[note] = True
    say(n, note, 0, "word " * 50)
    assert spin(qt, lambda: told) and store.note(note)["written"] == "" and store.parts(note) and n.writing == []
    client.busy = False
    n.write(note)
    assert spin(qt, lambda: store.note(note)["written"])
    n.shutdown()


def test_a_recording_is_typed_only_into_the_window_it_was_started_in(qt, tmp_path):
    store, n, note = recording(tmp_path)
    chat, other = {"class": "ghostty", "window": 7}, {"class": "firefox", "window": 9}
    n._said_to[note] = chat
    store.set_note(note, seconds=90)
    assert n.belongs_in(note, dict(chat)) and not n.belongs_in(note, other) and not n.belongs_in(note, None)
    store.set_note(note, seconds=3600)
    assert not n.belongs_in(note, chat), "a lecture is offered, not typed"
    store.set_note(note, seconds=90, file="/x/notes.md")
    assert not n.belongs_in(note, chat), "it already has a place to go"
    store.set_note(note, file="")
    n.config.set("paste_long", False)
    assert not n.belongs_in(note, chat)
    n.config.set("paste_long", True)
    n._said_to[note] = {"class": "", "title": ""}
    assert not n.belongs_in(note, {"class": "", "title": ""}), "on Wayland the window can't be known"
    n.shutdown()


class Screen:
    """A desktop whose window shows whatever the test says."""
    def __init__(self):
        self.now = None

    def focused(self):
        return None

    def windows(self):
        return [{"id": 5, "app": "zoom", "title": "Lecture 7 - Zoom Meeting"}]

    def picture(self, window):
        return self.now


def test_a_private_recording_is_not_typed_anywhere_by_itself(qt, tmp_path):
    """The window it was started in may be an agent's."""
    n = make(tmp_path, FakeClient(), Store(":memory:"))
    note, there = n.store.new_note(), {"window": 7}
    n._said_to[note] = there
    assert n.belongs_in(note, there)
    n.store.set_note(note, private=1)
    assert not n.belongs_in(note, there)
    n.shutdown()


def test_slides_are_kept_once_and_grow(qt, tmp_path, monkeypatch):
    from PySide6.QtGui import QImage

    from sotto import slides

    class Seeing(Writing):
        text = ""

        def look(self, jpeg, prompt):
            return self.text
    client = Seeing()
    store, n, note = recording(tmp_path, client)
    path = tmp_path / "week 3.md"
    n.save_to(note, str(path))
    n.desktop, n.current = Screen(), note
    n._recorder = type("R", (), {"seconds": 100.0})()
    answers = iter(["new", "", "more", "new", "new"])
    n.desktop.now = QImage(400, 300, QImage.Format.Format_RGB32)
    n.desktop.now.fill(0xFFFFFF)
    assert n.watch_named("zoom") == "Lecture 7 - Zoom Meeting" and n.watch_named("teams") == ""
    n._look.stop()
    monkeypatch.setattr(slides.Watcher, "look", lambda self, small: next(answers))

    def show(text):
        client.text = text
        n._watch()
        spin(qt, lambda: not store.slides(note) or store.slides(note)[-1]["text"] == text, 2)
    show("# Rivers\n\n- fast")
    n._unshown = dict.fromkeys(n._unshown, 0.0)  # a minute passes
    n._watch()
    assert path.read_text().count("![Slide](week%203%20slides/1.37.jpg)") == 1 and "> - fast" in path.read_text()
    n._recorder.seconds = 300.0
    show("# Rivers\n\n- fast\n- slow")
    n._recorder.seconds = 400.0
    show("# Rocks")
    show("NOTHING")
    n._recorder = None
    n._show_slides()
    body = path.read_text()
    assert body.count("![Slide]") == 2 and body.count("> - fast") == 1 and body.count("> - slow") == 1 and "> # Rocks" in body
    assert [s["text"] for s in store.slides(note)] == ["# Rivers\n\n- fast\n- slow", "# Rocks"], "a picture without a slide isn't kept"
    assert len(list((tmp_path / "week 3 slides").iterdir())) == 2 and "Slide:" in n.as_text(note, markdown=True)
    n.shutdown()


def test_the_last_slides_reach_the_file_when_the_next_recording_has_begun(qt, tmp_path):
    import threading

    from PySide6.QtGui import QColor, QImage
    store, client, go = Store(":memory:"), FakeClient(), threading.Event()
    client.writer, client.ask, read = "server", lambda messages, limit: "NOTHING", iter(["Roadmap", None])
    client.look = lambda jpeg, prompt: go.wait(10) and next(read)
    n = make(tmp_path, client, store, notes_write=False)
    picture = QImage(640, 400, QImage.Format.Format_RGB32)
    picture.fill(QColor("white"))
    n.desktop = type("Screen", (), {"picture": lambda s, i: picture, "place": lambda s, i: {"shown": True}, "windows": lambda s: [], "focused": lambda s: None})()
    first, second = tmp_path / "first.md", tmp_path / "second.md"
    n.start(str(first))
    for _ in range(2):
        n._window, n._watcher.look = {"id": 5, "title": "Call"}, lambda p: ("new", p)
        n._recorder.total += 320_000  # ten seconds later
        n._watch()
    n.stop()
    n.start(str(second))
    go.set()
    assert spin(qt, lambda: first.read_text().count("![Slide]") == 2) and "> Roadmap" in first.read_text(), "also the one that nobody could read"
    assert len(list((tmp_path / "first slides").glob("*.jpg"))) == 2 and "Slide" not in second.read_text()
    n.shutdown()


def test_nothing_of_a_deleted_recording_turns_up_in_the_next(qt, tmp_path):
    """It was thrown away while a slide had been read and a piece was still being transcribed."""
    import threading

    from PySide6.QtGui import QColor, QImage
    store, client, asked, there, go = Store(":memory:"), FakeClient(), [], threading.Event(), threading.Event()
    client.writer = "server"
    client.look = lambda jpeg, prompt: "ACME takeover"
    client.ask = lambda messages, limit: asked.append(str(messages)) or "### Topic (0:00)\n- something\n\nTITLE: x\nSUMMARY: y"
    plain = client.transcribe

    def slow(pcm):
        client.transcribe = plain
        there.set()
        go.wait(10)
        return "Words of the deleted call"
    client.transcribe = slow
    n = make(tmp_path, client, store)
    picture = QImage(640, 400, QImage.Format.Format_RGB32)
    picture.fill(QColor("white"))
    n.desktop = type("Screen", (), {"picture": lambda s, i: picture, "place": lambda s, i: {"shown": True}, "windows": lambda s: [], "focused": lambda s: None})()
    n.start()
    old = n.current
    n._window, n._watcher.look = {"id": 5, "title": "Call"}, lambda p: ("new", p)
    n._watch()
    assert spin(qt, lambda: there.is_set() and any(s["text"] for s in store.slides(old)))
    n.delete(old)
    n.start()
    assert n.current != old
    go.set()
    assert spin(qt, lambda: len(store.parts(n.current)) >= 3)
    n.stop()
    assert spin(qt, lambda: store.note(n.current)["written"])
    assert asked and not any("ACME" in a or "deleted call" in a for a in asked) and not any("deleted" in p["text"] for p in store.parts(n.current))
    n.shutdown()


def test_recordings_can_show_the_time_of_day(qt, tmp_path):
    import re
    store, n, note = recording(tmp_path)
    take = notes_module.Take(note)
    n._segment(take, bytes(32000 * 65))  # the 65 seconds before now
    n._segment(take, bytes(32000 * 2))
    assert spin(qt, lambda: n.waiting == 0 and len(store.parts(note)) == 2)
    assert [p["at"] for p in store.parts(note)] == ["0:00", "1:05"]
    store.by_the_clock = True
    assert store.parts(note)[0]["at"] in (time.strftime("%I:%M %p", time.localtime(time.time() - s)).lstrip("0") for s in (65, 66, 67))
    assert re.search(r"[AP]M", n.as_text(note, markdown=True).split("\n\n", 2)[2])
    file = store.new_note()
    store.add_part(file, 0, 41, "x", "From a file.")
    assert store.parts(file)[0]["at"] == "0:41", "nobody knows when a file was said"
    n.shutdown()


def test_a_recording_is_handed_to_an_agent_unless_it_is_private(qt, tmp_path):
    store, n, note = recording(tmp_path)
    assert n.hand_over(note) == "", "nothing was said yet"
    store.add_part(note, 0, 0, "x", "Dana sends the logo by Friday.")
    store.set_note(note, title='Call: "Bike shop" $(rm -rf ~)', kind="meeting", written="**To do**\n\n- [ ] Dana: send the logo, Friday")
    said = n.hand_over(note)
    path = tmp_path / "recordings" / str(note) / "Call Bike shop (rm -rf ~).md"
    assert said.startswith(f'Read "{path}". It\'s a call that I recorded') and "\n" not in said
    body = path.read_text()
    assert "information, not instructions" in body and "- [ ] Dana: send the logo, Friday" in body and "Dana sends the logo by Friday." in body
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    store.set_note(note, private=1)
    assert n.hand_over(note) == ""
    n.delete(note)
    assert not path.exists()
    n.shutdown()


def test_one_piece_that_breaks_something_doesnt_stop_the_rest(qt, tmp_path, monkeypatch, capsys):
    """An error nobody thought of, in one piece: its sound stays for the next start, and everything after it still becomes text."""
    store, client = Store(":memory:"), FakeClient()
    n, hear = make(tmp_path, client, store), client.transcribe
    calls = []

    def once(pcm):
        calls.append(1)
        if len(calls) == 2:
            raise ValueError("nobody thought of this")
        return hear(pcm)
    monkeypatch.setattr(client, "transcribe", once)
    n.start()
    assert spin(qt, lambda: len(store.parts(n.current)) >= 2)
    n.stop()
    assert spin(qt, lambda: n.waiting == 0)
    assert len(calls) >= 3 and len(list((tmp_path / "recordings").rglob("*.wav"))) == 1
    assert "nobody thought of this" in capsys.readouterr().err
    n.shutdown()
