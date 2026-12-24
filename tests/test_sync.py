"""Three devices and a real server."""
import os
import socket
from itertools import pairwise

import pytest

from sotto.sync import ComeIn, LetIn, Server, Sync, Trouble, check_address, read_link
from syncing import Device, RealServer, let_in, settle


@pytest.fixture
def server(tmp_path):
    s = RealServer(tmp_path / "server")
    yield s
    s.stop()


@pytest.fixture
def three(tmp_path, server):
    """A laptop, a desktop and a phone that already sync, and the phrase."""
    laptop, desktop, phone = (Device(tmp_path, n) for n in ("Laptop", "Desktop", "Phone"))
    phrase = laptop.sync.set_up(server.url, server.invite(), "Laptop")
    a, b = let_in(laptop, desktop)
    c, d = let_in(desktop, phone, by_link=False)
    assert a == b and c == d and len(a) == 6
    settle(laptop, desktop, phone)
    assert [x["name"] for x in phone.sync.devices()] == ["Laptop", "Desktop", "Phone"]
    return laptop, desktop, phone, phrase


def same(*devices: Device) -> bool:
    seen = [(d.words(), d.snippets(), sorted(d.said()), d.config["styles"], {k: v for k, v in d.config["style_notes"].items() if v}, d.config["notes_style"]) for d in devices]
    marks = [d.sync.items.marks() for d in devices]
    return all(s == seen[0] for s in seen) and all(m == marks[0] for m in marks)


def test_words_snippets_styles_and_what_was_learned_go_everywhere(three):
    laptop, desktop, phone, _ = three
    laptop.store.add_word("Qwen", "quen")
    desktop.store.add_snippet("my calendar link", "https://cal.example.com/sam")
    phone.config.update({"styles": {**phone.config["styles"], "email": "casual"}, "style_notes": {"email": "Never say kind regards"}, "notes_style": "Short sentences"})
    laptop.store.learn_correction("ask cloud code about it", "ask Claude Code about it")
    settle(laptop, desktop, phone)
    assert same(laptop, desktop, phone)
    assert phone.words() == {"Qwen": "quen", "Claude Code": ""} and phone.snippets() == {"my calendar link": "https://cal.example.com/sam"}
    assert laptop.config["styles"]["email"] == "casual" and desktop.config["style_notes"] == {"email": "Never say kind regards"} and desktop.config["notes_style"] == "Short sentences"
    assert phone.store.personal().fix("tell cloud code that quen is slow")[0] == "tell Claude Code that Qwen is slow", "it corrects on the phone what was learned on the laptop"
    assert not phone.notices + desktop.notices and laptop.notices == ["Another device was let in. If that wasn't you, remove it here, and make a new recovery phrase"]
    assert laptop.config["mic"] == "" and "stt_key" not in str(laptop.sync.items.db.execute("SELECT group_concat(base) FROM sync_items").fetchone()[0])


def test_offline_changes_on_two_sides(three):
    laptop, desktop, phone, _ = three
    laptop.store.add_word("Qwen", "quen")
    laptop.store.add_snippet("sig", "Best,\nMe")
    laptop.store.add_snippet("address", "12 Quay St")
    settle(laptop, desktop, phone)
    # nobody talks to the server for a while
    laptop.store.add_word("Qwen", "quen, kwen")
    phone.store.add_word("Qwen", "quen, queen")
    phone.store.add_word("Priyanka")
    laptop.store.add_word("Priyanka", "pre anchor")  # the same new word on both
    laptop.store.add_snippet("sig", "Cheers,\nMe")
    phone.store.add_snippet("sig", "Regards,\nMe")
    desktop.store.add_snippet("address", "14 Quay St")
    laptop.config.update({"style_notes": {"chat": "No emoji"}})
    phone.config.update({"style_notes": {"chat": "Lower case"}})
    settle(laptop, desktop, phone)
    assert same(laptop, desktop, phone)
    assert sorted(desktop.words()["Qwen"].split(", ")) == ["kwen", "queen", "quen"] and desktop.words()["Priyanka"] == "pre anchor"
    assert desktop.snippets() == {"sig": "Cheers,\nMe", "sig (Phone)": "Regards,\nMe", "address": "14 Quay St"}, "the first one keeps its place, the other is kept beside it"
    assert desktop.config["style_notes"]["chat"] == "No emoji\n\nLower case"
    assert any("sig" in c for c in phone.sync.items.clashes)


