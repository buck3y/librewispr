"""Long recordings: nothing that was said may get lost."""
import sys
import time

import pytest
from PySide6.QtCore import QCoreApplication

from sotto import notes as notes_module
from sotto.client import ServerError
from sotto.config import Config
from sotto.notes import Notes
from sotto.store import Store


class FakeClient:
    down = False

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
    return QCoreApplication.instance() or QCoreApplication([])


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
    c.update({"sounds": False, "mic_command": f"{sys.executable} {script}", **settings})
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


def test_keeping_audio_does_not_transcribe_it_twice(qt, tmp_path):
    store, client = Store(":memory:"), FakeClient()
    n = make(tmp_path, client, store, keep_audio=True)
    n.start()
    assert spin(qt, lambda: len(store.parts(n.current)) >= 3)
    n.shutdown()
    assert spin(qt, lambda: n.waiting == 0)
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
    assert s.db.execute("SELECT COUNT(*) FROM parts").fetchone()[0] == 0 and s.history() == [] and s.stats()["words"] == 1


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
