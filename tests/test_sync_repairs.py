"""Things that go wrong between devices and server, and what is left of the user's changes afterwards. Two devices, and the real server without a network."""
import time

import pytest

from sotto import sealed, sync
from sotto.sealed import b64
from sotto.sync import Trouble
from syncing import Device, directly, let_in, settle


@pytest.fixture
def server(tmp_path, monkeypatch):
    call = directly(None, tmp_path / "server")
    monkeypatch.setattr(sync.Server, "call", call)
    monkeypatch.setattr(sync, "AGAIN_S", 0)  # when something doesn't add up, look at everything at once, and not in an hour
    return call.app


@pytest.fixture
def two(tmp_path, server):
    """Both have a snippet and a recording."""
    laptop, desktop = Device(tmp_path, "Laptop"), Device(tmp_path, "Desktop")
    laptop.sync.set_up("http://localhost", server.store.invite(1), "Laptop")
    let_in(laptop, desktop)
    for d in (laptop, desktop):
        d.sync.switch("history", True)
        d.sync.switch("recordings", True)
    n = laptop.store.new_note("meeting")
    laptop.store.add_part(n, 0, 0, "", "Can you send the budget by Thursday, and the plan for the spring too?", who="s1")
    laptop.store.add_part(n, 1000, 9, "", "Yes, both of them, first thing in the morning, before anybody is here.", who="s2")
    laptop.store.set_note(n, title="Call", seconds=60)
    laptop.store.add_snippet("address", "Old Street 1")
    settle(laptop, desktop)
    assert see(desktop) == see(laptop) == ("Old Street 1", "Call", 0)
    return laptop, desktop


def see(d: Device) -> tuple:
    note = d.store.notes()[0]
    return d.snippets()["address"], note["title"], note["private"]


def change(d: Device) -> None:
    """What the user does, and wouldn't want to lose."""
    d.store.add_snippet("address", "New Street 2")
    d.store.set_note(d.store.notes()[0]["id"], title="Salaries", private=1)


CHANGED = ("New Street 2", "Salaries", 1)


# --- something older in the place of a change -------------------------------------------------------------------
def damage(server, version=None) -> None:
    """One bit in every envelope that was changed. With a version, the server also claims that it's a newer one."""
    with server.store.open(write=True) as db:
        for r in db.execute("SELECT id, version, envelope FROM items WHERE version>1").fetchall():
            db.execute("UPDATE items SET version=?, envelope=? WHERE id=?", (version or r["version"], r["envelope"][:-1] + bytes([r["envelope"][-1] ^ 1]), r["id"]))


def test_a_damaged_envelope_does_not_undo_the_newest_change(two, server):
    laptop, desktop = two
    change(desktop)
    desktop.round()
    damage(server)
    settle(laptop, desktop)
    settle(laptop, desktop)
    assert see(desktop) == see(laptop) == CHANGED and any("damaged" in n for n in laptop.notices)


def test_an_invented_version_does_not_stand_in_the_way(two, server):
    laptop, desktop = two
    change(desktop)
    desktop.round()
    damage(server, version=900)
    settle(laptop, desktop)
    desktop.store.add_snippet("address", "Third Street 3")
    settle(desktop, laptop)
    assert see(desktop) == see(laptop) == ("Third Street 3", "Salaries", 1)


def test_an_invented_version_that_nobody_looked_at(two, server):
    laptop, desktop = two
    change(desktop)
    settle(desktop, laptop)
    damage(server, version=900)
    desktop.store.add_snippet("address", "Third Street 3")
    settle(desktop, laptop)
    assert see(desktop) == see(laptop) == ("Third Street 3", "Salaries", 1)


def test_a_change_on_top_of_an_older_state(two, server):
    """The server shows the laptop nothing of what the desktop did. So the laptop goes on from an older state, and its versions are higher in the end."""
    laptop, desktop = two
    with server.store.open() as db:
        before = db.execute("SELECT * FROM items").fetchall()
    change(desktop)
    desktop.round()
    with server.store.open(write=True) as db:
        db.executemany("INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?)", [tuple(r) for r in before])
    for title in ("Call one", "Call two"):
        laptop.store.set_note(laptop.store.notes()[0]["id"], title=title)
        laptop.round()
    settle(desktop, laptop)
    assert see(desktop) == see(laptop) == ("New Street 2", "Call two / Salaries", 1), "both titles are there, and it's still private"


