"""The phone's sync with the desktop app and the server of this repository, both as they are.

The phone is core/src/test/kotlin/sotto/core/sync/Puppet.kt: the same store and the same sync as in the app, without Android. What only Android can
do (keys in its keystore, the pages, the camera) is tested on an emulator, see DevicesTest and tools/phone.sh.

    ./gradlew :core:puppet && uv run pytest tools/sync_test.py

SOTTO_DESKTOP is another copy of the desktop app, when this one doesn't sync yet. SOTTO_SEEDS says how many random stories to play."""
from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ANDROID = Path(__file__).parents[1]
DESKTOP = Path(os.environ.get("SOTTO_DESKTOP") or ANDROID.parent)
if not (DESKTOP / "sotto/items.py").exists() or "def lacks" not in (DESKTOP / "sotto/items.py").read_text(encoding="utf-8"):
    pytest.skip("this copy of the desktop app doesn't speak the protocol yet: set SOTTO_DESKTOP", allow_module_level=True)
sys.path[:0] = [str(DESKTOP), str(DESKTOP / "tests"), str(DESKTOP / "server")]

from sotto import items, sealed, sync  # noqa: E402
from sotto.sealed import b64, unb64  # noqa: E402
from sotto.sync import LetIn, Trouble  # noqa: E402
from syncing import Device, RealServer  # noqa: E402
from syncing import let_in as let_desktop_in  # noqa: E402
from test_sync_hostile import Meddler  # noqa: E402


