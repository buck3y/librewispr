import sqlite3
import time

import pytest

from sotto import memory
from sotto.habits import Habit
from sotto.store import Store


def test_history_search_count_and_delete():
    s = Store(":memory:")
    s.add("um hi there", "Hi there", "Ghostty", 60, 700, True, keep=True)
    s.add("x", "100% done", "Slack", 60, 700, True, keep=True)
    s.add("private", "not kept", "Slack", 60, 700, True, keep=False)
    assert [h["text"] for h in s.history()] == ["100% done", "Hi there"]
    assert [h["text"] for h in s.history("0%")] == ["100% done"]
    assert s.history()[0]["first"] and not s.history()[1]["first"]
    assert s.words_said() == 6
    s.delete_history()
    assert s.history() == [] and s.words_said() == 6


def test_dictionary_and_snippet_upsert():
    s = Store(":memory:")
    s.add_word("Qwen", "")
    s.add_word("Qwen", "quen")
    s.add_word("  ")
    assert [(w["word"], w["sounds"]) for w in s.words()] == [("Qwen", "quen")]
    s.add_snippet("sig", "Best,\nMe")
    assert s.snippets()[0]["text"] == "Best,\nMe"


def test_it_learns_from_corrections_and_unlearns():
    s = Store(":memory:")
    s.add("ask cloud code", "Ask cloud code about Quen", "x", 1, 1, True, True)
    assert s.edit_history(s.history()[0]["id"], "Ask Claude Code about Qwen") == ["Claude Code", "Qwen"]
    assert s.history()[0]["text"] == "Ask Claude Code about Qwen"
    assert s.personal().fix("tell cloud code that quen is slow")[0] == "tell Claude Code that Qwen is slow"
    s.learn_correction("The Claude Code region", "The cloud code region")
    s.learn_correction("The Claude Code region", "The cloud code region")
    assert s.personal().fix("the cloud code region")[0] == "the cloud code region"


def test_words_used_often_are_learned_but_not_repeated_mistakes():
    s = Store(":memory:")
    s.add_word("Qwen")
    for _ in range(3):
        s.learn_use("Priyanka says Quen is slow today")
    got = {w["word"]: w["source"] for w in s.words()}
    assert got == {"Qwen": "you", "Priyanka": "used"}
    s.delete_word(next(w["id"] for w in s.words() if w["word"] == "Priyanka"))
    for _ in range(4):
        s.learn_use("Priyanka called")
    assert "Priyanka" not in {w["word"] for w in s.words()}, "deleted means deleted"


def kept(s):
    return [(w["word"], w["sounds"], w["source"]) for w in s.words()], {(r["heard"], r["typed"]): r["n"] for r in s.db.execute("SELECT * FROM confusions")}


def test_a_word_that_was_picked_up_in_other_capitals_becomes_the_one_they_add():
    for add in (lambda s: s.add_word("Kaspian"), lambda s: s.bring("Kaspian\n"), lambda s: s.change_word(s.add_word("X") or next(w["id"] for w in s.words() if w["word"] == "X"), "Kaspian", ""), lambda s: s.add_fix("caspyan", "Kaspian")):
        s = Store(":memory:")
        for _ in range(3):
            s.learn_use("I met kaspian at the station and we went home")
        assert [w["word"] for w in s.words()] == ["kaspian"]
        add(s)
        s.add_fix("caspyan", "Kaspian")
        assert s.learn_correction("then kaspien came", "then Kaspian came") == ["Kaspian"]
        assert [w["word"] for w in s.words()] == ["Kaspian"] and s.personal().fix("ask kaspian, caspyan and kaspien")[0] == "ask Kaspian, Kaspian and Kaspian"


def test_two_spellings_that_a_person_added_stay_two():
    s = Store(":memory:")
    s.add_word("US")
    s.add_word("us")
    s.add_fix("yoo ess", "US")
    assert [w["word"] for w in s.words()] == ["US", "us"] and s.personal().fix("The US gave us yoo ess dollars")[0] == "The US gave us US dollars"
    s.delete_word(next(w["id"] for w in s.words() if w["word"] == "us"))
    assert kept(s) == ([("US", "", "you")], {("yoo ess", "US"): 1})


