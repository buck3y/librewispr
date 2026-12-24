"""The files in ~/.sotto and the index stay the same, whoever changes them and whatever goes wrong."""
import json
import os
import random
import shutil
import string
import subprocess
import sys
import time

import pytest

from sotto.config import DEFAULTS, Config
from sotto.shelf import mirror as m
from sotto.shelf import settings, snippets, swap, words
from sotto.store import Store


class Desk:
    """A folder with an index, and Sotto's side of it: `store` and `config` are what the app uses."""

    def __init__(self, tmp_path, monkeypatch=None, name="a"):
        self.home, self.data = tmp_path / "home", tmp_path / name
        self.data.mkdir(exist_ok=True)
        self.open()

    def open(self):
        self.config, self.store = Config(self.data / "settings.json"), Store(self.data / "index.db")
        self.mirror = m.Mirror(self.home, self.store.path, self.config, self.config.update)
        return self

    def round(self, **k):
        fine = self.mirror.round(**k)
        self.store.reread()
        return fine

    def look(self):
        return self.round(look=True)

    def file(self, name):
        return (self.home / name).read_text(encoding="utf-8")

    def put(self, name, text):
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
        return self

    def words(self):
        return {w["word"]: (w["sounds"], w["source"]) for w in self.store.words()}

    def snippets(self):
        return {s["trigger"]: s["text"] for s in self.store.snippets()}


@pytest.fixture
def desk(tmp_path):
    d = Desk(tmp_path)
    assert d.look(), d.mirror.trouble
    return d


# --- words -------------------------------------------------------------------------------------------------
def test_words_go_both_ways(desk):
    desk.store.add_word("Cloudflare", "cloud flare, cloud flair")
    desk.round()
    assert "Cloudflare: cloud flare, cloud flair\n" in desk.file("words.txt")
    desk.put("words.txt", desk.file("words.txt").replace("cloud flair", "clout flare") + "\n# my own remark\nKubernetes\n")
    assert desk.look()
    assert desk.words() == {"Cloudflare": ("cloud flare, clout flare", "you"), "Kubernetes": ("", "you")}
    desk.store.add_word("Zed")
    desk.round()
    assert "# my own remark\nKubernetes\n" in desk.file("words.txt")
    desk.store.delete_word(next(w["id"] for w in desk.store.words() if w["word"] == "Cloudflare"))
    desk.round()
    assert "Cloudflare" not in desk.file("words.txt")


def test_a_word_deleted_by_hand_is_not_learned_again(desk):
    desk.store.learn_words([("Qwen", 3), ("Zed", 2)])
    desk.round()
    desk.put("words.txt", desk.file("words.txt").replace("Qwen\n", ""))
    desk.look()
    assert list(desk.words()) == ["Zed"] and desk.words()["Zed"][1] == "notes"
    desk.store.learn_words([("Qwen", 3)])
    assert "Qwen" not in desk.words()


def test_a_mistake_is_left_alone_and_says_where(desk):
    desk.store.add_word("Zed")
    desk.round()
    bad = desk.file("words.txt") + ": no word\n"
    desk.put("words.txt", bad)
    assert not desk.look()
    n = bad.count("\n")
    assert desk.mirror.trouble["words.txt"].endswith(f"words.txt, line {n}: there's no word before the colon")
    desk.store.add_word("Later")
    assert not desk.round() and desk.file("words.txt") == bad
    desk.put("words.txt", bad.replace(": no word", "Mended"))
    assert desk.look() and set(desk.words()) == {"Zed", "Later", "Mended"} and "Later" in desk.file("words.txt")


def test_an_emptied_or_vanished_file_deletes_nothing(desk):
    desk.store.add_word("Zed")
    desk.round()
    desk.put("words.txt", "")  # an editor on a full disk
    assert not desk.look() and list(desk.words()) == ["Zed"]
    (desk.home / "words.txt").unlink()
    assert desk.look() and "Zed" in desk.file("words.txt")