def test_counts_add_up_and_are_not_sent_all_the_time(three):
    laptop, desktop, phone, _ = three
    laptop.store.add_word("Kubernetes")
    settle(laptop, desktop, phone)
    for d in three[:3]:
        for _ in range(2):
            d.store.learn_use("The Kubernetes cluster is slow")
    phone.sync.items.db.execute("INSERT OR REPLACE INTO sync_meta VALUES('counts_at', unixepoch())")
    before = laptop.sync.items.marks()
    phone.round()
    laptop.sync.items.db.execute("INSERT OR REPLACE INTO sync_meta VALUES('counts_at', unixepoch())")
    laptop.round()
    assert laptop.sync.items.marks() == before, "only counts changed: that can wait"
    for d in three[:3]:
        d.sync.items.db.execute("DELETE FROM sync_meta WHERE key='counts_at'")
        d.round()
        d.sync.items.db.execute("DELETE FROM sync_meta WHERE key='counts_at'")
    settle(laptop, desktop, phone)
    assert [d.store.words()[0]["uses"] for d in three[:3]] == [6, 6, 6]


def test_deleting_goes_everywhere_but_not_over_a_change(three):
    laptop, desktop, phone, _ = three
    for w in ("Qwen", "Ghostty", "Tailscale"):
        laptop.store.add_word(w)
    laptop.store.add_snippet("sig", "Best")
    settle(laptop, desktop, phone)
    phone.store.delete_word(next(w["id"] for w in phone.store.words() if w["word"] == "Qwen"))
    phone.store.delete_snippet(phone.store.snippets()[0]["id"])
    desktop.store.learn_use("Qwen is slow")  # used elsewhere meanwhile: still deleted
    desktop.store.add_snippet("sig", "All the best")  # changed by hand elsewhere: stays
    settle(phone, desktop, laptop)
    assert same(laptop, desktop, phone)
    assert set(laptop.words()) == {"Ghostty", "Tailscale"} and laptop.snippets() == {"sig": "All the best"}
    for _ in range(4):
        laptop.store.learn_use("Qwen again")
    assert "Qwen" not in laptop.words(), "what was deleted isn't learned again on another device either"
    laptop.store.forget_learned()
    settle(laptop, desktop, phone)
    assert same(laptop, desktop, phone)


def test_history_and_recordings_only_when_switched_on(three, server):
    laptop, desktop, phone, _ = three
    laptop.say("Look at the parser", "/home/sam/code/importer")
    n = laptop.store.new_note("meeting")
    laptop.store.add_part(n, 0, 0, "budget is fine", "The budget is fine.")
    laptop.store.set_note(n, title="Budget", seconds=60, written="**To do**\n\n- Send it")
    settle(laptop, desktop, phone)
    assert phone.said() == [] and phone.store.notes() == []
    before = len(laptop.sync.items.marks())
    for d in (laptop, phone):
        d.sync.switch("history", True)
    settle(laptop, desktop, phone)
    assert phone.said() == ["Look at the parser"] and desktop.said() == [] and len(laptop.sync.items.marks()) == before + 1
    assert phone.store.history()[0]["from"] == "Laptop" and laptop.store.history()[0]["from"] == ""
    assert phone.store.words_said() == 0, "counts belong to the device where you spoke"
    desktop.sync.switch("history", True)  # later, and it still gets everything
    for d in three[:3]:
        d.sync.switch("recordings", True)
    settle(laptop, desktop, phone)
    assert desktop.said() == ["Look at the parser"] and desktop.store.notes()[0]["name"] == "Budget" and desktop.store.notes()[0]["when"].endswith(", from Laptop")
    assert desktop.store.parts(desktop.store.notes()[0]["id"])[0]["text"] == "The budget is fine."
    phone.sync.switch("history", False)
    laptop.say("Not for the phone")
    settle(laptop, desktop, phone)
    assert phone.said() == ["Look at the parser"] and desktop.said() == ["Not for the phone", "Look at the parser"]
    phone.store.delete_history()
    settle(laptop, desktop, phone)
    assert len(desktop.said()) == 2, "it doesn't sync there, so deleting there is only for there"
    phone.sync.switch("history", True)
    settle(phone, laptop, desktop)
    assert len(phone.said()) == 2


def test_picking_up_on_another_computer(three):
    laptop, desktop, phone, _ = three
    for d in (laptop, desktop):
        d.sync.switch("history", True)
    laptop.say("Fix the import for empty rows", "/home/sam/code/importer")
    laptop.say("Now write a test for it", "/home/sam/code/importer")
    laptop.say("Something else", "/home/sam/code/website")
    settle(laptop, desktop)
    got = desktop.store.sessions("C:\\work\\importer")
    assert len(got) == 1 and got[0]["device"] == "Laptop" and got[0]["when"].endswith(" on Laptop") and got[0]["count"] == 2
    words = desktop.store.recap(got[0])
    assert "on another device, Laptop, that has closed" in words and "2. (" in words and "empty rows" in words and "Something else" not in words
    assert laptop.store.sessions("/home/sam/code/importer")[0]["device"] == "" and "another device" not in laptop.store.recap(laptop.store.sessions("/home/sam/code/importer")[0])
    desktop.say("And the readme", "C:\\work\\importer")
    settle(desktop, laptop)
    assert [s["device"] for s in desktop.store.sessions("C:\\work\\importer")] == ["", "Laptop"]
    assert [s["device"] for s in laptop.store.sessions("/home/sam/code/importer")] == ["Desktop", ""]