def test_quickly_typed_small_letters_dont_change_a_word():
    s = Store(":memory:")
    s.add_word("Kyra")
    assert s.learn_correction("ask kira about it", "ask kyra about it") == ["Kyra"]
    assert kept(s) == ([("Kyra", "", "you")], {("kira", "Kyra"): 1})
    s = Store(":memory:")
    s.learn_correction("ask kira about it", "ask kyra about it")
    s.learn_correction("then kira went home", "then Kyra went home")
    assert kept(s) == ([("Kyra", "", "fixed")], {("kira", "Kyra"): 2}) and s.personal().fix("ask kira")[0] == "ask Kyra"
    s.delete_word(s.words()[0]["id"])
    assert kept(s) == ([], {}) and s.personal().fix("ask kira")[0] == "ask kira"


def test_two_forms_that_are_already_there_are_no_trouble():
    """From an earlier LibreWispr, or from another device."""
    s = Store(":memory:")
    s.db.executescript("INSERT INTO dictionary(word, source, uses) VALUES('ghostty', 'used', 9), ('GhosTTY', 'you', 1); INSERT INTO confusions VALUES('ghosty', 'ghostty', 2), ('gostee', 'GhosTTY', 1);")
    assert s.personal().fix("ghostty, ghosty and gostee")[0] == "GhosTTY, GhosTTY and GhosTTY"
    s.add_fix("ghosty", "GhosTTY")
    assert kept(s) == ([("GhosTTY", "", "you")], {("ghosty", "GhosTTY"): 3, ("gostee", "GhosTTY"): 1}) and s.words()[0]["uses"] == 10


def test_what_was_picked_up_doesnt_stand_in_the_way_of_what_they_say():
    from sotto import teach
    for add in (lambda s: s.add_word("Kyra", "Keera"), lambda s: s.add_word("Kyra"), lambda s: s.bring("heard,typed\nkeera,Kyra\n"), lambda s: teach.keep(s, "Kyra", "Keera")):
        s = Store(":memory:")
        s.add_word("Kiera")
        for _ in range(3):
            s.learn_use("I met Anoushka and Keyboardio at the station")
        s._learn_word("Keera", "used", 3)
        s.delete_word(next(w["id"] for w in s.words() if w["word"] == "Kiera"))
        add(s)
        assert {w["word"] for w in s.words()} == {"Kyra", "Anoushka", "Keyboardio"} and s.personal().fix("Ask Keera about it")[0] == "Ask Kyra about it"
    s = Store(":memory:")
    s.add_word("Keera")
    s.add_word("Kyra")
    assert {w["word"] for w in s.words()} == {"Keera", "Kyra"} and s.personal().fix("Ask Keera and Kyra")[0] == "Ask Keera and Kyra", "both are theirs"


def test_adding_a_word_again_forgets_nothing():
    s = Store(":memory:")
    s.add_word("Kyra", "keera, kaira")
    s.add_word("Kyra")
    assert kept(s)[0] == [("Kyra", "keera, kaira", "you")]
    s.bring("heard,typed\nKeera,Kyra\nkiera,Kyra\n")
    assert [x.lower() for x in s.words()[0]["sounds"].split(", ")] == ["keera", "kaira", "kiera"]
    s.add_word("Kyra", "kiera")
    assert kept(s)[0] == [("Kyra", "kiera", "you")], "what they write into the field counts"
    s.change_word(s.words()[0]["id"], "Kyra", "")
    assert kept(s)[0] == [("Kyra", "", "you")]


def test_deleted_means_deleted_in_every_alphabet():
    for word in ("Ömer", "Łukasz", "Élodie"):
        s = Store(":memory:")
        for n in range(2):
            for _ in range(3):
                s.learn_use(f"I met {word} at the station and we went home")
            assert [w["word"] for w in s.words()] == [word][n:]
            for w in s.words():
                s.delete_word(w["id"])
            s.db.execute("UPDATE ignored SET word=?", (word,))  # as an earlier LibreWispr wrote it
        s.add_word(word)
        assert [w["word"] for w in s.words()] == [word] and not s.db.execute("SELECT * FROM ignored").fetchall()


def test_a_word_has_no_control_characters():
    s = Store(":memory:")
    s.add_word("Grafana\x03")
    s.add_word("Maple\r\n Avenue\x1b")
    assert [w["word"] for w in s.words()] == ["Grafana", "Maple Avenue"] and s.personal().fix("look at grafana")[0] == "look at Grafana"