def test_most_words_gone_at_once_is_an_accident_until_you_say_so(desk):
    for i in range(60):
        desk.store.add_word(f"Word{i}")
    desk.round()
    short = "".join(line for line in desk.file("words.txt").splitlines(True) if "Word" not in line or "Word1\n" == line)
    desk.put("words.txt", short)
    assert not desk.look() and len(desk.words()) == 60 and "59 of your words" in desk.mirror.trouble["words.txt"]
    desk.mirror.decide("words.txt", keep=True)
    assert desk.look() and desk.file("words.txt").count("Word") >= 60
    desk.put("words.txt", short)
    desk.look()
    desk.mirror.decide("words.txt", keep=False)
    assert desk.look() and list(desk.words()) == ["Word1"]


def test_both_changed_the_same_word(desk):
    desk.store.add_word("Zed", "said")
    desk.round()
    desk.put("words.txt", desk.file("words.txt").replace("said", "zet"))
    desk.store.add_word("Zed", "said, set")
    desk.look()
    assert desk.words()["Zed"][0] == "zet, said, set"


@pytest.mark.parametrize("seed", range(40))
def test_any_words_come_back_as_they_were(seed):
    rng = random.Random(seed)
    letters = string.ascii_letters + " :#\\,.-/()äß日本🎉\"'"
    want = {}
    for _ in range(30):
        w = " ".join("".join(rng.choice(letters) for _ in range(rng.randint(1, 12))).split())
        if w.strip(" "):
            want[w] = words.Word(w, ", ".join({"".join(rng.choice("abc :#é") for _ in range(4)).strip() for _ in range(rng.randint(0, 3))} - {""}), rng.choice(list(words.HEADINGS)))
    data = words.render(list(want.values()), None)
    assert {w.word: (w.sounds, w.source) for w in words.parse(data)} == {w.word: (w.sounds, w.source) for w in want.values()}
    assert words.render(list(want.values()), data) == data
    crlf = data.replace(b"\n", b"\r\n")
    assert words.parse(crlf) == words.parse(data) and b"\n" not in words.render([*want.values(), words.Word("New one")], crlf).replace(b"\r\n", b"")


# --- snippets -------------------------------------------------------------------------------------------------
def test_snippets_go_both_ways(desk):
    desk.store.add_snippet("my address", "1 Main Street\nSpringfield\n")
    desk.store.add_snippet('what "is" this?', "---\nnot a heading")
    desk.store.add_snippet("CON", "a name that Windows keeps for itself")
    desk.store.add_snippet("con", "and in small letters")
    desk.round()
    files = {f.name for f in (desk.home / "snippets").iterdir()}
    assert "my address.md" in files and len({f.lower() for f in files}) == 4 and not {f for f in files if set(f) & set('<>:"/\\|?*') or f.split(".")[0].lower() == "con"}
    assert desk.file("snippets/my address.md") == "1 Main Street\nSpringfield\n\n"
    before = desk.snippets()
    desk.mirror.db.execute("UPDATE shelf SET base='{}', look=''")
    assert desk.look() and desk.snippets() == before
    desk.put("snippets/my link.md", "https://example.com\n").put("snippets/my address.md", "2 Main Street")
    (desk.home / "snippets/con (2).md").unlink(missing_ok=True)
    desk.look()
    assert desk.snippets()["my link"] == "https://example.com" and desk.snippets()["my address"] == "2 Main Street"
    desk.store.delete_snippet(next(s["id"] for s in desk.store.snippets() if s["trigger"] == "my link"))
    desk.round()
    assert not (desk.home / "snippets/my link.md").exists()


def test_a_snippet_that_is_renamed_or_deleted_by_hand(desk):
    desk.store.add_snippet("my address", "1 Main Street")
    desk.store.add_snippet("other", "stays")
    desk.round()
    (desk.home / "snippets/my address.md").rename(desk.home / "snippets/home.md")
    (desk.home / "snippets/other.md").unlink()
    desk.look()
    assert desk.snippets() == {"home": "1 Main Street"}