def test_deleted_on_top_of_an_older_state(two, server):
    laptop, desktop = two
    laptop.say("One that is corrected here, and deleted there")
    settle(laptop, desktop)
    with server.store.open() as db:
        before = db.execute("SELECT * FROM items").fetchall()
    desktop.store.edit_history(desktop.store.history()[0]["id"], "Corrected", learn=False)
    desktop.round()
    with server.store.open(write=True) as db:
        db.executemany("INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?)", [tuple(r) for r in before])
    laptop.store.delete_history(laptop.store.history()[0]["id"])
    settle(laptop, desktop, laptop)
    assert desktop.said() == laptop.said() == ["Corrected"], "a change made by a person stays"
    laptop.store.delete_history(laptop.store.history()[0]["id"])
    settle(laptop, desktop)
    assert desktop.said() == laptop.said() == [], "and this time it's known"


@pytest.mark.parametrize("here, there, both", [([1], [], 1), ([1, 0], [], 0), ([1, 0, 1], [], 1), ([1], [1, 0], 1), ([1, 0], [1, 0], 0)])
def test_private_when_both_switched_it(two, here, there, both):
    laptop, desktop = two
    for d, switched in ((laptop, here), (desktop, there)):
        for on in switched:
            d.store.set_note(d.store.notes()[0]["id"], private=on)
    settle(laptop, desktop)
    assert see(laptop)[2] == see(desktop)[2] == both
    desktop.store.set_note(desktop.store.notes()[0]["id"], private=1 - both)
    settle(desktop, laptop)
    assert see(laptop)[2] == see(desktop)[2] == 1 - both, "and it can be switched again"


# --- a new key that somebody hasn't heard of --------------------------------------------------------------------
@pytest.fixture
def three(two, tmp_path):
    phone = Device(tmp_path, "Phone")
    let_in(two[0], phone)
    settle(*two, phone)
    return *two, phone


def restore(server, copy) -> None:
    from sotto_server import store
    store.restore(server.store.path.parent, copy)
    server.logins.things.clear()  # it was stopped for that


def test_changes_after_a_backup_from_before_a_removal_was_restored(three, server, tmp_path):
    laptop, desktop, phone = three
    server.store.backup(tmp_path / "backup.db")
    laptop.sync.remove(phone.sync.id)  # the desktop is asleep
    laptop.say("After the phone was stolen")
    laptop.round()
    restore(server, tmp_path / "backup.db")
    change(desktop)
    desktop.say("The first one to be back")
    desktop.round()
    settle(laptop, desktop)
    settle(laptop, desktop)
    assert see(desktop) == see(laptop) == CHANGED, "nothing is lost, and nothing is there twice"
    assert sorted(desktop.said()) == sorted(laptop.said()) == ["After the phone was stolen", "The first one to be back"]
    for d in (laptop, desktop):
        d.notices.clear()
        d.round()
    assert not laptop.notices + desktop.notices, "and then it's quiet"


def test_a_server_that_holds_back_a_removal(three, server):
    laptop, desktop, phone = three
    n = laptop.sync.page.n
    laptop.sync.remove(phone.sync.id)
    with server.store.open(write=True) as db:
        db.execute("UPDATE accounts SET n=?, epoch=1", (n,))
    change(desktop)
    desktop.round()
    with server.store.open(write=True) as db:
        db.execute("UPDATE accounts SET n=?, epoch=2", (n + 1,))
    settle(laptop, desktop)
    settle(laptop, desktop)
    assert see(desktop) == see(laptop) == CHANGED


# --- two devices each wrote the next page -----------------------------------------------------------------------
@pytest.fixture
def forked(three, server, tmp_path):
    """The laptop removed the phone, and then a backup from before that was restored."""
    laptop, _, phone = three
    server.store.backup(tmp_path / "backup.db")
    laptop.sync.remove(phone.sync.id)
    change(laptop)
    laptop.round()
    restore(server, tmp_path / "backup.db")
    return three