def test_a_deleted_word_is_gone_from_the_files_too(tmp_path):
    s = Store(tmp_path / "s.db")
    s.add_word("Xyloclinic")
    s.db.execute("PRAGMA secure_delete=ON")
    s.delete_word(s.words()[0]["id"])
    assert not any(b"Xyloclinic" in f.read_bytes() for f in tmp_path.iterdir())


def test_a_dictionary_from_0_1_is_upgraded(tmp_path):
    import sqlite3
    c = sqlite3.connect(tmp_path / "s.db")
    c.execute("CREATE TABLE dictionary(id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE, sounds TEXT NOT NULL DEFAULT '')")
    c.execute("INSERT INTO dictionary(word,sounds) VALUES('Cloudflare','cloud flair')")
    c.commit()
    c.close()
    assert Store(tmp_path / "s.db").personal().fix("the cloud flair tunnel")[0] == "the Cloudflare tunnel"


def test_a_closed_session_can_be_picked_up_again():
    s = Store(":memory:")
    for words, folder in (("Look at the parser", "/w/site"), ("Unrelated", ""), ("Now fix the tests", "/w/site"), ("Other project", "/w/site_two"), ("Ship it", "/w/site")):
        s.add(words, words, "ghostty", 2, 1, True, True, folder)
    s.db.execute("UPDATE history SET ts=ts-90000 WHERE id=1")  # yesterday: a session of its own
    got = s.sessions("/w/site")
    assert [[x["text"] for x in g["said"]] for g in got] == [["Now fix the tests", "Ship it"], ["Look at the parser"]]
    assert len(s.sessions()) == 3 and got[0]["name"] == "site"
    recap = s.recap(got[0])
    assert "1. (" in recap and recap.index("fix the tests") < recap.index("Ship it") and "Unrelated" not in recap


def test_the_sounds_are_soft():
    import numpy as np

    from sotto import sounds
    for style in ("felt", "drop", "wood"):
        for name in ("start", "stop"):
            x = sounds.render(style, name)
            power = np.abs(np.fft.rfft(x)) ** 2
            hz = np.fft.rfftfreq(len(x), 1 / 48000)
            assert (power * hz).sum() / power.sum() < 520, "low pitched"
            assert np.abs(x).max() < 0.1 and abs(x[0]) < 1e-3 and abs(x[-1]) < 1e-3 and len(x) < 0.45 * 48000, "quiet, short, no clicks"


def test_a_list_from_another_app_joins_what_is_there():
    s = Store(":memory:")
    s.add_word("Kubernetes", "cuban eighties")
    got = s.bring("cooper netties -> Kubernetes\nPriya\nbtw -> by the way")
    assert str(got) == "2 words and 1 snippet"
    assert [(w["word"], w["sounds"]) for w in s.words()] == [("Kubernetes", "cuban eighties, cooper netties"), ("Priya", "")]
    assert s.personal().fix("ask pria about cooper netties")[0] == "ask Priya about Kubernetes"
    s.bring("cooper netties -> Kubernetes\nPriya\nbtw -> by the way")
    assert len(s.words()) == 2 and s.words()[0]["sounds"] == "cuban eighties, cooper netties", "bringing it twice changes nothing"


def test_no_recording_gets_the_number_of_one_that_was_deleted(tmp_path):
    s = Store(tmp_path / "s.db")
    a, b = s.new_note(), s.new_note()
    s.delete_note(b)
    c = s.new_note()
    assert (a, b, c) == (1, 2, 3)
    s.db.execute("DELETE FROM notes")  # an earlier LibreWispr deletes like this, and then takes the next number itself
    s.db.execute("INSERT INTO notes(started) VALUES(5)")
    s.db.commit()
    s = Store(tmp_path / "s.db")
    assert [n["id"] for n in s.notes()] == [1] and s.new_note() == 4