def test_a_snippet_changed_on_both_sides_is_kept_twice(desk):
    desk.store.add_snippet("bye", "Regards")
    desk.round()
    desk.put("snippets/bye.md", "Cheers\n")
    desk.store.add_snippet("bye", "Best wishes")
    desk.look()
    assert desk.snippets() == {"bye": "Cheers", "bye (2)": "Best wishes"}


def test_what_editors_leave_lying_about_is_no_snippet(desk):
    for name in (".hidden.md", "~$doc.md", "#a.md#", "a.md~", ".bye.md.swp", "4913", "notes.txt", ".DS_Store"):
        desk.put(f"snippets/{name}", "x")
    assert desk.look() and desk.snippets() == {}


@pytest.mark.parametrize("name", ["", ".", "..", "a/b\\c", "CON", "com1.txt", "x" * 300, "日" * 200, " . ", "a\nb", "Ü", "what?", "-rf", "a:b"])
def test_names_that_every_system_takes(name, tmp_path):
    got = snippets.file_name(name)
    assert got and len(got.encode()) <= 102 and not set(got) & set('<>:"/\\|?*\n') and got == got.strip(" .") and got.split(".")[0].strip().lower() not in ("con", "com1")
    (tmp_path / f"{got}.md").write_text("x")
    assert (tmp_path / f"{got}.md").parent == tmp_path


# --- settings ------------------------------------------------------------------------------------------------
def test_settings_go_both_ways_and_remarks_stay(desk):
    text = desk.file("config.toml")
    assert settings.parse(text.encode()) == settings.flat(DEFAULTS)
    desk.put("config.toml", "# mine\nsound = 'off'   # at night\n\nkeep_days=30\nfuture_thing = [1, 2]\n[styles]\nemail = \"casual\"\n")
    desk.look()
    assert (desk.config["sound"], desk.config["keep_days"], desk.config["styles"]["email"], desk.config["styles"]["chat"]) == ("off", 30, "casual", DEFAULTS["styles"]["chat"])
    desk.config.update({"sound": "wood", "styles": {**desk.config["styles"], "chat": "formal"}, "language": "de"})
    desk.round()
    assert desk.file("config.toml") == '# mine\nsound = "wood"   # at night\n\nkeep_days=30\nfuture_thing = [1, 2]\nlanguage = "de"\n[styles]\nemail = "casual"\nchat = "formal"\n'


def test_wishes_have_files_of_their_own(desk):
    desk.config.update({"style_notes": {"chat": "No emoji"}, "notes_style": "Short sentences"})
    desk.round()
    assert desk.file("styles/chat.md") == "No emoji\n" and desk.file("styles/notes.md") == "Short sentences\n"
    desk.put("styles/email.md", "Never say kind regards\n")
    (desk.home / "styles/notes.md").unlink()
    desk.look()
    assert desk.config["style_notes"] == {"chat": "No emoji", "email": "Never say kind regards"} and desk.config["notes_style"] == ""


@pytest.mark.parametrize("bad, line", [('sound = "off"\nhistory = "yes"', 2), ('\n\nsound = ', 3), ('theme = "blue"', 1), ('[styles]\nchat = 3', 2), ('sound = "off"\nsound = "felt"', 2)])
def test_a_broken_config_is_left_alone(desk, bad, line):
    desk.put("config.toml", bad)
    assert not desk.look() and f"config.toml, line {line}:" in desk.mirror.trouble["config.toml"]
    desk.config.set("keep_days", 9)
    assert not desk.round() and desk.file("config.toml") == bad and desk.config["keep_days"] == 9
    desk.put("config.toml", 'sound = "off"\n')
    assert desk.look() and desk.config["sound"] == "off" and "keep_days = 9" in desk.file("config.toml")