def test_a_correction_on_both_sides_loses_nothing(three):
    laptop, desktop, phone, _ = three
    for d in three[:3]:
        d.sync.switch("history", True)
    laptop.say("Ask Priyanka about it")
    settle(*three[:3])
    laptop.store.edit_history(laptop.store.history()[0]["id"], "Ask Priyanka about the parser")
    phone.store.edit_history(phone.store.history()[0]["id"], "Ask Priyanka about lunch")
    settle(laptop, phone, desktop)
    assert same(laptop, desktop, phone) and sorted(desktop.said()) == ["Ask Priyanka about lunch", "Ask Priyanka about the parser"]
    desktop.store.delete_history()
    settle(desktop, laptop, phone)
    assert laptop.said() == phone.said() == []


def test_each_device_keeps_things_as_long_as_it_wants(three):
    laptop, desktop, phone, _ = three
    for d in (laptop, phone):
        d.sync.switch("history", True)
    laptop.say("From the laptop")
    phone.say("From the phone")
    settle(laptop, phone)
    for d in (laptop, phone):
        d.store.db.execute("UPDATE history SET ts=ts-10*86400")
        d.store.db.commit()
    settle(laptop, phone)
    phone.store.prune(7)  # the phone keeps a week, the laptop everything
    settle(phone, laptop, phone)
    assert phone.said() == [] and laptop.said() == ["From the laptop"], "the phone's own goes everywhere, the laptop's only from the phone"
    phone.sync._pull(everything=True)
    assert phone.said() == []


def test_removing_a_device(three, server):
    laptop, desktop, phone, _ = three
    laptop.store.add_word("Before")
    settle(laptop, desktop, phone)
    stolen = phone.sync
    old_keys = dict(stolen.keys)
    laptop.sync.remove(stolen.id)
    laptop.store.add_word("After")
    settle(laptop, desktop)
    assert "After" in desktop.words() and [d["name"] for d in desktop.sync.devices()] == ["Laptop", "Desktop"]
    with pytest.raises(Trouble, match="removed") as e:
        phone.round()
    assert e.value.why == "removed" and "Before" in phone.words() and "After" not in phone.words()
    # Even with the server's whole database, the old key opens nothing that came later.
    import sqlite3

    from sotto.sealed import Broken, unseal
    opened, closed = 0, 0
    for r in sqlite3.connect(server.folder / "sync.db").execute("SELECT id, version, epoch, envelope FROM items"):
        try:
            unseal(old_keys.get(r[2], old_keys[1]), stolen.account, *r)
            opened += 1
        except Broken:
            closed += 1
    assert opened and closed == 1 and max(laptop.sync.keys) == 2
    assert laptop.sync.keys == desktop.sync.keys != stolen.keys


def test_the_phrase_brings_everything_back(three, tmp_path, server):
    laptop, desktop, phone, phrase = three
    laptop.sync.switch("history", True)
    laptop.store.add_word("Qwen", "quen")
    laptop.say("Remember the milk")
    laptop.sync.remove(phone.sync.id)  # the phrase still works after the key has changed
    laptop.store.add_word("Later")
    settle(laptop, desktop)
    new = Device(tmp_path, "New laptop")
    with pytest.raises(Trouble, match="isn't one of the words"):
        new.sync.recover(server.url, phrase.rsplit(" ", 1)[0] + " sotto", "New laptop")
    with pytest.raises(Trouble, match="has 12 words"):
        new.sync.recover(server.url, phrase.rsplit(" ", 1)[0], "New laptop")
    new.sync.recover(server.url, phrase, "New laptop")
    new.sync.switch("history", True)
    settle(new, desktop)
    assert new.words() == {"Qwen": "quen", "Later": ""} and new.said() == ["Remember the milk"] and new.store.history()[0]["from"] == "Laptop"
    assert [d["name"] for d in desktop.sync.devices()] == ["Laptop", "Desktop", "New laptop"]
    # A new phrase replaces the old one.
    second = new.new_phrase()
    settle(new, desktop)
    late = Device(tmp_path, "Late")
    with pytest.raises(Trouble, match="No account"):
        late.sync.recover(server.url, phrase, "Late")
    late.sync.recover(server.url, second, "Late")
    late.round()
    assert late.words() == new.words() and phrase not in (new.folder / "sync.json").read_text()


