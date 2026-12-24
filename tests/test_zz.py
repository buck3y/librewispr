import pytest
from syncing import Device, let_in, settle
from test_sync import three, server  # noqa
from sotto.memory import Memory
import time

@pytest.mark.parametrize("i", range(60))
def test_a(three, i):
    laptop, desktop, _, _ = three
    for d in (laptop, desktop):
        d.sync.switch("history", True)
        d.sync.switch("recordings", True)
    laptop.say("The zeppelin leaves at nine")
    note = laptop.store.new_note("meeting")
    laptop.store.add_part(note, 1000, 0, "x", "Tune the balalaika first, it takes half an hour in the cold", who="s1")
    laptop.store.add_part(note, 2000, 0.1, "x", "And then the xylophone, which nobody has touched since the summer", who="s2")
    laptop.store.name_speaker(note, "s2", "Theodora")
    laptop.store.set_note(note, title="Orchestra", seconds=60, written="### Order\n\nBalalaika, xylophone")
    settle(laptop, desktop)
    for d in (laptop, desktop):
        m = Memory(d.folder / "sotto.db"); m.refresh()
        f = m.find("Theodora")
        if not f.moments:
            print(d.name, f.query, time.time(), [tuple(r) for r in m.db.execute("select m.*, words, about from moments m join said on said.rowid=m.id")], [tuple(r) for r in m.db.execute("select * from speakers")], [tuple(r) for r in m.db.execute("select * from notes")])
            assert 0