def test_a_value_over_several_lines_is_not_broken(desk):
    text = 'offline_command = """\ncurl x\n"""\nsound = "off"\n'
    desk.put("config.toml", text)
    assert desk.look()
    desk.config.set("offline_command", "other")
    assert not desk.round() and desk.file("config.toml") == text and "by hand" in desk.mirror.trouble["config.toml"]


def test_lost_settings_come_back_from_the_file(desk):
    desk.config.update({"sound": "off", "style_notes": {"chat": "No emoji"}})
    desk.round()
    for damage in ("", "{", None):
        (desk.data / "settings.json").unlink()
        if damage is not None:
            (desk.data / "settings.json").write_text(damage)
        desk.open()
        assert desk.config["sound"] == DEFAULTS["sound"]
        assert desk.look() and desk.config["sound"] == "off" and desk.config["style_notes"] == {"chat": "No emoji"} and 'sound = "off"' in desk.file("config.toml")
        desk.config.save()


def test_what_belongs_to_this_computer_stays_out_of_the_file(desk):
    desk.config.update({"mic": "usb-thing", "paste_token": "secret", "setup_done": True})
    desk.round()
    assert not any(w in desk.file("config.toml") for w in ("usb-thing", "secret", "setup_done"))
    assert set(DEFAULTS) == {*settings.KNOWN, *settings.HERE, *settings.WISHES, *settings.TABLES}


# --- the folder ------------------------------------------------------------------------------------------------
def test_only_the_user_can_read_it(desk):
    if os.name == "nt":
        pytest.skip("Windows has no modes")
    desk.store.add_snippet("a", "b")
    desk.config.update({"style_notes": {"chat": "No emoji"}})
    desk.round()
    for f in [desk.home, *desk.home.rglob("*")]:
        assert f.stat().st_mode & 0o777 == (0o700 if f.is_dir() else 0o600), f


def test_nothing_is_read_or_written_at_rest(desk, monkeypatch):
    for f in desk.home.rglob("*"):  # not changed just now
        os.utime(f, (time.time() - 60, time.time() - 60))
    desk.look()
    monkeypatch.setattr(m.swap, "read", lambda p, real=swap.read: real(p) if p.name == m.MARKER else pytest.fail(f"read {p}"))
    monkeypatch.setattr(m.swap, "write", lambda *a: pytest.fail("wrote"))
    assert desk.look() and desk.round()


def test_a_folder_that_is_away_is_not_an_empty_one(desk, tmp_path):
    desk.store.add_word("Zed")
    desk.round()
    desk.home.rename(tmp_path / "elsewhere")
    desk.store.add_word("Meanwhile")
    assert not desk.look() and "isn't there" in desk.mirror.trouble[""] and set(desk.words()) == {"Zed", "Meanwhile"} and not desk.home.exists()
    desk.home.mkdir()  # an empty mount point
    assert not desk.look() and not any(desk.home.iterdir())
    desk.home.rmdir()
    (tmp_path / "elsewhere").rename(desk.home)
    assert desk.look() and "Meanwhile" in desk.file("words.txt")


def test_a_folder_that_is_gone_for_good(desk, tmp_path):
    desk.store.add_word("Zed")
    desk.round()
    desk.home.rename(tmp_path / "gone")
    desk.look()
    desk.mirror.again()
    assert desk.look() and "Zed" in desk.file("words.txt")


def test_two_computers_come_together_in_one_folder(desk, tmp_path):
    desk.store.add_word("Zed", "said")
    desk.store.add_snippet("bye", "Regards")
    desk.config.set("sound", "off")
    desk.look()
    other = Desk(tmp_path, name="b")
    other.store.add_word("Zed", "set")
    other.store.add_word("Mine")
    other.store.add_snippet("bye", "Cheers")
    assert other.look(), other.mirror.trouble
    assert other.words() == {"Zed": ("said, set", "you"), "Mine": ("", "you")} and other.snippets() == {"bye": "Regards", "bye (2)": "Cheers"} and other.config["sound"] == "off"
    assert desk.look() and desk.words() == other.words() and desk.snippets() == other.snippets()