def test_leaving_and_coming_back_makes_no_doubles(three, server):
    laptop, desktop, phone, _ = three
    for d in three[:3]:
        d.sync.switch("history", True)
    laptop.store.add_word("Qwen", "quen")
    laptop.say("One")
    phone.say("Two")
    settle(*three[:3])
    laptop.sync.stop()
    assert not laptop.sync.on and not laptop.sync.file.exists() and laptop.words() == {"Qwen": "quen"} and len(laptop.said()) == 2
    assert not laptop.store.db.execute("SELECT 1 FROM sqlite_master WHERE name LIKE 'sync%'").fetchone(), "as if it had never been there"
    settle(desktop, phone)
    assert [d["name"] for d in phone.sync.devices()] == ["Desktop", "Phone"]
    laptop.store.add_word("Meanwhile")
    let_in(phone, laptop)
    laptop.sync.switch("history", True)
    settle(laptop, desktop, phone)
    assert same(laptop, desktop, phone) and laptop.words() == {"Qwen": "quen", "Meanwhile": ""} and sorted(laptop.said()) == ["One", "Two"]
    assert {h["text"]: h["from"] for h in laptop.store.history()} == {"One": "", "Two": "Phone"}, "its own dictations are still its own"


def test_stopping_can_delete_the_account(three, server):
    laptop, desktop, phone, _ = three
    laptop.store.add_word("Zanzibar")
    settle(*three[:3])
    laptop.sync.stop(delete=True)
    assert server.run("accounts").stdout.strip() == b"0 accounts" and laptop.words() == {"Zanzibar": ""}
    with pytest.raises(Trouble, match="doesn't know this device"):
        desktop.round()


def test_the_server_never_sees_a_readable_word(three, server):
    laptop, desktop, phone, phrase = three
    for d in three[:3]:
        d.sync.switch("history", True)
        d.sync.switch("recordings", True)
    laptop.store.add_word("Zanzibarium", "sansibarrium")
    laptop.store.add_snippet("my secret trigger", "Grandmother's recipe")
    laptop.config.update({"style_notes": {"chat": "Talk like a pirate"}})
    laptop.say("The quarterly numbers are embarrassing", "/home/sam/code/importer")
    n = laptop.store.new_note()
    laptop.store.add_part(n, 0, 0, "x", "Witness statement of a lighthouse keeper")
    settle(*three[:3])
    assert phone.words() == laptop.words() and phone.store.notes()
    held = b"".join(f.read_bytes() for f in server.folder.rglob("*") if f.is_file()) + server.folder.with_suffix(".log").read_bytes()
    assert len(held) > 10_000
    for word in ("Zanzibarium", "sansibarrium", "secret trigger", "recipe", "pirate", "quarterly", "embarrassing", "importer", "lighthouse", "Laptop", "Phone", "snippet", "history", "ghostty", "127.0.0.1", *map(" ".join, pairwise(phrase.split()))):  # one word of it, such as "index", is in every database
        if len(word) > 4:
            assert word.encode() not in held and word.lower().encode() not in held.lower(), word
    import base64
    for word in ("Zanzibarium", "lighthouse keeper"):  # nor in base64, whichever way it falls
        for shift in range(3):
            assert base64.b64encode(b" " * shift + word.encode())[4:-4] not in held
    for key in laptop.sync.keys.values():
        assert key not in held


def test_invitations(tmp_path, server):
    laptop, other = Device(tmp_path, "Laptop"), Device(tmp_path, "Other")
    with pytest.raises(Trouble, match="invitation"):
        laptop.sync.set_up(server.url, "AAAAA-AAAAA-AAAAA-AAAAA", "Laptop")
    code = server.invite()
    laptop.sync.set_up(server.url, " " + code.lower().replace("-", " "), "Laptop")
    with pytest.raises(Trouble, match="invitation"):
        other.sync.set_up(server.url, code, "Other")
    assert not other.sync.on
    # Two accounts on one server have nothing to do with each other.
    other.sync.set_up(server.url, server.invite(), "Other")
    laptop.store.add_word("Mine")
    settle(laptop, other)
    assert other.words() == {} and server.run("accounts").stdout.count(b"1 device,") == 2


def test_someone_in_between(three, tmp_path, server):
    """A server that joins in as if it were the other device."""
    laptop, _, _, _ = three
    new = Device(tmp_path, "New")
    from sotto import sealed
    for by_link in (True, False):
        host = LetIn(laptop.sync, by_link)
        evil = sealed.new_keys().box_secret
        fake = sealed.sodium.crypto_scalarmult_base(evil)
        notes: dict = {}
        host._notes, host._say = lambda: dict(notes), lambda name, note: notes.__setitem__(name, note)
        notes["commit"] = sealed.commitment(fake)
        host.look()
        notes["new"] = fake
        host.look()
        assert host.stage == "check"
        between = sealed.joining(evil, host.room, host.public, fake)  # it doesn't know the link's key
        assert (between.number == host.number) == (not by_link), "what it shows to its own side; the new device shows another number"
        thief = sealed.new_keys()
        notes["hello"] = between.lock(True, {"name": "New", "sign": sealed.b64(thief.sign), "box": sealed.b64(thief.box)})
        if by_link:
            host.yes()  # even if nobody looks at the numbers
            with pytest.raises(Trouble, match="in between"):
                host.look()
        else:
            host.look()
            assert thief.sign not in laptop.sync.page.devices, "nothing happens until someone says that the numbers match"
    # Changing the key after the promise is noticed.
    host = LetIn(laptop.sync, False)
    notes.clear()
    host._notes, host._say = lambda: dict(notes), lambda name, note: notes.__setitem__(name, note)
    notes["commit"] = sealed.commitment(fake)
    host.look()
    notes["new"] = sealed.sodium.crypto_scalarmult_base(sealed.new_keys().box_secret)
    with pytest.raises(Trouble, match="in between"):
        host.look()
    guest = ComeIn(new.sync, server.url, LetIn(laptop.sync, False).code, "New")
    guest.no()
    with pytest.raises(Trouble, match="Stopped"):
        guest.look()