def test_two_devices_that_each_changed_the_list_end_up_with_one(forked, tmp_path):
    laptop, desktop, phone = forked
    tablet = Device(tmp_path, "Tablet")
    let_in(desktop, tablet)
    desktop.say("Said on the desktop")
    desktop.round()
    laptop.round()
    assert phone.sync.id not in {d["id"] for d in laptop.sync.devices()} and laptop.sync.page.epoch == 2, "it is removed once more, before anything is sent"
    settle(desktop, tablet, laptop)
    settle(desktop, tablet, laptop)
    assert laptop.sync.page.hash == desktop.sync.page.hash == tablet.sync.page.hash and [d["name"] for d in laptop.sync.devices()] == ["Laptop", "Desktop", "Tablet"]
    assert see(laptop) == see(desktop) == CHANGED and laptop.said() == desktop.said() == ["Said on the desktop"]
    with pytest.raises(Trouble, match="removed"):
        phone.round()


def test_a_new_phrase_that_got_lost_with_the_register(forked):
    laptop, desktop, _ = forked
    desktop.new_phrase()
    settle(laptop, desktop)
    assert len(laptop.sync.page.ways) == 1 and laptop.sync.page.ways.keys() == desktop.sync.page.ways.keys(), "the newer one counts"
    assert any("phrase was changed" in n for n in laptop.notices) and see(desktop) == CHANGED


def test_the_only_phrase_was_replaced(three, server, tmp_path):
    laptop, desktop, phone = three
    server.store.backup(tmp_path / "backup.db")
    laptop.new_phrase()
    restore(server, tmp_path / "backup.db")
    desktop.sync.remove(phone.sync.id)
    settle(laptop, desktop)
    assert not laptop.sync.page.ways and any("no recovery phrase any more" in n for n in laptop.notices), "the old one stays invalid, and the new one can't be put back without its words"
    laptop.new_phrase()
    settle(desktop, laptop)
    assert len(desktop.sync.page.ways) == 1


def test_the_first_words_were_never_written_down(tmp_path, server):
    laptop, desktop = Device(tmp_path, "Laptop"), Device(tmp_path, "Desktop")
    words = laptop.sync.set_up("http://localhost", server.store.invite(1), "Laptop")
    laptop.again()  # LibreWispr was closed while they were on the screen
    let_in(laptop, desktop)
    settle(laptop, desktop)
    kept = (tmp_path / "Laptop/sync.json").read_text()
    assert laptop.sync.unwritten and not desktop.sync.unwritten and words not in kept and b64(sealed.entropy_of(words)) not in kept
    desktop.new_phrase()  # on any device
    settle(laptop, desktop)
    assert not laptop.sync.unwritten


def test_the_first_words_are_on_paper(tmp_path, server):
    laptop = Device(tmp_path, "Laptop")
    laptop.sync.set_up("http://localhost", server.store.invite(1), "Laptop")
    laptop.sync.written()
    laptop.again()
    assert not laptop.sync.unwritten


@pytest.mark.parametrize("arrived", [True, False])
@pytest.mark.parametrize("killed", [True, False])
def test_the_connection_breaks_while_the_phrase_is_changed(tmp_path, server, monkeypatch, arrived, killed):
    laptop, call = Device(tmp_path, "Laptop"), sync.Server.call
    old, new = laptop.sync.set_up("http://localhost", server.store.invite(1), "Laptop"), sealed.phrase_of(bytes(16))
    laptop.store.add_word("Qwen")

    def broken(self, method, path, body=None, **query):
        if (method, path) != ("POST", "/v1/pages"):
            return call(self, method, path, body, **query)
        if arrived:
            call(self, method, path, body, **query)
        if killed:
            raise KeyboardInterrupt
        raise Trouble("Can't reach the server", "offline")
    monkeypatch.setattr(sync.Server, "call", broken)
    with pytest.raises(KeyboardInterrupt if killed else Trouble, match=None if killed else "Keep both"):
        laptop.sync.new_phrase(new)
    monkeypatch.setattr(sync.Server, "call", call)
    laptop.again()
    laptop.round()
    assert laptop.notices == ["Your new recovery phrase works now, and the old one doesn't any more" if arrived else "Your new recovery phrase didn't reach the server and doesn't work. Keep the old one"]
    laptop.round()
    assert len(laptop.notices) == 1, "said once"
    rescued = Device(tmp_path, "Rescued")
    with pytest.raises(Trouble, match="No account"):
        rescued.sync.recover("http://localhost", old if arrived else new, "Rescued")
    rescued.sync.recover("http://localhost", new if arrived else old, "Rescued")
    rescued.round()
    assert set(rescued.words()) == {"Qwen"}