class Phone:
    """Can be asked the same things as the desktop's Device."""

    def __init__(self, folder: Path, name: str, **pace):
        self.name, self.folder, self.lock = name, folder / name, threading.Lock()
        command = (ANDROID / "core/build/puppet.txt").read_text().splitlines()
        self.proc = subprocess.Popen([*command, str(self.folder), name], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
        if pace:
            self("pace", **pace)

    def __call__(self, do: str, **more):
        with self.lock:
            self.proc.stdin.write(json.dumps({"do": do, **more}, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
        got = json.loads(line) if line else {"broken": "the phone is gone"}
        if "trouble" in got:
            raise Trouble(got["trouble"], got["why"])
        assert "broken" not in got, got["broken"]
        return got["ok"]

    def close(self) -> None:
        self.proc.stdin.close()
        self.proc.wait(10)

    def round(self) -> None:
        self("round")

    def again(self) -> None:
        self("restart")

    def say(self, words: str) -> None:
        self("say", text=words)

    def words(self) -> dict:
        return {w["word"]: w["sounds"] for w in self("words")}

    def snippets(self) -> dict:
        return self("snippets")

    def said(self) -> list[str]:
        return [h["text"] for h in self("history") if h["text"]]

    def notices(self) -> list[str]:
        return self("notices")


def marks(d) -> dict:
    return {unb64(k) if not isinstance(d, Phone) else bytes.fromhex(k): (v[0], v[1] if isinstance(v[1], bytes) else bytes.fromhex(v[1])) for k, v in (d("marks") if isinstance(d, Phone) else {b64(k): v for k, v in d.sync.items.marks().items()}).items()}


def styles(d) -> dict:
    if isinstance(d, Phone):
        return {k: tuple(v) for k, v in d("styles").items()}
    read = d.sync.items.kept.styles
    return {n: (read.read(n)["style"], read.read(n)["note"]) for n in read.names() if not read.plain(n)}


def confusions(d) -> list:
    return d("confusions") if isinstance(d, Phone) else [[r["heard"], r["typed"], r["n"]] for r in d.store.db.execute("SELECT * FROM confusions ORDER BY heard, typed")]


def notes(d) -> list:
    if isinstance(d, Phone):
        return [(n["started"], n["title"], n["written"], n["private"], n["parts"]) for n in d("notes")]
    raw = {n["id"]: n for n in d.store._all("SELECT * FROM notes")}
    return sorted((n["started"], n["title"], n["written"], n["private"], [p["text"] for p in d.store._all("SELECT text FROM parts WHERE note=? ORDER BY n", i)]) for i, n in raw.items())


def everything(d) -> tuple:
    uses = {w["word"]: (w["source"], w["uses"]) for w in (d("words") if isinstance(d, Phone) else d.store.words())}
    return {w: sorted(s.split(", ")) for w, s in d.words().items()}, uses, d.snippets(), sorted(d.said()), styles(d), confusions(d), notes(d)


def same(*devices) -> bool:
    first = everything(devices[0]), marks(devices[0])
    for d in devices[1:]:
        assert (everything(d), marks(d)) == first
    return True


def settle(*devices) -> None:
    for _ in range(3):
        for d in devices:
            d.round()


def join(there: Device, phone: Phone, by_link: bool = True) -> str:
    """The desktop shows a code, and the phone reads it. Both say yes."""
    host = LetIn(there.sync, by_link)
    phone("come_in", link=host.link) if by_link else phone("come_in", address=there.sync.server.address, room=host.code.lower())
    for _ in range(4):
        host.look()
        stage, number = phone("look")
    assert (host.stage, stage) == ("check", "check") and number == host.number and len(number) == 6
    host.yes()
    phone("yes")
    for _ in range(5):
        stage, _ = phone("look")
        if host.stage != "done":
            host.look()
    assert (host.stage, stage) == ("done", "done")
    return number


@pytest.fixture
def server(tmp_path):
    s = RealServer(tmp_path / "server")
    yield s
    s.stop()


@pytest.fixture
def make(tmp_path):
    made = []

    def phone(name: str = "Pixel", **pace) -> Phone:
        made.append(Phone(tmp_path, name, **pace))
        return made[-1]
    yield phone
    for p in made:
        p.close()


@pytest.fixture
def two(tmp_path, server, make):
    """A laptop, and a phone that has joined it."""
    laptop, phone = Device(tmp_path, "Laptop"), make()
    laptop.sync.set_up(server.url, server.invite(), "Laptop")
    join(laptop, phone)
    settle(laptop, phone)
    return laptop, phone


def with_history(laptop, *phones) -> None:
    laptop.sync.switch("history", True)
    for p in phones:
        p("switch", group="history", on=True)


# --- joining -----------------------------------------------------------------------------------------------------
def test_joining(two, tmp_path, server, make):
    laptop, phone = two
    assert [d["name"] for d in laptop.sync.devices()] == ["Laptop", "Pixel"] == [d["name"] for d in phone("devices")]
    assert [d["here"] for d in phone("devices")] == [False, True] and not phone.notices()
    typed = make("Tablet")
    join(laptop, typed, by_link=False)
    settle(laptop, phone, typed)
    assert same(laptop, phone, typed) and [d["name"] for d in phone("devices")] == ["Laptop", "Pixel", "Tablet"]
    assert any("Another device was let in" in n for n in phone.notices())
    third = Device(tmp_path, "Desktop")
    let_desktop_in(laptop, third)
    settle(laptop, third, phone)
    assert [d["name"] for d in phone("devices")][-1] == "Desktop"


def test_what_was_on_the_phone_before_is_added(tmp_path, server, make):
    laptop, phone = Device(tmp_path, "Laptop"), make()
    laptop.sync.set_up(server.url, server.invite(), "Laptop")
    laptop.store.add_word("Qwen", "quen")
    laptop.store.add_snippet("sig", "Best,\nMe")
    laptop.config.update({"styles": {**laptop.config["styles"], "email": "casual"}, "style_notes": {"email": "Never say kind regards"}})
    phone("add_word", word="Qwen", sounds="kwen")
    phone("add_word", word="Priyanka", sounds="")
    phone("add_snippet", trigger="sig", text="Cheers")
    phone("set_style", category="chat", style="very_casual")
    join(laptop, phone)
    settle(phone, laptop)
    assert same(laptop, phone) and sorted(laptop.words()["Qwen"].split(", ")) == ["kwen", "quen"]
    assert laptop.snippets() == {"sig": "Best,\nMe", "sig (Pixel)": "Cheers"}
    assert laptop.config["styles"]["chat"] == "very_casual" and styles(phone)["email"] == ("casual", "Never say kind regards")


def test_joining_goes_wrong(two, tmp_path, server, make):
    laptop, _ = two
    phone = make("Other")
    for wrong, says in (("https://example.com", "isn't a link"), ("sotto:setup?server=https%3A%2F%2Fx.com&invite=A", "computer"), ("sotto:join?server=https%3A%2F%2Fx.com", "missing"),
                        ("sotto:join?server=http%3A%2F%2Fx.com&room=ABCD2345", "https"), (f"sotto:join?server={server.url}&room=ZZZZZZZZ", "isn't valid any more"), ("sotto:join?server=http%3A%2F%2F127.0.0.1%3A9&room=ABCD2345", "Can't reach")):
        with pytest.raises(Trouble, match=says):
            phone("come_in", link=wrong)
    # The other side says no.
    host = LetIn(laptop.sync)
    phone("come_in", link=host.link)
    host.look()
    phone("look")
    host.no()
    with pytest.raises(Trouble, match="Stopped on the other device"):
        phone("look")
    # Here somebody says no.
    host = LetIn(laptop.sync)
    phone("come_in", link=host.link)
    host.look()
    phone("look")
    phone("no")
    with pytest.raises(Trouble, match="Stopped"):
        host.look()
    # Nothing happens until both have said yes.
    host = LetIn(laptop.sync)
    phone("come_in", link=host.link)
    for _ in range(4):
        host.look()
        assert phone("look")[0] != "finishing"
    phone("yes")
    phone("look")
    for _ in range(3):
        host.look()
    assert host.stage == "check" and len(laptop.sync.devices()) == 2 and not phone("on")


def test_someone_in_between(two, make):
    """A server that takes the laptop's place, with another key than the one from the link."""
    laptop, _ = two
    evil = sealed.new_keys().box_secret
    fake = sealed.sodium.crypto_scalarmult_base(evil)
    phone = make("Other")
    host = LetIn(laptop.sync)
    phone("come_in", link=host.link)
    commit = host._notes()["commit"]
    host._say("there", fake)
    stage, number = phone("look")
    new = host._notes()["new"]
    assert sealed.commitment(new) == commit and stage == "check"
    between = sealed.joining(evil, host.room, fake, new)  # it doesn't know the link's key
    assert between.number != number
    phone("yes")
    phone("look")
    host._say("welcome", between.lock(False, {"account": b64(bytes(16)), "page": 1, "page_hash": b64(bytes(32))}))
    with pytest.raises(Trouble, match="in between"):
        phone("look")
    assert not phone("on")


# --- words, snippets and styles --------------------------------------------------------------------------------------
def test_words_snippets_styles_and_what_was_learned(two):
    laptop, phone = two
    laptop.store.add_word("Qwen", "quen")
    laptop.store.learn_correction("ask cloud code about it", "ask Claude Code about it")
    phone("add_snippet", trigger="my calendar link", text="https://cal.example.com/sam")
    phone("set_style", category="email", style="casual")
    laptop.config.update({"notes_style": "Short sentences"})
    settle(laptop, phone)
    assert same(laptop, phone) and phone.words() == {"Qwen": "quen", "Claude Code": ""} and laptop.snippets() == {"my calendar link": "https://cal.example.com/sam"}
    assert phone("fix", text="tell cloud code that quen is slow") == "tell Claude Code that Qwen is slow", "it corrects on the phone what was learned on the laptop"
    assert laptop.config["styles"]["email"] == "casual" and styles(phone)["notes"] == ("", "Short sentences")
    phone("set_style", category="email", style="formal")
    phone("add_snippet", trigger="my calendar link", text="https://cal.example.com/new")
    phone("delete_word", word="Qwen")
    settle(phone, laptop)
    assert same(laptop, phone) and laptop.config["styles"]["email"] == "formal" and laptop.snippets() == {"my calendar link": "https://cal.example.com/new"} and "Qwen" not in laptop.words()
    for _ in range(4):
        laptop.store.learn_use("Qwen again")
    assert "Qwen" not in laptop.words(), "what was deleted on the phone isn't learned again on the laptop"
    assert not phone.notices() + laptop.notices[1:]


def test_offline_changes_on_both_sides(two, tmp_path):
    laptop, phone = two
    laptop.store.add_word("Qwen", "quen")
    laptop.store.add_snippet("sig", "Best,\nMe")
    laptop.config.update({"style_notes": {"chat": "No emoji"}})
    settle(laptop, phone)
    # nobody talks to the server for a while
    laptop.store.add_word("Qwen", "quen, kwen")
    phone("add_word", word="Qwen", sounds="quen, queen")
    phone("add_word", word="Priyanka", sounds="")
    laptop.store.add_word("Priyanka", "pre anchor")  # the same new word on both
    laptop.store.add_snippet("sig", "Cheers,\nMe")
    phone("add_snippet", trigger="sig", text="Regards,\nMe")
    phone("set_style", category="chat", style="formal")
    laptop.config.update({"style_notes": {"chat": "No emoji at all"}})
    settle(laptop, phone)
    assert same(laptop, phone)
    assert sorted(laptop.words()["Qwen"].split(", ")) == ["kwen", "queen", "quen"] and phone.words()["Priyanka"] == "pre anchor"
    assert phone.snippets() == {"sig": "Cheers,\nMe", "sig (Pixel)": "Regards,\nMe"}, "the first one keeps its place, the other is kept beside it"
    assert styles(phone)["chat"] == ("formal", "No emoji at all") and any("Both are kept" in n for n in phone.notices())


def test_deleted_here_and_changed_there(two):
    laptop, phone = two
    for w in ("Qwen", "Ghostty"):
        laptop.store.add_word(w)
    laptop.store.add_snippet("sig", "Best")
    settle(laptop, phone)
    phone("delete_word", word="Qwen")
    phone("delete_snippet", trigger="sig")
    laptop.store.learn_use("Qwen is slow")  # only counted there: still deleted
    laptop.store.add_snippet("sig", "All the best")  # changed by hand: stays
    settle(phone, laptop)
    assert same(laptop, phone) and set(phone.words()) == {"Ghostty"} and phone.snippets() == {"sig": "All the best"}


@pytest.mark.parametrize("phone_first", [True, False])
def test_counts_add_up_and_can_wait(two, phone_first):
    laptop, phone = two
    laptop.store.add_word("Kubernetes")
    settle(laptop, phone)
    for _ in range(2):
        laptop.store.learn_use("The Kubernetes cluster is slow")
        phone("learn_use", text="The Kubernetes cluster is slow")
    phone("sql", sql="INSERT OR REPLACE INTO sync_meta VALUES('counts_at', strftime('%s','now'))")
    before = marks(laptop)
    assert not phone("waiting")
    phone.round()
    assert marks(phone) == before, "only counts changed: that can wait"
    phone("sql", sql="DELETE FROM sync_meta WHERE key='counts_at'")
    settle(*((phone, laptop, phone) if phone_first else (laptop, phone, laptop)))
    assert [w["uses"] for w in phone("words")] == [4] == [w["uses"] for w in laptop.store.words()]


# --- history and recordings ----------------------------------------------------------------------------------------------
def test_history_only_when_switched_on(two):
    laptop, phone = two
    laptop.say("Look at the parser", "/home/sam/code/importer")
    phone.say("Buy milk")
    phone("fail")
    settle(laptop, phone)
    assert phone.said() == ["Buy milk"] and laptop.said() == ["Look at the parser"]
    with_history(laptop, phone)
    settle(laptop, phone)
    assert sorted(phone.said()) == sorted(laptop.said()) == ["Buy milk", "Look at the parser"]
    assert {h["text"]: h["from"] for h in phone("history") if h["text"]} == {"Buy milk": "", "Look at the parser": "Laptop"}
    assert {h["text"]: h["from"] for h in laptop.store.history()} == {"Buy milk": "Pixel", "Look at the parser": ""}
    assert phone("totals") == 2, "counts belong to the device where you spoke"
    assert len([h for h in phone("history") if h["failed"]]) == 1, "and what couldn't be heard stays where it is"
    row = next(h for h in laptop.store._all("SELECT * FROM history") if h["text"] == "Buy milk")
    assert row["app"] == "org.example.notes" and row["words"] == 2 and row["speech_s"] == 3.0 and row["raw"] == "buy milk"
    phone("edit_history", id=next(h["id"] for h in phone("history") if h["text"] == "Look at the parser"), text="Look at the lexer")
    laptop.store.delete_history(row["id"])
    settle(phone, laptop)
    assert phone.said() == laptop.said() == ["Look at the lexer"] and same(laptop, phone)
    phone("switch", group="history", on=False)
    laptop.say("Not for the phone")
    phone("delete_history", id=None)
    settle(laptop, phone)
    assert laptop.said() == ["Not for the phone", "Look at the lexer"] and phone.said() == [], "it doesn't sync there, so deleting there is only for there"
    phone("switch", group="history", on=True)
    settle(phone, laptop)
    assert phone.said() == ["Not for the phone", "Look at the lexer"]


def test_deleting_on_the_phone_and_keeping_for_a_week(two):
    laptop, phone = two
    with_history(laptop, phone)
    laptop.say("From the laptop")
    phone.say("From the phone")
    settle(laptop, phone)
    for d in (laptop, phone):
        phone("older", seconds=10 * 86400.0) if d is phone else laptop.store.db.execute("UPDATE history SET ts=ts-10*86400")
    laptop.store.db.commit()
    settle(laptop, phone)
    phone("prune", days=7)
    settle(phone, laptop, phone)
    assert phone.said() == [] and laptop.said() == ["From the laptop"], "the phone's own goes everywhere, the laptop's only from the phone"
    laptop.say("Something new")
    settle(laptop, phone)
    phone("delete_history", id=phone("history")[0]["id"])
    settle(phone, laptop)
    assert laptop.said() == ["From the laptop"], "and what the user deletes goes everywhere"


def test_the_same_dictation_corrected_on_both(two):
    laptop, phone = two
    with_history(laptop, phone)
    laptop.say("Ask Priyanka about it")
    settle(laptop, phone)
    laptop.store.edit_history(laptop.store.history()[0]["id"], "Ask Priyanka about the parser")
    phone("edit_history", id=phone("history")[0]["id"], text="Ask Priyanka about lunch")
    settle(laptop, phone)
    assert same(laptop, phone) and sorted(phone.said()) == ["Ask Priyanka about lunch", "Ask Priyanka about the parser"]


def test_recordings_to_read(two):
    laptop, phone = two
    n = laptop.store.new_note("meeting")
    for i, (who, words) in enumerate((("s1", "Can you send the budget to everybody by Thursday?"), ("s2", "Yes, I will do that first thing in the morning."), ("you", "Thanks."))):
        laptop.store.add_part(n, i * 1000, i * 9.0, words, words, 1.7e9 + i, who=who)
    laptop.store.set_note(n, title="Budget", seconds=60, written="**To do**\n\n- [ ] Speaker 2: send the budget", private=1)
    settle(laptop, phone)
    assert notes(phone) == []
    laptop.sync.switch("recordings", True)
    phone("switch", group="recordings", on=True)
    settle(laptop, phone)
    assert same(laptop, phone) and phone("notes")[0]["private"] == 1 and len(phone("notes")[0]["parts"]) == 3
    laptop.store.name_speaker(n, "s2", "Priya")
    laptop.store.set_note(n, private=0)
    settle(laptop, phone)
    assert phone("notes")[0]["names"] == {"s2": "Priya"} and phone("notes")[0]["private"] == 0
    long = laptop.store.new_note()  # an evening of talking: more than fits into a window of Android's database
    for i in range(1500):
        laptop.store.add_part(long, i, i * 30.0, "", f"{i} " + "word " * 200)
    settle(laptop, phone)
    assert same(laptop, phone)
    laptop.store.delete_note(n)
    settle(laptop, phone)
    assert same(laptop, phone) and len(phone("notes")) == 1


def test_a_lot_at_once(two):
    laptop, phone = two
    with_history(laptop, phone)
    with laptop.store.db as db:
        db.executemany("INSERT INTO history(ts,raw,text,words,speech_s,latency_ms) VALUES(?,?,?,3,2,500)", [(1e9 + n + 0.123456, f"raw {n}", f"Said {n}") for n in range(3000)])
    phone("bring", text="heard,typed\n" + "\n".join(f"name {n},Name{n}" for n in range(400)))
    settle(laptop, phone)
    assert marks(laptop) == marks(phone) and len(marks(phone)) > 3400 and len(laptop.words()) == 400


# --- leaving, and being removed ----------------------------------------------------------------------------------------------
def mix(laptop, phone) -> None:
    with_history(laptop, phone)
    laptop.sync.switch("recordings", True)
    phone("switch", group="recordings", on=True)
    laptop.store.add_word("Laptopword")
    laptop.store.add_snippet("theirs", "Laptop")
    laptop.store.add_snippet("changed", "Laptop")
    laptop.config.update({"styles": {**laptop.config["styles"], "work": "formal"}})
    laptop.say("Said on the laptop")
    n = laptop.store.new_note()
    laptop.store.add_part(n, 0, 0, "", "Recorded on the laptop")
    phone("add_word", word="Phoneword", sounds="")
    phone("add_snippet", trigger="mine", text="Phone")
    phone("set_style", category="chat", style="formal")
    phone.say("Said on the phone")
    settle(laptop, phone)
    phone("add_snippet", trigger="changed", text="By me")
    settle(phone, laptop)
    assert same(laptop, phone)


def test_leaving_keeps_ones_own(two, make):
    laptop, phone = two
    mix(laptop, phone)
    phone("leave")
    assert not phone("on") and phone("keys") is None and phone("tables") == []
    assert set(phone.words()) == {"Phoneword"} and phone.snippets() == {"mine": "Phone", "changed": "By me"} and phone.said() == ["Said on the phone"] and notes(phone) == []
    assert set(styles(phone)) == {"chat"}
    laptop.round()
    assert [d["name"] for d in laptop.sync.devices()] == ["Laptop"] and max(laptop.sync.keys) == 2 and set(laptop.words()) == {"Laptopword", "Phoneword"}
    # And back, as a new device: nothing is there twice, and its own is still its own.
    join(laptop, phone)
    phone("switch", group="history", on=True)
    settle(phone, laptop)
    assert sorted(phone.said()) == sorted(laptop.said()) == ["Said on the laptop", "Said on the phone"] and phone.words() == laptop.words() and phone.snippets() == laptop.snippets()
    assert {h["text"]: h["from"] for h in phone("history")} == {"Said on the phone": "", "Said on the laptop": "Laptop"}


def test_leaving_without_the_server(two, server):
    laptop, phone = two
    mix(laptop, phone)
    server.stop()
    with pytest.raises(Trouble, match="Can't reach"):
        phone("leave")
    assert not phone("on") and phone("keys") is None and set(phone.words()) == {"Phoneword"}
    server.start()


def test_being_removed(two):
    laptop, phone = two
    mix(laptop, phone)
    before = phone("keys")
    laptop.sync.remove(phone("id"))
    laptop.store.add_word("After")
    laptop.round()
    phone("add_word", word="Unsent", sounds="")
    with pytest.raises(Trouble, match="removed") as e:
        phone.round()
    assert e.value.why == "removed" and "After" not in phone.words()
    assert set(phone.words()) == {"Laptopword", "Phoneword", "Unsent"} and phone("on"), "that was only the server's word, so nothing is deleted yet"
    phone("forget")
    assert phone("keys") is None and set(phone.words()) == {"Phoneword", "Unsent"} and phone.said() == ["Said on the phone"]
    assert before  # it had some


def test_being_removed_and_keeping_everything(two):
    laptop, phone = two
    mix(laptop, phone)
    had = everything(phone)
    laptop.sync.remove(phone("id"))
    with pytest.raises(Trouble, match="removed"):
        phone.round()
    phone("forget", keep=True)
    assert everything(phone) == had and phone("keys") is None and phone("tables") == [] and not phone("on")
    join(laptop, phone)
    for g in ("history", "recordings"):
        phone("switch", group=g, on=True)
    settle(phone, laptop)
    assert everything(phone) == everything(laptop) and laptop.said() == ["Said on the phone", "Said on the laptop"], "and nothing is there twice when it comes back"


def test_removed_by_one_of_ones_own_devices(meddled):
    """The phone hears of it from a page that the laptop has signed, and not only from the server."""
    laptop, phone, m = meddled
    s = laptop.sync
    keys = {**s.keys, max(s.keys) + 1: bytes(range(32))}
    page = sealed.write_page(s.me, s.page, s.account, keys, {s.me.sign: s.me.box}, {w: (v["kind"], v["box"]) for w, v in s.page.ways.items()}, 0, b"")

    def add(who, method, path, answer):
        if path == "/v1/pages":
            answer["pages"] = [page.wire()]
        if path == "/v1/items" and method == "GET":
            answer["page"] = page.n
    m.meddle = add
    with pytest.raises(Trouble) as e:
        phone.round()
    assert e.value.why == "signed out"


def test_the_phone_removes_another(two, make):
    laptop, phone = two
    tablet = make("Tablet")
    join(laptop, tablet)
    settle(laptop, phone, tablet)
    phone("remove", device=tablet("id"))
    settle(laptop, phone)
    assert [d["name"] for d in laptop.sync.devices()] == ["Laptop", "Pixel"] and phone("page")["epoch"] == 2
    with pytest.raises(Trouble, match="removed"):
        tablet.round()
    laptop.store.add_word("After")
    settle(laptop, phone)
    assert same(laptop, phone)


# --- the server ------------------------------------------------------------------------------------------------------------------
def test_without_a_server(two, server):
    laptop, phone = two
    server.stop()
    phone("add_word", word="Offline", sounds="")
    with pytest.raises(Trouble, match="Can't reach") as e:
        phone.round()
    assert e.value.why == "offline"
    phone.again()
    server.start()
    phone.round()
    laptop.round()
    assert laptop.words() == {"Offline": ""}


def test_restored_from_an_old_copy(two, server, tmp_path, make):
    """From before a third device was removed, and before much else."""
    laptop, phone = two
    thief = make("Thief")
    join(laptop, thief)
    laptop.store.add_snippet("sig", "Best")
    with_history(laptop, phone)
    settle(laptop, phone, thief)
    server.run("backup", str(tmp_path / "backup.db"))
    phone("remove", device=thief("id"))
    phone("add_word", word="After", sounds="")
    phone.say("Said after the backup")
    phone("delete_snippet", trigger="sig")
    settle(phone, laptop)
    server.stop()
    server.run("restore", str(tmp_path / "backup.db"))
    server.start()
    thief.round()
    assert "After" not in thief.words()
    phone.notices()
    phone.round()
    told = phone.notices()
    assert any("older list of your devices" in n for n in told) and any("putting back" in n for n in told)
    with pytest.raises(Trouble, match="removed"):
        thief.round()
    settle(laptop, phone)
    assert same(laptop, phone) and "After" in laptop.words() and phone.snippets() == {} and laptop.said() == ["Said after the backup"]


def test_two_lists_of_devices_after_a_restored_copy(two, server, tmp_path, make):
    """The phone removed somebody, a backup from before was restored, and the laptop let somebody in before the phone was back."""
    laptop, phone = two
    old, tablet = make("Old"), make("Tablet")
    join(laptop, old)
    settle(laptop, phone, old)
    server.run("backup", str(tmp_path / "backup.db"))
    phone("remove", device=old("id"))
    phone("add_snippet", trigger="address", text="New Street 2")
    phone.round()
    server.stop()
    server.run("restore", str(tmp_path / "backup.db"))
    server.start()
    join(laptop, tablet)
    phone.round()
    settle(laptop, tablet, phone)
    settle(laptop, tablet, phone)
    assert {d["name"] for d in phone("devices")} == {"Laptop", "Pixel", "Tablet"} and phone("page")["hash"] == b64(laptop.sync.page.hash) == tablet("page")["hash"]
    assert same(laptop, phone, tablet) and laptop.snippets() == {"address": "New Street 2"}
    with pytest.raises(Trouble, match="removed"):
        old.round()


def test_a_server_that_holds_back_a_removal(two, server, make):
    """The phone goes on with the old key for a while, because it wasn't told that somebody had been removed. What it sealed with that has to be sealed again."""
    import sqlite3
    laptop, phone = two
    other = make("Other")
    join(laptop, other)
    settle(laptop, phone, other)
    n = laptop.sync.page.n
    laptop.sync.remove(other("id"))

    def says(page: int, epoch: int) -> None:
        with sqlite3.connect(server.folder / "sync.db", timeout=15) as db:
            db.execute("UPDATE accounts SET n=?, epoch=?", (page, epoch))
        db.close()
    says(n, 1)
    phone("add_snippet", trigger="address", text="New Street 2")
    phone("add_word", word="Priyanka", sounds="")
    phone.round()
    assert phone("page")["epoch"] == 1
    says(n + 1, 2)
    settle(laptop, phone)
    settle(laptop, phone)
    assert same(laptop, phone) and laptop.snippets() == {"address": "New Street 2"} and phone("page")["epoch"] == 2


def test_a_removed_device_and_the_server_together(two, server, make):
    """The thief has the old key, and the server does what the thief wants: an invented snippet, and somebody's word deleted."""
    import sqlite3
    laptop, phone = two
    thief = make("Thief")
    join(laptop, thief)
    laptop.store.add_word("Qwen", "quen")
    settle(laptop, phone, thief)
    key, account = laptop.sync.keys[1], laptop.sync.account
    phone("remove", device=thief("id"))
    settle(phone, laptop)
    before = everything(phone)
    db = sqlite3.connect(server.folder / "sync.db", timeout=15)
    fake, seen = bytes(range(16)), {thief("id")[:8]: 9}
    known, version = db.execute("SELECT id, version FROM items WHERE epoch=1 ORDER BY seq DESC LIMIT 1").fetchone()
    a = db.execute("SELECT seq FROM accounts").fetchone()[0]
    db.execute("INSERT INTO items VALUES(?,?,?,?,?,?)", (account, fake, 1, 1, a + 1, sealed.seal(key, account, fake, 1, 1, {"kind": "snippet", "data": {"trigger": "my bank", "text": "the thief's bank"}, "seen": seen})))
    db.execute("UPDATE items SET version=?, seq=?, envelope=? WHERE id=?", (version + 1, a + 2, sealed.seal(key, account, known, version + 1, 1, {"kind": "word", "gone": True, "seen": seen}), known))
    db.execute("UPDATE accounts SET seq=?", (a + 2,))
    db.commit()
    db.close()
    phone.notices()
    phone.round()
    assert everything(phone) == before and any("not from your devices" in n for n in phone.notices())


def test_only_the_phone_was_awake(two, server, tmp_path, make):
    """The laptop removed somebody and wrote more. A backup from before that is restored, and the phone, which knows nothing of it, is the first one back."""
    laptop, phone = two
    other = make("Other")
    join(laptop, other)
    with_history(laptop, phone)
    settle(laptop, phone, other)
    server.run("backup", str(tmp_path / "backup.db"))
    laptop.sync.remove(other("id"))
    laptop.say("After the phone was stolen")
    laptop.round()
    server.stop()
    server.run("restore", str(tmp_path / "backup.db"))
    server.start()
    phone("add_snippet", trigger="address", text="New Street 2")
    phone.say("The first one to be back")
    phone.round()
    settle(laptop, phone)
    settle(laptop, phone)
    assert same(laptop, phone) and sorted(phone.said()) == ["After the phone was stolen", "The first one to be back"]
    phone.notices()
    phone.round()
    assert not phone.notices(), "and then it's quiet"


def test_a_removed_device_cannot_write_its_way_back(two, server, tmp_path, make):
    laptop, phone = two
    old = Device(tmp_path, "Old")
    let_desktop_in(laptop, old)
    settle(laptop, phone, old)
    server.run("backup", str(tmp_path / "backup.db"))
    phone("remove", device=old.sync.id)
    server.stop()
    server.run("restore", str(tmp_path / "backup.db"))
    server.start()
    join(old, make("Thief"))
    with pytest.raises(Trouble, match="set it up again") as e:
        phone.round()
    assert e.value.why == "forged" and old.sync.id not in phone("page")["devices"]


def test_one_bit_on_the_server(two, server, make):
    laptop, phone = two
    phone("pace", again=0)
    laptop.store.add_snippet("address", "Old Street 1")
    settle(laptop, phone)
    phone("add_snippet", trigger="address", text="New Street 2")
    phone.round()
    server.stop()
    import sqlite3
    db = sqlite3.connect(server.folder / "sync.db")
    for id_, envelope in db.execute("SELECT id, envelope FROM items WHERE version>1").fetchall():
        db.execute("UPDATE items SET envelope=? WHERE id=?", (envelope[:-1] + bytes([envelope[-1] ^ 1]), id_))
    db.commit()
    db.close()
    server.start()
    settle(laptop, phone, laptop, phone)
    assert laptop.snippets() == phone.snippets() == {"address": "New Street 2"} and any("damaged" in n for n in laptop.notices)
    # And the other way round: the phone meets something damaged.
    laptop.store.add_snippet("address", "Third Street 3")
    laptop.round()
    server.stop()
    db = sqlite3.connect(server.folder / "sync.db")
    db.execute("UPDATE items SET envelope=CAST(substr(envelope, 1, length(envelope)-1) || x'00' AS BLOB) WHERE seq=(SELECT max(seq) FROM items)")
    db.commit()
    db.close()
    server.start()
    phone.notices()
    phone.round()
    assert any("damaged" in n for n in phone.notices()) and phone.snippets() == {"address": "New Street 2"}
    laptop.sync._pull(everything=True)
    settle(laptop, phone, laptop, phone)
    assert laptop.snippets() == phone.snippets() == {"address": "Third Street 3"}


# --- a server that misbehaves, after tests/test_sync_hostile.py -------------------------------------------------------------------
@pytest.fixture
def meddled(tmp_path, server, make):
    m = Meddler(server.url)
    laptop, phone = Device(tmp_path, "Laptop"), make()
    laptop.sync.set_up(m.url, server.invite(), "Laptop")
    join(laptop, phone)
    for w in ("Qwen", "Ghostty", "Tailscale"):
        laptop.store.add_word(w, w.lower())
    laptop.store.add_snippet("sig", "Best,\nMe")
    settle(laptop, phone)
    assert not phone.notices()
    yield laptop, phone, m
    m.http.shutdown()
    m.http.server_close()


def handed_out(m: Meddler, change) -> None:
    m.meddle = lambda who, method, path, answer: change(answer) if (method, path) == ("GET", "/v1/items") else None


def test_old_versions_and_swapped_items(meddled):
    laptop, phone, m = meddled
    import copy
    old: dict = {}
    handed_out(m, lambda a: old.update({i["id"]: i for i in copy.deepcopy(a["items"])}))
    phone("sql", sql="UPDATE sync_meta SET value=0 WHERE key='cursor'")
    phone.round()
    laptop.store.add_word("Qwen", "quen, kwen")
    laptop.store.delete_word(next(w["id"] for w in laptop.store.words() if w["word"] == "Ghostty"))
    m.meddle = None
    settle(laptop, phone)
    now = everything(phone)
    handed_out(m, lambda a: a.update(items=[{**old.get(i["id"], i), "seq": i["seq"]} for i in a["items"]]))
    phone("sql", sql="UPDATE sync_meta SET value=0 WHERE key='cursor'")
    phone.round()
    assert everything(phone) == now and any("older state" in n for n in phone.notices()), "nothing goes back"
    m.meddle = None
    laptop.store.add_word("Priyanka")
    laptop.store.add_word("Anoushka")
    laptop.round()

    def swap(answer):
        envelopes = [i["envelope"] for i in answer["items"]]
        for i, other in zip(answer["items"], envelopes[1:] + envelopes[:1]):
            i["envelope"] = other
    handed_out(m, swap)
    phone.round()
    assert not {"Priyanka", "Anoushka"} & set(phone.words()) and any("damaged" in n for n in phone.notices())
    m.meddle = None
    phone("sql", sql="UPDATE sync_meta SET value=0 WHERE key='cursor'")
    settle(phone, laptop)
    assert same(laptop, phone)


def test_things_that_are_left_out(meddled, make):
    laptop, phone, m = meddled
    laptop.store.add_word("Priyanka")
    laptop.round()
    handed_out(m, lambda a: a.update(items=[i for i in a["items"] if i["seq"] != a["seq"]]))
    phone.round()
    assert "Priyanka" not in phone.words() and any("different things" in n for n in phone.notices())
    handed_out(m, lambda a: a.update(items=[], seq=1, more=False))
    phone.round()
    assert any("holding something back" in n for n in phone.notices())
    m.meddle = None
    phone("pace", again=0)
    settle(phone, laptop, phone)
    assert same(laptop, phone)
    gone = b64(next(iter(laptop.sync.items.marks())))

    def hide(who, method, path, answer):
        if path == "/v1/inventory":
            answer["list"] = ""
        if (method, path) == ("GET", "/v1/items"):
            answer.update(items=[i for i in answer["items"] if i["id"] != gone], receipts=[])
    m.meddle = hide
    new = make("New", again=0)
    join(laptop, new)
    new.round()
    assert any("left out the list" in n for n in new.notices())
    m.meddle = None
    settle(new, laptop, new)
    new.notices()
    new.round()
    assert same(laptop, new) and not new.notices(), "once the server behaves, it's put right by itself"


def test_false_lists_of_devices(meddled):
    laptop, phone, m = meddled
    thief, s = sealed.new_keys(), laptop.sync
    forged = sealed.write_page(thief, s.page, s.account, s.keys, {**{d: v["box"] for d, v in s.page.devices.items()}, thief.sign: thief.box}, {w: (v["kind"], v["box"]) for w, v in s.page.ways.items()}, 0, b"")

    def add(who, method, path, answer):
        if path == "/v1/pages":
            answer["pages"] = [forged.wire()]
        if path == "/v1/items" and method == "GET":
            answer["page"] = forged.n
    m.meddle = add
    phone("add_word", word="Private", sounds="")
    asked = len(m.asked)
    with pytest.raises(Trouble, match="isn't yours") as e:
        phone.round()
    assert e.value.why == "forged" and phone("page")["n"] == forged.n - 1 and not any(b"envelope" in body for _, body in m.asked[asked:]), "nothing was sent to it"


def test_rubbish(meddled):
    laptop, phone, m = meddled
    laptop.store.add_word("Priyanka")
    laptop.round()
    phone("add_word", word="Mine", sounds="")
    before = everything(phone)

    def say(status, body, headers=()):
        def answer(h):
            h.send_response(status)
            for k, v in headers:
                h.send_header(k, v)
            h.send_header("Content-Length", str(len(body)))
            h.end_headers()
            h.wfile.write(body)
        return answer
    for raw in (say(200, b"<html>Welcome to nginx!</html>"), say(502, b"Bad gateway"), say(200, b"[]"), say(200, b"{}"), say(200, b"\xff\xfe\0"), say(200, b'{"items":' + b"[" * 100_000), say(500, b'{"error": 5}'),
                say(302, b"", [("Location", "http://127.0.0.1:1/")]), say(200, b""), say(401, b'{"error":"log in"}'), lambda h: h.wfile.write(b"SSH-2.0-OpenSSH_9.6\r\n")):
        m.raw = raw
        with pytest.raises(Trouble):
            phone.round()
        assert everything(phone) == before
    m.raw = None
    phone.round()
    assert set(phone.words()) == {"Qwen", "Ghostty", "Tailscale", "Priyanka", "Mine"}


def test_answers_that_are_nearly_right(meddled, server):
    """Every field in turn is replaced by something else. The only thing that may come out is Trouble."""
    laptop, phone, m = meddled
    laptop.store.add_word("Priyanka")
    laptop.round()
    before = everything(phone)
    odd = [None, True, -1, 0, 1.5, 2**60, 2**70, "", "x", "A" * 22, [], {}, [1], {"id": 1}]
    rng = random.Random(4)

    def spoil(x, depth=0):
        if isinstance(x, dict) and x and (depth == 0 or rng.random() < 0.7):
            k = rng.choice(list(x))
            return {**x, k: spoil(x[k], depth + 1)}
        if isinstance(x, list) and x and rng.random() < 0.7:
            n = rng.randrange(len(x))
            return [*x[:n], spoil(x[n], depth + 1), *x[n + 1:]]
        return rng.choice(odd)
    m.meddle = lambda who, method, path, answer: spoil(answer)
    trouble = 0
    for n in range(150):
        if n % 5 == 0:
            phone("sql", sql="UPDATE sync_meta SET value=0 WHERE key='cursor'")
            phone.again()  # logs in again
            phone("add_word", word=f"Word{n}", sounds="")
        try:
            phone.round()
        except Trouble:
            trouble += 1
        got = everything(phone)
        assert got[2] == before[2] and before[0].items() <= got[0].items()
    assert trouble > 60
    m.meddle = None
    server.stop()
    server.start()  # it had asked to slow down by now
    phone("sql", sql="UPDATE sync_meta SET value=0 WHERE key='cursor'")
    settle(phone, laptop, phone)
    assert same(laptop, phone) and len(phone.words()) == 4 + 30


def test_a_very_slow_server(meddled):
    laptop, phone, m = meddled
    phone("pace", slow=1000)

    def body_drips(h):
        h.send_response(200)
        h.end_headers()
        for _ in range(100):
            h.wfile.write(b" ")
            h.wfile.flush()
            time.sleep(0.1)

    def head_drips(h):
        for _ in range(100):
            h.wfile.write(b"H")
            h.wfile.flush()
            time.sleep(0.1)

    def endless(h):
        h.send_response(200)
        h.end_headers()
        while True:
            h.wfile.write(b" " * 1_000_000)
    for raw, says in ((body_drips, "slow"), (head_drips, "slow|reach"), (endless, "slow")):  # Java sees early that the second one isn't HTTP
        m.raw, begun = raw, time.monotonic()
        with pytest.raises(Trouble, match=says):
            phone.round()
        assert time.monotonic() - begun < 6
    m.raw = None
    phone.round()


def test_a_server_that_never_finishes(meddled):
    laptop, phone, m = meddled
    laptop.store.add_word("Priyanka")
    laptop.round()
    handed_out(m, lambda a: a.update(more=True))
    with pytest.raises(Trouble, match="don't make sense"):
        phone.round()
    m.meddle = None
    phone.round()
    assert "Priyanka" in phone.words()


def test_a_lost_answer_does_not_count_twice(meddled):
    laptop, phone, m = meddled
    phone("learn_use", text="Qwen is slow")
    phone("sql", sql="DELETE FROM sync_meta WHERE key='counts_at'")
    phone("add_word", word="Priyanka", sounds="")

    def lose(who, method, path, answer):
        if (method, path) == ("POST", "/v1/items"):
            m.raw = lambda h: h.wfile.write(b"")  # from here on the line is dead
            return {"cut": "off"}
    m.meddle = lose
    with pytest.raises(Trouble):
        phone.round()
    m.meddle = m.raw = None
    phone.again()
    settle(phone, laptop)
    assert same(laptop, phone) and {w["word"]: w["uses"] for w in laptop.store.words()}["Qwen"] == 1


def test_the_server_never_sees_a_readable_word(two, server):
    laptop, phone = two
    with_history(laptop, phone)
    phone("add_word", word="Zanzibarium", sounds="sansibarrium")
    phone("add_snippet", trigger="my secret trigger", text="Grandmother's recipe")
    phone.say("The quarterly numbers are embarrassing")
    settle(phone, laptop)
    assert same(laptop, phone)
    held = b"".join(f.read_bytes() for f in server.folder.rglob("*") if f.is_file()) + server.folder.with_suffix(".log").read_bytes()
    for word in (b"Zanzibarium", b"sansibarrium", b"secret trigger", b"recipe", b"quarterly", b"embarrassing", b"Pixel", b"android", b"org.example"):
        assert word.lower() not in held.lower(), word
    kept = json.loads(phone("keys"))
    for key in (kept["sign"], kept["box"], *kept["keys"].values()):
        assert unb64(key) not in held and key.encode() not in held


# --- anything, in any order ---------------------------------------------------------------------------------------------------------
class Lossy:
    """The real server in this process, without limits, whose answers sometimes get lost after it has done what was asked."""

    def __init__(self, folder: Path):
        import waitress
        from sotto_server import api, store
        self.app, self.lose = api.Server(store.Store(folder)), lambda: False
        free = type("Free", (), {"take": lambda *a: None})()
        self.app.members = self.app.strangers = self.app.signups = free

        def answer(env, start):
            got = self.app(env, lambda *a: said.append(a))
            if self.lose():
                start("502 Lost", [("Content-Length", "4")])
                return [b"lost"]
            start(*said[0])
            return got
        said: list = []

        def one(env, start):
            with self.lock:
                said.clear()
                return answer(env, start)
        self.lock = threading.Lock()
        self.http = waitress.create_server(one, host="127.0.0.1", port=0, threads=2)
        self.url = f"http://127.0.0.1:{self.http.effective_port}"
        threading.Thread(target=self.http.run, daemon=True).start()


@pytest.fixture
def lossy(tmp_path):
    s = Lossy(tmp_path / "server")
    yield s
    s.http.close()


@pytest.mark.parametrize("seed", range(int(os.environ.get("SOTTO_SEEDS", 8))))
def test_they_agree_in_the_end(tmp_path, monkeypatch, seed, lossy, make):
    """After tests/test_sync_random.py: a laptop, a phone, and a third that is one or the other, do anything in any order. In the end they agree, and no word of a person is missing."""
    rng, quiet = random.Random(seed), 0 if seed % 2 else 3600
    monkeypatch.setattr(items, "QUIET_S", quiet)
    monkeypatch.setattr(sync, "AGAIN_S", 0)
    a, b = Device(tmp_path, "A"), make("B", quiet=quiet, again=0)
    a.sync.set_up(lossy.url, lossy.app.store.invite(1), "A")
    join(a, b)
    if seed % 3:
        c = make("C", quiet=quiet, again=0)
        join(a, c)
    else:
        c = Device(tmp_path, "C")
        let_desktop_in(a, c)
    devices = [a, b, c]
    for d in devices:
        for g in ("history", "recordings"):
            d("switch", group=g, on=True) if isinstance(d, Phone) else d.sync.switch(g, True)
    names, written, deleted, count = ["Qwen", "Ghostty", "Priyanka", "Kubernetes"], set(), set(), 0

    def text() -> str:
        nonlocal count
        count += 1
        return f"text{count}."
    lossy.lose = lambda: rng.random() < 0.08
    saved = None
    for step in range(150):
        d, do = rng.choice(devices), rng.random()
        phone = isinstance(d, Phone)
        if do < 0.35:
            try:
                d.round()
            except Trouble as e:
                assert e.why != "forged", e
        elif do < 0.45:
            word, sounds = rng.choice(names), rng.choice(["", "quen", "kwen", "goes tea"])
            d("add_word", word=word, sounds=sounds) if phone else d.store.add_word(word, sounds)
        elif do < 0.50 and d.words():
            word = rng.choice(sorted(d.words()))
            d("delete_word", word=word) if phone else d.store.delete_word(next(w["id"] for w in d.store.words() if w["word"] == word))
        elif do < 0.56:
            used = " ".join(rng.sample(names, 2)) + " is slow"
            d("learn_use", text=used) if phone else d.store.learn_use(used)
        elif do < 0.66:
            t, trigger = text(), rng.choice(["sig", "link"])
            deleted.add(d.snippets().get(trigger))
            d("add_snippet", trigger=trigger, text=t) if phone else d.store.add_snippet(trigger, t)
            written.add(("snippet", t, step))
        elif do < 0.70 and d.snippets():
            trigger = rng.choice(sorted(d.snippets()))
            deleted.add(d.snippets()[trigger])
            d("delete_snippet", trigger=trigger) if phone else d.store.delete_snippet(next(s["id"] for s in d.store.snippets() if s["trigger"] == trigger))
        elif do < 0.78:
            t = text()
            d.say(t)
            written.add(("said", t, step))
        elif do < 0.84 and d.said():
            row, t = rng.choice(d("history") if phone else d.store.history()), text()
            deleted.add(row["text"])
            d("edit_history", id=row["id"], text=t) if phone else d.store.edit_history(row["id"], t, learn=False)
            written.add(("said", t, step))
        elif do < 0.87 and d.said():
            row = rng.choice(d("history") if phone else d.store.history())
            deleted.add(row["text"])
            d("delete_history", id=row["id"]) if phone else d.store.delete_history(row["id"])
        elif do < 0.90:
            kind, style = rng.choice(["chat", "email"]), rng.choice(["formal", "casual", "very_casual"])
            d("set_style", category=kind, style=style) if phone else d.config.update({"styles": {**d.config["styles"], kind: style}, "style_notes": {**d.config["style_notes"], kind: text()}})
        elif do < 0.93 and not phone:
            n, t = d.store.new_note(), text()
            d.store.add_part(n, 0, 0, t, t)
            d.store.set_note(n, title=text(), seconds=5, private=rng.randint(0, 1))
            written.add(("note", t, step))
        elif do < 0.95:
            if phone:
                d("outgoing")  # picked up for sending, and then killed
            else:
                next(d.sync.items.outgoing(d.sync.over), None)
            d.again()
        elif do < 0.965:
            from sotto_server import store
            if saved:
                with lossy.lock:
                    store.restore(tmp_path / "server", saved)
                    lossy.app.logins.things.clear()
                saved = None
            else:
                saved = tmp_path / "backup.db"
                saved.unlink(missing_ok=True)
                lossy.app.store.backup(saved)
        else:
            d.again()
    lossy.lose = lambda: False
    monkeypatch.setattr(items, "QUIET_S", 0)
    for d in devices:
        if isinstance(d, Phone):
            d("pace", quiet=0)
    for _ in range(7):
        for d in devices:
            d.round()
    assert same(*devices)
    left = {*a.said(), *a.snippets().values(), *(p for n in notes(a) for p in n[4])}
    for kind, t, step in written:
        assert t in left or t in deleted, f"{kind} {t} from step {step} is gone, and nobody deleted or replaced it"
    before = marks(a)
    for d in devices:
        d.notices() if isinstance(d, Phone) else d.notices.clear()
        d.round()
        assert not (d.notices() if isinstance(d, Phone) else d.notices), "and then it's quiet"
    assert marks(a) == before