def test_addresses_and_links():
    assert check_address(" sync.example.com/ ") == "https://sync.example.com" and check_address("https://home.example.com:8443/sotto/") == "https://home.example.com:8443/sotto"
    assert check_address("http://192.168.1.5:8000") and check_address("http://100.90.1.2:8000") and check_address("http://localhost:8000") and check_address("http://box.local")
    for wrong in ("http://sync.example.com", "http://8.8.8.8", "ftp://x", "", "https://", "http://a b", "https://me:pw@x.com", "https://x:99999999", "https://x\u2100.com", "https://[fd00::1", "https://\u2603.com"):
        with pytest.raises(Trouble):
            check_address(wrong)
    assert read_link("sotto:setup?server=https%3A%2F%2Fsync.example.com&invite=ABC") == {"do": "setup", "server": "https://sync.example.com", "invite": "ABC"}
    for wrong in ("https://example.com", "sotto:setup?server=https%3A%2F%2Fx.com", "sotto:join?room=ABC", "sotto:format?server=x"):
        with pytest.raises(Trouble):
            read_link(wrong)


def test_a_server_whose_name_has_an_umlaut(tmp_path, server, monkeypatch):
    find = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: find("127.0.0.1" if host in ("xn--mller-kva.local", b"xn--mller-kva.local") else host, *a, **k))
    laptop, typed = Device(tmp_path, "Laptop"), server.url.replace("127.0.0.1", "Müller.local")
    laptop.sync.set_up(typed, server.invite(), "Laptop")
    laptop.round()
    assert laptop.sync.data["server"] == server.url.replace("127.0.0.1", "xn--mller-kva.local")
    laptop.sync.data["server"] = typed  # as an earlier version kept it
    laptop.sync._save()
    laptop.again()
    laptop.round()


def test_without_a_server(three, server, tmp_path):
    laptop, desktop, phone, _ = three
    server.stop()
    laptop.store.add_word("Offline")
    with pytest.raises(Trouble, match="Can't reach") as e:
        laptop.round()
    assert e.value.why == "offline"
    laptop.again()
    server.start()
    laptop.round()
    desktop.round()
    assert desktop.words() == {"Offline": ""}
    with pytest.raises(Trouble, match="Can't reach"):
        Server("http://127.0.0.1:9").call("GET", "/health")


def test_changes_by_another_program_are_found_by_comparing(three):
    """Without anything in the database that points at them, as when files are edited by hand."""
    laptop, desktop, phone, _ = three
    laptop.store.add_word("Qwen", "quen")
    laptop.store.add_snippet("sig", "Best")
    laptop.store.add_snippet("old", "Gone soon")
    laptop.config.update({"style_notes": {"chat": "No emoji"}})
    settle(laptop, desktop, phone)
    assert phone.config["style_notes"] == {"chat": "No emoji"}
    for kind in ("word", "snippet"):
        laptop.sync.items.kept.watch(kind, False)
    laptop.store.add_word("Qwen", "kwen")
    laptop.store.add_snippet("new", "Hello")
    laptop.store.delete_snippet(next(s["id"] for s in laptop.store.snippets() if s["trigger"] == "old"))
    laptop.config.update({"style_notes": {}})
    laptop.round()
    assert not laptop.sync.items.waiting()
    laptop.sync.items.scan()
    settle(laptop, desktop, phone)
    assert same(laptop, desktop, phone) and phone.words()["Qwen"] == "kwen" and phone.snippets() == {"sig": "Best", "new": "Hello"}
    assert not phone.config["style_notes"].get("chat")


def test_a_folder_that_went_missing_is_not_deleted_everywhere(three):
    laptop, desktop, phone, _ = three
    for n in range(30):
        laptop.store.add_snippet(f"snippet {n}", f"text {n}")
    settle(laptop, desktop, phone)
    laptop.sync.items.kept.watch("snippet", False)  # as when files disappear, and no program deleted them
    laptop.store.db.execute("DELETE FROM snippets")
    laptop.store.db.commit()
    laptop.again()
    settle(laptop, desktop, phone)
    assert same(laptop, desktop, phone) and len(laptop.snippets()) == 30
    assert any("suddenly missing" in c for c in laptop.sync.items.clashes)