def test_a_recording_is_named_after_what_it_is_about():
    from sotto.store import opening
    assert opening("Notes for the shed. We need two more sheets of plywood.") == ("Notes for the shed", "We need two more sheets of plywood.")
    assert opening("Okay, today is about sedimentary rock and how you can read it.") == ("Okay, today is about sedimentary rock and\u2026", "how you can read it.")
    assert opening("Okay. So what is a river? It's water.") == ("Okay. So what is a river?", "It's water.")  # one word is no name
    assert opening("Call the plumber") == ("Call the plumber", "") and opening("") == ("", "")
    s = Store(":memory:")
    said = "Okay, today is about sedimentary rock and how you can read a river's history from it."
    n = s.new_note()
    s.add_part(n, 0, 0, said, said)
    first = s.notes()[0]
    assert first["name"] == "Okay, today is about sedimentary rock and\u2026" and first["preview"].startswith("how you can read")
    s.set_note(n, written="Fast water carries big grains.\n\n### Reading a river's history (0:00)\n\n- Big grains need fast water.")
    assert s.notes()[0]["name"] == "Reading a river's history" and s.notes()[0]["preview"] == said
    s.set_note(n, title="Geology 3")
    assert s.notes()[0]["name"] == "Geology 3" and s.notes()[0]["preview"] == said


def test_what_was_deleted_is_in_no_file(tmp_path):
    """Neither in the database nor in the log beside it."""
    def anywhere(what):
        return sum(f.read_bytes().count(what.encode()) for f in tmp_path.iterdir() if f.is_file())
    s = Store(tmp_path / "sotto.db")
    s.add_snippet("my door", "Code 4711 Xylophon")
    s.delete_snippet(s.snippets()[0]["id"])
    assert anywhere("Xylophon") == 0
    s.add_night([Habit("Quabbel", "Quibbel", ("other",), 3)], [], [], 5, 9, 1, 0)
    s.add_word("Halloran")
    s.learn_use("The Zebulonic parts are here.")
    s.add("x", "The Zebulonic parts are here.", "", 3, 500, True, True)
    s.delete_habit("Quabbel", "Quibbel")
    s.forget_learned()  # what was deleted is remembered until then, or it would be learned again
    assert anywhere("Quabbel") == 0 and anywhere("Halloran")
    s.learn_use("The Zebulonic parts are here.")
    s.delete_history()
    assert anywhere("Zebulonic") == 0


def test_somebody_who_reads_doesnt_hold_up_deleting(tmp_path):
    s = Store(tmp_path / "sotto.db")
    s.add_snippet("my door", "Code 4711")
    reader = Store(tmp_path / "sotto.db").db
    reader.execute("BEGIN")
    reader.execute("SELECT * FROM snippets").fetchall()
    begun = time.monotonic()
    s.delete_snippet(1)
    assert time.monotonic() - begun < 2 and not memory.wiped  # it was 5 s
    reader.execute("COMMIT")
    memory.wipe(s.db)
    assert memory.wiped and s.db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_the_data_folder_may_move(tmp_path):
    """To a computer where the user has another name, or from Windows."""
    s = Store(":memory:")
    for f in ("untranscribed/1.wav", "untranscribed/2.wav", "recordings/3/slide-1.png"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_bytes(b"x")
    s.add_failed("", 1, "The server was away", "/home/sam/.local/share/sotto/untranscribed/1.wav")
    s.add_failed("", 1, "The server was away", r"C:\Users\Sam\AppData\Local\Sotto\untranscribed\2.wav")
    s.add_failed("", 1, "The server was away", "/home/sam/.local/share/sotto/untranscribed/gone.wav")
    s.set_slide(s.new_note(), 1, 4.0, "/home/sam/.local/share/sotto/recordings/3/slide-1.png")
    s.come_home(tmp_path)
    assert s.kept_audio() == {str(tmp_path / "untranscribed/1.wav"), str(tmp_path / "untranscribed/2.wav"), "/home/sam/.local/share/sotto/untranscribed/gone.wav"}
    assert s.slides(1)[0]["picture"] == str(tmp_path / "recordings/3/slide-1.png")


def test_a_damaged_database_isnt_kept_open(tmp_path, monkeypatch):
    """Windows moves no file that is open, so it couldn't be put aside."""
    closed, connect = [], sqlite3.connect

    class Seen(sqlite3.Connection):
        def close(self):
            closed.append(1)
            super().close()
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: connect(*a, **{**k, "factory": Seen}))
    (tmp_path / "x.db").write_bytes(b"This is no database at all. " * 400)
    with pytest.raises(sqlite3.DatabaseError):
        Store(tmp_path / "x.db")
    assert closed