def test_asking_again_after_the_answer_got_lost(tmp_path, server, monkeypatch):
    """The words are still on the screen, and the user presses the button once more."""
    laptop, desktop = Device(tmp_path, "Laptop"), Device(tmp_path, "Desktop")
    laptop.sync.set_up("http://localhost", server.store.invite(1), "Laptop")
    let_in(laptop, desktop)
    new, once = sealed.phrase_of(bytes(16)), [True]
    monkeypatch.setattr(sync.Server.call, "lose", lambda: "phrase" in laptop.sync.data and once and once.pop())
    with pytest.raises(Trouble, match="Keep both"):
        laptop.sync.new_phrase(new)
    laptop.sync.new_phrase(new)
    settle(laptop, desktop)
    laptop.sync.new_phrase(new)
    assert not laptop.notices[1:] and laptop.sync.page.ways.keys() == {sealed.phrase_keys(bytes(16)).sign} and laptop.sync.page.hash == desktop.sync.page.hash


def test_a_removed_device_cannot_write_its_way_back(forked, tmp_path):
    laptop, _, phone = forked
    let_in(phone, Device(tmp_path, "Thief"))
    with pytest.raises(Trouble, match="set it up again") as e:
        laptop.round()
    assert e.value.why == "forged" and phone.sync.id not in {d["id"] for d in laptop.sync.devices()}
    phone.round()
    assert phone.snippets()["address"] == "Old Street 1", "and it learned nothing new"


# --- killed at a bad moment ---------------------------------------------------------------------------------------
def test_a_deletion_that_was_about_to_be_sent(two):
    laptop, desktop = two
    laptop.say("Something I regret")
    settle(laptop, desktop)
    laptop.store.delete_history(laptop.store.history()[0]["id"])
    next(laptop.sync.items.outgoing(laptop.sync.over))  # the first thing _push does
    laptop.again()
    settle(laptop, desktop)
    assert desktop.said() == []


def test_nothing_without_content_is_sent_again(two):
    laptop, desktop = two
    laptop.say("Something")
    settle(laptop, desktop)
    id_ = laptop.sync.items.db.execute("SELECT id FROM sync_items WHERE kind='history'").fetchone()["id"]
    laptop.store.db.execute("UPDATE history SET text=''")  # as if it hadn't been transcribed yet
    laptop.store.db.commit()
    laptop.sync.items.again(id_)
    settle(laptop, desktop)
    assert desktop.said() == ["Something"] and not laptop.notices + desktop.notices


def test_something_that_was_about_to_be_sent_again(two):
    """The same content, because the server lost it or there's a new key."""
    laptop, desktop = two
    i, before = laptop.sync.items, laptop.sync.items.marks()
    with i:
        assert all([i.again(id_) for id_ in before])
    next(i.outgoing(laptop.sync.over))
    laptop.again()
    settle(laptop, desktop)
    after = desktop.sync.items.marks()
    assert after == laptop.sync.items.marks() and all(after[id_][0] == version + 1 for id_, (version, _) in before.items())
    laptop.round()
    assert laptop.sync.items.marks() == after, "once"