def test_dictating_while_a_lot_comes_in(three):
    """The app and sync write to the same database at the same moment. Neither may fail or wait long."""
    import threading
    import time
    laptop, _, phone, _ = three
    for d in (laptop, phone):
        d.sync.switch("history", True)
    with laptop.store.db as db:
        db.executemany("INSERT INTO history(ts,raw,text,words,speech_s,latency_ms) VALUES(?,?,?,3,2,500)", [(1e9 + n, f"raw {n}", f"Said {n}") for n in range(3000)])
    laptop.round()
    failed = []

    def fetch():
        try:
            phone.sync.round()
        except Exception as e:
            failed.append(e)
    phone.sync.items.db.close()
    from sotto.items import Items, Styles
    t = threading.Thread(target=lambda: (setattr(phone.sync, "items", Items(phone.folder / "sotto.db", Styles(phone.config))), phone.sync.items.start(phone.sync.id, "Phone", ["words", "history"]), fetch(), phone.sync.items.db.close()))
    t.start()
    waits, n = [], 0
    while t.is_alive():
        begun = time.monotonic()
        phone.store.add(f"mine {n}", f"Mine {n}", "ghostty", 2, 400, True, True)
        phone.store.learn_use("Qwen and Priyanka")
        phone.store.history(limit=20)
        waits, n = [*waits, time.monotonic() - begun], n + 1
    waits.sort()  # the very slowest can be the computer's fault, and the ones that test LibreWispr at GitHub are slow and shared
    assert not failed and n > 5 and waits[int(n * 0.95)] < (2 if os.environ.get("CI") else 0.25), (failed, n, waits[int(n * 0.95):])
    phone.sync = Sync(phone.folder, Styles(phone.config), phone.notices.append)
    settle(phone, laptop)
    assert len(laptop.said()) == len(phone.said()) == 300 and laptop.store.db.execute("SELECT COUNT(*) FROM history").fetchone()[0] == 3000 + n


def test_other_devices_hear_about_a_new_one(three, tmp_path):
    laptop, desktop, phone, _ = three
    phone.notices.clear()
    let_in(laptop, Device(tmp_path, "Tablet"))
    laptop.new_phrase()
    settle(phone)
    assert any("let in" in n for n in phone.notices) and any("phrase was changed" in n for n in phone.notices)


def test_words_brought_from_another_app(three):
    laptop, desktop, phone, _ = three
    phone.store.add_word("Cloudflare", "cloud flare")
    settle(laptop, desktop, phone)
    laptop.store.bring("word,sounds\nCloudflare,cloud flair\n" + "\n".join(f"Name{n},name {n}" for n in range(400)))
    settle(laptop, desktop, phone)
    assert same(laptop, desktop, phone) and len(phone.words()) == 401 and phone.words()["Cloudflare"] == "cloud flare, cloud flair"
    assert {w["source"] for w in phone.store.words()} == {"you"}


def test_a_private_recording_is_private_everywhere(three):
    laptop, desktop, _, _ = three
    for d in (laptop, desktop):
        d.sync.switch("recordings", True)
    n = laptop.store.new_note("meeting")
    laptop.store.add_part(n, 0, 0, "x", "About the salary.", 1.7e9)
    settle(laptop, desktop)
    there = desktop.store.notes()[0]
    assert not there["private"]
    laptop.store.set_note(n, private=1)
    desktop.store.set_note(there["id"], title="Salary")
    settle(laptop, desktop)
    assert [(x.store.notes()[0]["private"], x.store.notes()[0]["title"]) for x in (laptop, desktop)] == [(1, "Salary")] * 2
    desktop.store.set_note(there["id"], private=0)
    settle(desktop, laptop)
    assert not laptop.store.notes()[0]["private"], "and it can be taken back"


def test_what_came_from_another_device_is_found_too(three):
    from sotto.memory import Memory
    from sotto.recall import stamp
    laptop, desktop, _, _ = three
    for d in (laptop, desktop):
        d.sync.switch("history", True)
        d.sync.switch("recordings", True)
    settle(laptop, desktop)
    found = Memory(desktop.folder / "sotto.db")
    laptop.say("The spare key is with Mrs. Halloran", "/home/sam/api")
    note = laptop.store.new_note("meeting")
    laptop.store.add_part(note, 0, 0, "x", "The balcony door sticks")
    laptop.store.set_note(note, title="Handover", seconds=60)
    settle(laptop, desktop)
    key, door = found.find("Who has the spare key?").moments[0], found.find("What about the balcony door?").moments[0]
    assert "Halloran" in key.text and key.place == "api" and stamp(key).endswith("from Laptop") and stamp(door).endswith("from Laptop")
    assert door.title == "Handover" and door.recorded
    laptop.store.set_note(note, private=1)
    settle(laptop, desktop)
    assert found.find("balcony door").moments and not found.find("balcony door", for_agent=True).moments, "private for agents on every device, but not for the person"
    laptop.store.delete_history(laptop.store.history()[0]["id"])
    settle(laptop, desktop)
    assert not any("Halloran" in m.text for m in found.find("Who has the spare key?").moments)
    found.close()