def test_other_versions_from_syncthing_and_dropbox(desk):
    desk.store.add_word("Zed", "said")
    desk.store.add_snippet("bye", "Regards")
    desk.round()
    desk.put("words.sync-conflict-20261224-013000-ABCDEFG.txt", "Zed: set\nTheirs\n").put("snippets/bye.sync-conflict-20261224-013000-ABCDEFG.md", "Cheers\n")
    desk.put("snippets/bye (Sam's conflicted copy 2026-12-24).md", "Regards\n").put("config (conflicted copy 2026-12-24).toml", "sound = 'off'\n")
    desk.look()
    assert desk.words() == {"Zed": ("said, set", "you"), "Theirs": ("", "you")} and desk.snippets() == {"bye": "Regards", "bye (2)": "Cheers"} and desk.config["sound"] == DEFAULTS["sound"]
    assert not [f for f in desk.home.rglob("*") if "conflict" in f.name and ".kept" not in f.parts] and len(list((desk.home / ".kept/aside").iterdir())) == 4
    assert len(desk.mirror.notices) == 1 and "config.toml was changed on two computers" in desk.mirror.notices[0]
    desk.look()
    assert "Theirs" in desk.file("words.txt") and "said, set" in desk.file("words.txt")


def test_a_full_disk_holds_things_up_and_loses_nothing(desk, monkeypatch):
    real = swap.write
    monkeypatch.setattr(m.swap, "write", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    desk.store.add_word("Zed")
    desk.config.set("sound", "off")
    before = desk.file("words.txt")
    assert not desk.round() and "No space left" in desk.mirror.trouble[""] and desk.file("words.txt") == before
    monkeypatch.setattr(m.swap, "write", real)
    assert desk.open().round() and "Zed" in desk.file("words.txt") and 'sound = "off"' in desk.file("config.toml")


def test_a_folder_that_can_only_be_read(desk):
    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("needs modes")
    desk.store.add_word("Zed")
    for d in (desk.home, desk.home / ".kept"):
        d.chmod(0o500)
    try:
        assert not desk.round() and "Nothing is lost" in " ".join(desk.mirror.trouble.values()) and "Zed" in desk.words()
    finally:
        for d in (desk.home, desk.home / ".kept"):
            d.chmod(0o700)
    assert desk.round() and "Zed" in desk.file("words.txt")


# --- writing -----------------------------------------------------------------------------------------------------
def test_somebody_saves_at_the_same_moment(tmp_path, monkeypatch):
    f = tmp_path / "f"
    assert swap.write(f, b"one", None) is None and swap.write(f, b"two", None) == b"one" and swap.write(f, b"two", b"one") is None
    assert swap.write(f, b"three", b"one") == b"two" and f.read_bytes() == b"two"
    real = swap._exchange

    def late(a, b):  # they save between our look and our write
        monkeypatch.setattr(swap, "_exchange", real)
        f.write_bytes(b"theirs")
        return real(a, b)
    monkeypatch.setattr(swap, "_exchange", late)
    if real(f, f) or os.name == "nt":
        assert swap.write(f, b"three", b"two") == b"theirs" and f.read_bytes() == b"theirs"
    assert [p.name for p in tmp_path.iterdir()] == ["f"]


def test_it_can_be_opened_again_after_every_step(desk, monkeypatch):
    """Whatever is the last thing that happened before the power went: the next start ends up with the same."""
    class Off(BaseException):
        pass
    steps = 0
    while True:
        desk.store.add_word(f"Word{steps}")
        desk.store.add_snippet("say it", f"{steps}")
        desk.config.set("keep_days", steps + 1)
        desk.put("words.txt", desk.file("words.txt") + f"Hand{steps}\n")
        left = [steps]
        with monkeypatch.context() as c:
            for name in ("read", "_exchange", "_settle", "remove", "look"):
                fn = getattr(swap, name)

                def go(*a, fn=fn, **k):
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
        assert {f"Word{i}" for i in range(steps + 1)} | {f"Hand{i}" for i in range(steps + 1)} == set(desk.words()) == {w.word for w in words.parse((desk.home / "words.txt").read_bytes())}
        assert desk.snippets() == {"say it": f"{steps}"} and desk.file("snippets/say it.md") == f"{steps}\n" and desk.config["keep_days"] == steps + 1
        if done:
            break
        steps += 1
    assert steps > 20


def test_what_it_learned_is_kept_too(desk):
    desk.store.add_word("Zed")
    desk.store.learn_use("I like Zed with Python")
    desk.store.learn_correction("the quen model", "the Qwen model")
    desk.round(last=True)
    got = json.loads(next((desk.home / ".kept").glob("learned-*.json")).read_text())
    assert got["words"]["Zed"][0] == 1 and got["confusions"] and got["daily"] == []


# --- making the index again ---------------------------------------------------------------------------------------
def test_the_index_can_be_thrown_away(desk):
    from test_shelf_history import say
    from test_shelf_recordings import record, settled
    from test_shelf_recordings import whole as recordings
    s = desk.store
    s.add_word("Zed", "set")
    s.learn_words([("Qwen", 3)])
    s.learn_use("I like Zed with Python")
    s.learn_correction("the quen model", "the Qwen model")
    s.add_word("Gone")
    s.delete_word(next(w["id"] for w in s.words() if w["word"] == "Gone"))
    s.add_snippet("bye", "Regards")
    s.mark_seen("/inbox/a.m4a", 5)
    desk.config.update({"sound": "off", "style_notes": {"chat": "No emoji"}})
    record(desk)
    record(desk, "Two", 1766600000.5, private=1)
    for i in range(5):
        say(desk, f"Said {i}", time.time() - i * 50000, device="phone" if i == 2 else "")
    s.set_private_day(time.strftime("%Y-%m-%d"), True)
    with s.db:
        s.db.execute("INSERT INTO devices VALUES('phone', 'My phone')")
    assert desk.round(last=True), desk.mirror.trouble
    settled(desk)

    def everything():
        return (desk.words(), desk.snippets(), s.learned(), recordings(desk), [{k: v for k, v in r.items() if k != "id"} for r in desk.store._all("SELECT * FROM history ORDER BY ts")], desk.store.private_days())
    before = everything()
    desk.mirror.db.close()
    s.db.close()
    for f in desk.data.glob("index.db*"):
        f.unlink()
    s = desk.open().store
    assert desk.look(), desk.mirror.trouble
    assert everything() == before
    files = {p: p.read_bytes() for p in desk.home.rglob("*") if p.is_file()}
    assert desk.round(look=True, last=True) and files == {p: p.read_bytes() for p in desk.home.rglob("*") if p.is_file()}


def test_what_was_learned_is_not_lost_while_a_file_has_a_mistake(desk):
    desk.store.add_word("Zed")
    desk.store.learn_use("I like Zed")
    desk.round(last=True)
    learned = next((desk.home / ".kept").glob("learned-*.json"))
    was = learned.read_bytes()
    text = desk.file("words.txt")
    desk.put("words.txt", text + ": oops\n")
    for f in desk.data.glob("index.db*"):
        f.unlink()
    desk.open()
    assert not desk.look() and not desk.round(last=True) and learned.read_bytes() == was
    desk.put("words.txt", text)
    assert desk.look() and desk.round(last=True) and json.loads(learned.read_bytes())["words"]["Zed"][0] == 1


# --- the folder moves ----------------------------------------------------------------------------------------------
def moving_desk(desk, monkeypatch, tmp_path):
    from sotto_cli import places
    from test_shelf_history import say
    from test_shelf_recordings import record
    monkeypatch.delenv("SOTTO_HOME", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    desk.store.add_word("Zed")
    record(desk)
    say(desk, "Said")
    desk.round(look=True, last=True)
    return places


@pytest.mark.parametrize("another_drive", [False, True])
def test_moving_the_folder(desk, monkeypatch, tmp_path, another_drive):
    places, old, new = moving_desk(desk, monkeypatch, tmp_path), desk.home, tmp_path / "drive/My folder"
    before = {str(p.relative_to(old)): p.read_bytes() for p in old.rglob("*") if p.is_file()}
    if another_drive:
        real = os.rename
        monkeypatch.setattr(os, "rename", lambda a, b: real(a, b) if str(a) != str(old) else (_ for _ in ()).throw(OSError(18, "Invalid cross-device link")))
    desk.mirror.move(new)
    assert places.home() == new and before.items() <= {str(p.relative_to(new)): p.read_bytes() for p in new.rglob("*") if p.is_file()}.items()
    assert old.exists() == another_drive and [p.name for p in new.parent.iterdir()] == ["My folder"]
    desk.home = new
    desk.store.add_word("Later")
    assert desk.look() and "Later" in desk.file("words.txt") and all(os.path.exists(s["picture"]) and str(new) in s["picture"] for s in desk.store.slides(1))
    assert len(desk.store.notes()) == 1 and len(desk.store.history()) == 1 and len(list((new / "recordings").iterdir())) == 1
    if another_drive:  # what is left at the old place isn't taken for it again
        desk.home = old
        assert not desk.open().look() and "isn't there" in desk.mirror.trouble[""]


def test_a_move_that_can_not_be_changes_nothing(desk, monkeypatch, tmp_path):
    places, old = moving_desk(desk, monkeypatch, tmp_path), desk.home
    places.set_home(old)
    (tmp_path / "full").mkdir()
    (tmp_path / "full/theirs").write_text("x")
    for to in (tmp_path / "full", old / "inside", old.parent):
        with pytest.raises(OSError):
            desk.mirror.move(to)
    real, real_copy = os.rename, shutil.copyfile
    monkeypatch.setattr(os, "rename", lambda a, b: real(a, b) if str(a) != str(old) else (_ for _ in ()).throw(OSError(18, "Invalid cross-device link")))
    for bad in (lambda a, b, **k: (_ for _ in ()).throw(OSError(28, "No space left on device")), lambda a, b, **k: (real_copy(a, b), open(b, "ab").write(b"!"), b)[2]):
        with monkeypatch.context() as c:
            c.setattr(shutil, "copyfile", bad)
            c.setattr(shutil, "copy2", bad)
            c.setattr(shutil.copytree, "__kwdefaults__", None) if shutil.copytree.__kwdefaults__ else None
            c.setattr(shutil.copytree, "__defaults__", tuple(bad if d is real_copy or getattr(d, "__name__", "") == "copy2" else d for d in shutil.copytree.__defaults__))
            with pytest.raises(OSError):
                desk.mirror.move(tmp_path / "new")
        assert places.home() == old and not (tmp_path / "new").exists() and not list(tmp_path.glob(".sotto-*")) and desk.look()


def test_the_power_goes_while_it_moves(desk, monkeypatch, tmp_path):
    places, old, new = moving_desk(desk, monkeypatch, tmp_path), desk.home, tmp_path / "new"
    places.set_home(new, old)
    assert places.home() == old  # before
    old.rename(new)
    assert places.home() == new  # and after


# --- for agents --------------------------------------------------------------------------------------------------------
def test_the_guide_for_agents(desk, monkeypatch):
    from sotto.shelf import guide
    assert desk.file("AGENTS.md") == guide.TEXT
    monkeypatch.setattr(guide, "TEXT", guide.TEXT + "\nMore.\n")
    desk.look()
    assert desk.file("AGENTS.md").endswith("More.\n")
    desk.put("AGENTS.md", "My own rules\n")
    monkeypatch.setattr(guide, "TEXT", guide.TEXT + "\nEven more.\n")
    desk.look()
    assert desk.file("AGENTS.md") == "My own rules\n"
    (desk.home / "AGENTS.md").unlink()
    desk.look()
    assert not (desk.home / "AGENTS.md").exists()


WRITER = """
import sys, time
from pathlib import Path
from sotto.config import Config
from sotto.shelf.mirror import Mirror
from sotto.store import Store
home, data, who = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
data.mkdir()
config, store = Config(data / "settings.json"), Store(data / "index.db")
m = Mirror(home, store.path, config, config.update)
for i in range(25):
    store.add_word(f"{who}{i}")
    store.add_snippet(f"{who} {i}", "x")
    store.add("raw", f"{who} said {i}", "app", 1, 1, True, True)
    m.round(look=i % 3 == 0)
end = time.monotonic() + 60
while time.monotonic() < end and not (m.round(look=True) and sum(w["word"][0] in "ABC" for w in store.words()) == 75 and len(store.snippets()) == 75 and len(store.history()) == 75):
    time.sleep(0.05)
print(len(store.words()), len(store.snippets()), len(store.history()), m.trouble)
"""


def test_three_programs_at_once(tmp_path):
    """Each with an index of its own, as on computers that share a drive. And somebody types into one of the files all the while."""
    all_ = [subprocess.Popen([sys.executable, "-c", WRITER, str(tmp_path / "home"), str(tmp_path / who), who], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for who in "ABC"]
    typed = 0
    while any(p.poll() is None for p in all_):
        path = tmp_path / "home/snippets/typed.md"
        if path.parent.exists():
            path.write_text(f"by hand {typed}\n") if typed < 1 else None
            typed += 1
        time.sleep(0.02)
        if typed == 5 and path.exists():
            path.unlink()
    said = [p.communicate() for p in all_]
    got = words.parse((tmp_path / "home/words.txt").read_bytes())
    assert {w.word for w in got} == {f"{who}{i}" for who in "ABC" for i in range(25)}, said
    assert len(list((tmp_path / "home/snippets").glob("*.md"))) == 75
    day = "".join(f.read_text() for f in (tmp_path / "home/history").glob("*.md"))
    assert all(day.count(f"{who} said {i}\n") == 1 for who in "ABC" for i in range(25)), said


def test_what_a_crash_left_lying_about(desk):
    for name in ("snippets/.sotto-abc", ".sotto-def", "history/.sotto-123"):
        desk.put(name, "half")
        os.utime(desk.home / name, (time.time() - 100, time.time() - 100))
    desk.open().look()
    assert not list(desk.home.rglob(".sotto-*"))


@pytest.mark.skipif(os.name == "nt", reason="needs permission there")
def test_a_linked_file_stays_a_link(desk, tmp_path):
    (tmp_path / "dotfiles").mkdir()
    for name in ("words.txt", "config.toml"):
        (desk.home / name).rename(tmp_path / "dotfiles" / name)
        (desk.home / name).symlink_to(tmp_path / "dotfiles" / name)
    desk.store.add_word("Zed")
    desk.config.set("sound", "off")
    assert desk.look() and all((desk.home / n).is_symlink() for n in ("words.txt", "config.toml")) and "Zed" in (tmp_path / "dotfiles/words.txt").read_text()
    (tmp_path / "dotfiles/config.toml").write_text('sound = "wood"\n')
    assert desk.look() and desk.config["sound"] == "wood"


def test_trouble_goes_away_with_its_reason(desk):
    from test_shelf_recordings import folder, record, settled
    note = record(desk)
    desk.round()
    (folder(desk) / "transcript.md").write_text("---\nno end\n")
    desk.put("recordings/2025-01-01 Bad/transcript.md", "---\nno end\n")
    assert not settled(desk).look() and len(desk.mirror.trouble) == 2
    desk.store.delete_note(note)
    shutil.rmtree(desk.home / "recordings/2025-01-01 Bad")
    assert desk.look() and desk.mirror.trouble == {}