# --- deleted here, changed there --------------------------------------------------------------------------------
@pytest.mark.parametrize("deleter_first", [True, False])
def test_a_recording_that_stays_keeps_who_said_what(two, deleter_first):
    laptop, desktop = two
    n, there = laptop.store.notes()[0]["id"], desktop.store.notes()[0]["id"]
    laptop.store.name_speaker(n, "s1", "Dana")
    settle(laptop, desktop)
    laptop.store.delete_note(n)
    desktop.store.set_note(there, title="Budget 2027")
    for _ in range(3):
        settle(*(two if deleter_first else (desktop, laptop)))
    for d in two:
        note = d.store.notes()[0]
        assert note["title"] == "Budget 2027" and [p["who"] for p in d.store.parts(note["id"])] == ["Dana", "Speaker 2"]
    assert laptop.sync.items.marks() == desktop.sync.items.marks()


def test_names_go_with_their_recording(two):
    laptop, desktop = two
    laptop.store.delete_note(laptop.store.notes()[0]["id"])
    settle(laptop, desktop, laptop)
    for d in two:
        assert not d.store.notes() and not d.store._all("SELECT * FROM speakers") and not d.sync.items.db.execute("SELECT 1 FROM sync_items WHERE kind='speakers' AND state<>'gone'").fetchone()


# --- a recording that is still being worked on --------------------------------------------------------------------
@pytest.mark.parametrize("busy", [False, True])
def test_a_change_that_arrives_while_notes_are_being_written(two, busy):
    laptop, desktop = two
    n = laptop.store.notes()[0]["id"]
    writing = {n} if busy else set()
    laptop.sync.items.kept.busy = lambda: writing
    laptop.store.set_note(n, private=1, title="Salaries")
    laptop.store.name_speaker(n, "s1", "Dana")
    there = desktop.store.notes()[0]["id"]
    desktop.store.set_note(there, title="Budget")
    desktop.store.name_speaker(there, "s2", "Priya")
    desktop.round()
    laptop.round()
    assert see(laptop)[1:] == ("Budget / Salaries", 1) and set(laptop.store.speakers(n).values()) == {"Dana", "Priya"}
    settle(desktop)
    assert see(desktop)[1] == ("Budget" if busy else "Budget / Salaries"), "nothing is sent before it's finished"
    writing.clear()
    settle(laptop, desktop)
    assert see(desktop) == see(laptop) and set(desktop.store.speakers(there).values()) == {"Dana", "Priya"}


def test_deleted_there_while_it_is_changed_and_worked_on_here(two):
    laptop, desktop = two
    n = laptop.store.notes()[0]["id"]
    laptop.sync.items.kept.busy = lambda: {n}
    laptop.store.set_note(n, written="My own corrections")
    desktop.store.delete_note(desktop.store.notes()[0]["id"])
    desktop.round()
    laptop.round()
    assert laptop.store.note(n)["written"] == "My own corrections", "a change made by a person stays"


# --- an earlier LibreWispr on the same database ------------------------------------------------------------------------
def test_what_an_earlier_sotto_tidies_up_stays_on_the_others(two):
    """It has "Keep for" too, but knows nothing of sync: it just deletes what is old, whoever said it."""
    laptop, desktop = two
    desktop.say("Said on the desktop")
    laptop.say("Said on the laptop")
    n = desktop.store.new_note()
    desktop.store.add_part(n, 0, 0, "", "Recorded on the desktop")
    desktop.store.set_note(n, title="Theirs", seconds=9)
    settle(desktop, laptop)
    db = laptop.store.db
    db.execute("DELETE FROM history WHERE ts<?", (time.time() + 1,))
    db.execute("DELETE FROM notes")
    db.commit()
    laptop.again()
    settle(laptop, desktop)
    assert desktop.said() == ["Said on the desktop"] and [x["title"] for x in desktop.store.notes()] == ["Theirs"], "only what came from the laptop itself is gone everywhere"
    assert laptop.said() == [] and laptop.store.notes() == []
    desktop.say("One more")
    settle(desktop, laptop)
    laptop.store.delete_history(laptop.store.history()[0]["id"])
    settle(laptop, desktop)
    assert desktop.said() == ["Said on the desktop"], "and what the user deletes in this one goes everywhere"