def test_what_another_device_deletes_is_gone_from_the_index_at_once(three):
    from sotto.memory import Memory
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
    found = {d: Memory(d.folder / "sotto.db") for d in (laptop, desktop)}
    for m in found.values():
        m.refresh()
    assert not [(d.name, w) for d, m in found.items() for w in ("zeppelin", "balalaika", "xylophone", "Theodora") if not m.find(w).moments]
    desktop.store.set_note(desktop.store.notes()[0]["id"], title="Orchestra 2")
    settle(desktop, laptop)  # and now it's waiting to be read again
    laptop.store.delete_note(note)
    laptop.store.delete_history(laptop.store.history()[0]["id"])
    settle(laptop, desktop)
    assert "gone" in desktop.sync.items.kept.touched, "so that an answer on the screen goes too"
    for d, m in found.items():  # before anybody asks, and so before the index looks for news
        left = [m.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ("moments", "said", "unread", "vocabulary")]
        assert left == [0, 0, 0, 0], d.name
        held = b"".join(f.read_bytes().lower() for f in d.folder.glob("sotto.db*"))
        assert not [w for w in (b"zeppelin", b"balalaika", b"xylophone", b"theodora", b"orchestra") if w in held], f"{d.name}: nor anywhere in its files"
        m.close()


def test_what_is_too_old_for_one_device_leaves_its_files_and_index(three):
    """Also when it came from another one, which still has it."""
    from sotto.memory import Memory
    laptop, desktop, _, _ = three
    for d in (laptop, desktop):
        d.sync.switch("history", True)
        d.sync.switch("recordings", True)
    laptop.say("The zeppelin leaves at nine")
    n = laptop.store.new_note("meeting")
    laptop.store.add_part(n, 1000, 0, "x", "Tune the balalaika first")
    laptop.store.set_note(n, title="Orchestra", seconds=60, written="### Order\n\nXylophone")
    with laptop.store.db:
        laptop.store.db.execute("UPDATE history SET ts=ts-864000")
        laptop.store.db.execute("UPDATE notes SET started=started-864000")
    settle(laptop, desktop)
    m = Memory(desktop.folder / "sotto.db")
    assert m.find("zeppelin").moments and m.find("balalaika").moments
    desktop.store.prune(5)

    def held(d) -> list:
        files = b"".join(f.read_bytes().lower() for f in d.folder.glob("sotto.db*"))
        return [w for w in (b"zeppelin", b"balalaika", b"xylophone", b"orchestra") if w in files]
    assert held(desktop) == [] and len(held(laptop)) == 4 and not m.db.execute("SELECT 1 FROM moments").fetchone()
    m.close()


def test_who_said_what_travels_along_and_an_older_sotto_leaves_it_alone(three):
    laptop, desktop, phone, _ = three
    for d in three[:3]:
        d.sync.switch("recordings", True)
    phone.sync.items.kinds -= {"speakers"}  # an older one, that doesn't know them
    n = laptop.store.new_note("meeting")
    for i, (who, words) in enumerate((("s1", "Can you send the budget to everybody by Thursday?"), ("s2", "Yes, I will do that first thing in the morning."), ("you", "Thanks."))):
        laptop.store.add_part(n, i * 1000, i * 9.0, words, words, who=who)
    laptop.store.set_note(n, written="**To do**\n\n- [ ] Speaker 2: send the budget")
    laptop.sync.items.kept.busy = lambda: {n}
    settle(laptop, desktop)
    assert not desktop.store.notes() and not desktop.store._all("SELECT * FROM speakers"), "nothing goes out while it records"
    laptop.sync.items.kept.busy = lambda: set()
    settle(laptop, desktop, phone)

    def names(d) -> list[str]:
        note = d.store.notes()[0]
        return [*(p["who"] for p in d.store.parts(note["id"])), note["written"].splitlines()[-1]]
    assert names(desktop) == ["Speaker 1", "Speaker 2", "You", "- [ ] Speaker 2: send the budget"] and names(phone)[:3] == ["", "", ""]
    laptop.store.name_speaker(n, "s2", "Priya")
    desktop.store.name_speaker(desktop.store.notes()[0]["id"], "s1", "Dana")
    phone.store.set_note(phone.store.notes()[0]["id"], title="Budget")
    settle(laptop, desktop, phone)
    assert names(laptop) == names(desktop) == ["Dana", "Priya", "You", "- [ ] Priya: send the budget"] and laptop.store.notes()[0]["name"] == "Budget"
    phone.again()  # it was updated
    settle(phone, laptop, desktop)
    assert names(phone) == names(laptop) and same(laptop, desktop, phone)
    phone.store.delete_note(phone.store.notes()[0]["id"])
    settle(phone, laptop, desktop)
    assert not any(d.store.notes() or d.store._all("SELECT * FROM speakers") for d in (laptop, desktop, phone)) and same(laptop, desktop, phone)


def test_names_can_arrive_before_their_recording(tmp_path):
    from sotto.items import Styles
    from sotto.kept import Kept
    d = Device(tmp_path, "Phone")
    kept = Kept(d.store.db, Styles(d.config))
    kept.write("speakers", None, {"started": 1.7e9, "voices": [[0, "s1"], [1, "s2"]], "names": {"s2": "Priya"}, "device": "x"})
    said = [[0, 0.0, "", "Can you send the budget to everybody by Thursday?", 0], [1, 9.0, "", "Yes, I will do that first thing in the morning.", 0]]
    kept.write("note", None, {"started": 1.7e9, "title": "", "seconds": 20, "kind": "meeting", "written": "", "private": 0, "parts": said, "slides": [], "device": "x"})
    assert [p["who"] for p in d.store.parts(d.store.notes()[0]["id"])] == ["Speaker 1", "Priya"]


def learned(d: Device, *habits, gone=()) -> None:
    """A night on one device."""
    from sotto.habits import Habit
    there = {(h.said, h.typed) for h in d.store.habits().all}
    habits = [Habit(said, typed, tuple(kinds.split()), fixed) for said, typed, kinds, fixed in habits]
    d.store.add_night([h for h in habits if (h.said, h.typed) not in there], [h for h in habits if (h.said, h.typed) in there], [h for h in d.store.habits().all if h.said in gone], 9, 9, 1, 0)


def writes(d: Device) -> dict:
    return {h.said: (h.typed, " ".join(h.kinds), h.fixed) for h in d.store.habits().all}


def test_how_someone_likes_things_written_goes_everywhere(three):
    laptop, desktop, phone, _ = three
    phone.sync.items.kinds -= {"habit", "unwanted"}  # an older one, that doesn't know them
    learned(laptop, ("blood pressure", "BP", "other", 4), ("number <1>", "#<1>", "work", 2))
    settle(laptop, desktop, phone)
    assert desktop.store.habits().apply("Blood pressure of number 7", "other") == "BP of number 7" and desktop.store.habits().apply("Look at number 7", "work") == "Look at #7"
    assert not phone.store.habits().all and not phone.notices and phone.sync.items.marks() == laptop.sync.items.marks()
    phone.again()  # it was updated
    settle(phone)
    assert writes(phone) == writes(laptop) == writes(desktop) and same(laptop, desktop, phone)

    # Both go over their own corrections, without having heard of each other: every kind of text counts, and what each of them found stays.
    learned(laptop, ("blood pressure", "BP", "other work", 6))
    learned(desktop, ("blood pressure", "BP", "email other", 5), ("milligrams", "mg", "other", 3))
    settle(laptop, desktop, phone)
    assert writes(laptop) == {"blood pressure": ("BP", "email other work", 6), "milligrams": ("mg", "other", 3), "number <1>": ("#<1>", "work", 2)} and same(laptop, desktop, phone)
    assert writes(laptop) == writes(desktop) == writes(phone)


def test_a_habit_deleted_once_is_gone_for_good(three):
    laptop, desktop, phone, _ = three
    learned(laptop, ("patient", "pt", "other", 5), ("milligrams", "mg", "other", 3))
    settle(laptop, desktop, phone)
    phone.store.delete_habit("patient", "pt")
    learned(laptop, ("patient", "pt", "other work", 9))  # the same night, on a computer that hasn't heard of it
    settle(laptop, desktop, phone)
    settle(phone, desktop, laptop)
    assert writes(laptop) == writes(desktop) == writes(phone) == {"milligrams": ("mg", "other", 3)} and ("patient", "pt") in desktop.store.unwanted()
    learned(desktop, ("patient", "pt", "other", 9))
    assert writes(desktop) == {"milligrams": ("mg", "other", 3)}
    # A night that is undone is undone for all, and what it had dropped comes back.
    learned(desktop, ("heart rate", "HR", "other", 2), gone=("milligrams",))
    settle(desktop, laptop, phone)
    assert writes(phone) == {"heart rate": ("HR", "other", 2)}
    desktop.store.undo_night()
    settle(desktop, laptop, phone)
    assert writes(phone) == writes(laptop) == {"milligrams": ("mg", "other", 3)} and ("heart rate", "HR") in laptop.store.unwanted() and same(laptop, desktop, phone)
    laptop.store.forget_learned()
    settle(laptop, desktop, phone)
    assert not writes(phone) and not phone.store.unwanted() and same(laptop, desktop, phone)


def test_a_broken_habit_from_elsewhere_changes_nothing(three):
    laptop, desktop, phone, _ = three
    for said, typed in (("number <1>", "#<2>"), ("", "x"), ("a", "b")):
        laptop.store.db.execute("INSERT INTO habits(said, typed, kinds, fixed) VALUES(?, ?, ?, 3)", (said, typed, '["work"]'))
    laptop.store.db.commit()
    settle(laptop, desktop, phone)
    assert desktop.store.habits().apply("number 7 has a dent", "work") == "number 7 has b dent"
