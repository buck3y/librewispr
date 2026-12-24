"""Finding: the index follows what is stored, by itself, and forgets what is deleted."""
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import pytest

from sotto import memory, when
from sotto.memory import Memory, plain
from sotto.store import Store

NOW = datetime(2026, 12, 21, 10).timestamp()  # a Monday


@pytest.fixture
def kept(tmp_path):
    s = Store(tmp_path / "sotto.db")
    m = Memory(tmp_path / "sotto.db")
    yield s, m
    m.close()


def say(s, text, at="2026-12-01 09:00", app="Slack", folder=""):
    s.add(text, text, app, 3, 1, True, True, folder)
    with s.db:
        s.db.execute("UPDATE history SET ts=? WHERE id=(SELECT MAX(id) FROM history)", (datetime.fromisoformat(at).timestamp(),))


def record(s, title, kind, at, *parts, written=""):
    n = s.new_note(kind)
    for i, (start, text) in enumerate(parts):
        s.add_part(n, i, start, text, text)
    s.set_note(n, title=title, written=written)
    with s.db:
        s.db.execute("UPDATE notes SET started=? WHERE id=?", (datetime.fromisoformat(at).timestamp(), n))
    return n


def found(m, s, question, **more):
    return [x.text for x in m.find(question, s.personal(), now=NOW, **more).moments]


def test_new_changed_and_deleted_entries(kept):
    s, m = kept
    say(s, "The spare key is with Mrs. Halloran")
    assert found(m, s, "Who has the spare key?") == ["The spare key is with Mrs. Halloran"]
    s.edit_history(s.history()[0]["id"], "The spare key is under the blue pot", learn=False)
    assert found(m, s, "key") == ["The spare key is under the blue pot"] and not found(m, s, "Halloran")
    s.delete_history(s.history()[0]["id"])
    assert not found(m, s, "key")
    assert m.db.execute("SELECT COUNT(*) FROM said").fetchone()[0] == 0


def test_a_recording_with_its_notes_and_slides(kept):
    s, m = kept
    n = record(s, "Kelp forests", "lecture", "2026-09-21 18:00", (0, "Welcome back"), (270, "It holds on with a holdfast"), written="All about kelp.\n\n### Urchins (35:44)\n\n- They eat the forest\n")
    s.set_slide(n, 1, 300, "/nowhere.jpg", "# Giant kelp\nHalf a metre a day")
    got = m.find("holdfast", now=NOW).moments[0]
    assert (got.source, got.ref, got.n, got.start, got.title) == ("parts", n, 1, 270, "Kelp forests")
    got = m.find("what eats the forest", now=NOW).moments[0]
    assert (got.source, got.heading, got.start) == ("notes", "Urchins", 35 * 60 + 44)
    assert m.find("half a metre", now=NOW).moments[0].source == "slides"
    s.delete_note(n)
    assert not m.find("kelp", now=NOW).moments


def test_writing_an_entry_again_is_never_refused(kept):
    """Whatever a statement says about conflicts must not reach the list of what is new."""
    s, m = kept
    n = record(s, "Kelp", "lecture", "2026-09-21 18:00", (0, "Welcome"))
    for how in ("INSERT OR REPLACE INTO slides(note, n, start, picture, text) VALUES(?,1,0,'', ?)", "INSERT INTO slides(note, n, start, picture, text) VALUES(?,1,0,'', ?) ON CONFLICT(note, n) DO UPDATE SET text=excluded.text",
                "INSERT OR ABORT INTO slides(note, n, start, picture, text) SELECT ?, 2 + COUNT(*), 0, '', ? FROM slides"):
        for words in ("Fast water", "Fast water, slow water"):
            with s.db:
                s.db.execute(how, (n, words))
    with s.db:
        s.db.execute("UPDATE OR ABORT slides SET text='Slow rivers' WHERE n=1")
    assert found(m, s, "slow rivers")[0] == "Slow rivers"


def test_deleted_words_are_gone_from_the_files(tmp_path):
    path = tmp_path / "sotto.db"
    s, m = Store(path), Memory(path)
    for i in range(700):
        say(s, f"Note number {i} about the xylophone", "2026-01-05 09:00")
    say(s, "The zeppelin leaves at nine", "2026-12-01 09:00")
    record(s, "Balalaika", "talk", "2026-01-06 09:00", (0, "Tune the balalaika"))
    m.refresh()

    def there(word):
        return any(word in f.read_bytes().lower() for f in tmp_path.iterdir())
    assert there(b"xylophone") and there(b"zeppelin") and there(b"balalaika")
    s.prune(int((time.time() - datetime(2026, 6, 1).timestamp()) / 86400))  # "delete after N days"
    assert not there(b"xylophone") and not there(b"balalaika") and there(b"zeppelin")
    assert found(m, s, "when does the zeppelin leave")
    s.delete_history(s.history()[0]["id"])
    assert not there(b"zeppelin")


@pytest.mark.parametrize("question", ["What did they say about the comet?", "What was today's lecture about?", "What was said about the comet today?", "the last lecture"])
def test_a_long_file_that_was_just_imported(kept, question):
    """Its first minute counts as said when it was imported, so most of it seems to be still to come."""
    s, m = kept
    n = s.new_note("lecture")
    s.add_part(n, 0, 0, "x", "Welcome to the observatory")
    s.add_part(n, 1000, 100, "x", "The comet comes back in seventy-six years")
    s.set_note(n, title="Astronomy", seconds=5400, written="### The comet (1:40)\n\nBack in 76 years")
    assert {x.start for x in m.find(question).moments} >= {100}


@pytest.mark.parametrize("question", ["What was the last lecture about?", "Worum ging es in der letzten Vorlesung?", "¿De qué fue la última clase?", "上次讲座讲了什么？", "What did she say about reefs in the last lecture?"])
def test_the_last_one_of_its_kind(kept, question):
    s, m = kept
    record(s, "Tides", "lecture", "2026-09-14 18:00", (0, "Neap tides are weak"))
    record(s, "Corals", "lecture", "2026-10-05 18:00", (0, "A reef is built by polyps"))
    record(s, "Roadmap", "meeting", "2026-12-08 14:00", (0, "Holidays come first"))
    say(s, "Read the last lecture again before the exam", "2026-10-20 09:00")
    assert m.find(question, now=NOW).moments[0].title == "Corals"
    assert m.find(question, now=datetime(2026, 9, 20).timestamp()).moments[0].title == "Tides"


def test_private_can_be_switched_again_and_again(kept):
    """No agent gets it while it's private. The person finds it all the time. The column may count the switches: odd is private."""
    s, m = kept
    n = record(s, "Doctor", "meeting", "2026-12-01 09:00", (0, "The thyroid needs another test"), written="### Thyroid (0:00)\n\nAnother test")

    def for_an_agent() -> bool:
        assert m.find("What about the thyroid?", now=NOW).moments
        return bool(m.find("What about the thyroid?", now=NOW, for_agent=True).moments)
    assert for_an_agent()
    for private in (1, 0, 1, 0, 1):
        s.set_note(n, private=private)
        assert for_an_agent() != bool(private)
    s.delete_note(n)
    n = record(s, "Doctor", "meeting", "2026-12-01 09:00", (0, "The thyroid needs another test"))
    for count in range(1, 6):
        s.set_note(n, private=count)
        assert for_an_agent() != bool(count % 2), count


def test_what_was_changed_is_gone_too(tmp_path):
    """A name that was wrong, and a sentence that was corrected."""
    s, m = Store(tmp_path / "sotto.db"), Memory(tmp_path / "sotto.db")
    n = record(s, "Orchestra", "meeting", "2026-12-01 09:00")
    s.add_part(n, 1000, 0, "x", "Tune the balalaika first, it takes half an hour in the cold", who="s1")
    s.add_part(n, 2000, 9, "x", "And then the xylophone, which nobody has touched since the summer", who="s2")
    s.name_speaker(n, "s2", "Theodora")
    assert m.find("Theodora", now=NOW).moments and m.find("balalaika", now=NOW).moments
    s.name_speaker(n, "s2", "Dana")
    s.set_part(n, 1000, "Tune the banjo first, it takes half an hour in the cold")
    assert m.find("banjo", now=NOW).moments and not m.find("Theodora", now=NOW).moments
    assert not m.db.execute("SELECT 1 FROM vocabulary WHERE term IN ('theodora', 'balalaika')").fetchone()
    memory.wipe(s.db)
    files = b"".join(f.read_bytes().lower() for f in tmp_path.iterdir())
    assert b"theodora" not in files and b"balalaika" not in files
    m.close()


def test_deleting_right_after_the_index_was_made_again(tmp_path):
    """Another connection has thrown the tables away and made them again. SQLite notices that only while it deletes, and used to say "no such table: notes"."""
    s = Store(tmp_path / "sotto.db")
    m = Memory(tmp_path / "sotto.db")
    for delete in (s.delete_note, lambda n: s.drop_slide(n, 1), lambda n: s.delete_history(s.history()[0]["id"])):
        say(s, "The zeppelin leaves at nine")
        n = record(s, "Tides", "lecture", "2026-09-14 18:00", (0, "Neap tides are weak"))
        s.set_slide(n, 1, 0, "0001.jpg", "Spring tides")
        m.db.execute("CREATE TABLE another(x)")  # as sync does with its triggers
        m.db.execute("DROP TABLE another")
        assert s.notes()
        m.rebuild()
        delete(n)
    s.db.close()


def test_it_can_be_made_again_from_what_is_stored(kept):
    s, m = kept
    say(s, "Tyres are 205/55 R16")
    record(s, "Tides", "lecture", "2026-09-14 18:00", (0, "Neap tides are weak"), written="### Tides (0:10)\n\nSpring and neap")
    m.refresh()
    before = m.db.execute("SELECT source, ref, n, ts, kind, place FROM moments ORDER BY 1, 2, 3").fetchall()
    m.db.execute("DELETE FROM said")  # broken
    assert not found(m, s, "neap tides")
    m.rebuild()
    m.refresh()
    assert [tuple(r) for r in m.db.execute("SELECT source, ref, n, ts, kind, place FROM moments ORDER BY 1, 2, 3")] == [tuple(r) for r in before] and found(m, s, "neap tides")


def test_a_damaged_index_is_made_again(kept):
    s, m = kept
    for i in range(50):
        say(s, f"Barnacles sit high, number {i}")
    assert found(m, s, "barnacles")
    m.db.execute("PRAGMA writable_schema=ON")
    m.db.execute("UPDATE said_data SET block=x'ffff' WHERE id>10")
    with pytest.raises(sqlite3.DatabaseError):
        m.db.execute("SELECT rowid, bm25(said) FROM said WHERE said MATCH 'barnacles'").fetchall()
    assert len(found(m, s, "barnacles")) == 10 and len(s.history()) == 50


def test_what_is_switched_off_is_not_in_the_index(tmp_path):
    kinds = ["dictation", "agent", "recording"]
    s, m = Store(tmp_path / "sotto.db"), Memory(tmp_path / "sotto.db", lambda: kinds)
    say(s, "Hetzner costs seven euros")
    say(s, "Move everything to Hetzner", app="ghostty", folder="/code/api")
    record(s, "Servers", "meeting", "2026-09-01 10:00", (0, "Hetzner is cheaper"))
    assert len(found(m, s, "Hetzner")) == 3
    kinds.remove("agent")
    assert found(m, s, "Hetzner") and "Move everything to Hetzner" not in found(m, s, "Hetzner")
    kinds[:] = ["agent"]
    assert found(m, s, "Hetzner") == ["Move everything to Hetzner"]
    assert m.db.execute("SELECT COUNT(*) FROM said").fetchone()[0] == 1
    kinds[:] = []
    assert not found(m, s, "Hetzner") and len(s.history()) == 2


def test_an_older_sotto_can_go_on_writing(kept):
    """It knows nothing of the index, but the triggers are in the database."""
    s, m = kept
    m.refresh()
    with sqlite3.connect(m.db.execute("PRAGMA database_list").fetchone()["file"]) as old:
        old.execute("INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms) VALUES(?,?,?,?,1,1,1)", (NOW - 60, "x", "Buy lemons", "Slack"))
    assert found(m, s, "lemons") == ["Buy lemons"]
    with sqlite3.connect(m.db.execute("PRAGMA database_list").fetchone()["file"]) as old:
        old.execute("DELETE FROM history")
    assert not found(m, s, "lemons")


def test_what_was_said_on_a_day_is_found_without_its_words(kept):
    s, m = kept
    say(s, "Add a monthly report, one line for each category", "2026-07-27 10:00", "ghostty", "/code/ledger")
    say(s, "Could you ask them for the report?", "2026-11-07 10:00")
    assert found(m, s, "What did I ask for in the ledger project on July 27?") == ["Add a monthly report, one line for each category"]


def test_mishearings_are_the_same_word(kept):
    s, m = kept
    s.add_word("Hetzner", "hats ner")
    say(s, "The server at hats ner gets a second disk")
    assert found(m, s, "How big is the disk at Hetzner?") and found(m, s, "the disk at hats ner")
    say(s, "Prianka wants the statements")  # not in the dictionary, and spelled another way
    assert "Prianka wants the statements" in found(m, s, "What does Priyanka want?")


def test_time_place_and_kind(kept):
    s, m = kept
    for at, text in (("2026-12-20 18:00", "The launch went well"), ("2026-12-09 09:00", "The launch is on the way"), ("2026-06-01 09:00", "A launch in summer")):
        say(s, text, at)
    say(s, "Sessions last 14 days", "2026-10-28 09:00", "ghostty", "/code/tidepool-api")
    say(s, "Two sessions of yoga", "2026-10-29 09:00")
    record(s, "Light in the deep sea", "lecture", "2026-12-20 18:00", (0, "Animals make their own light"))
    record(s, "Budget", "meeting", "2026-12-20 11:00", (0, "We have to save"))
    assert found(m, s, "What did I say about the launch yesterday?") == ["The launch went well"]
    assert found(m, s, "What did I say about the launch in June?")[0] == "A launch in summer"
    assert found(m, s, "What was yesterday's lecture about?") == ["Animals make their own light"]
    assert found(m, s, "What did I tell the api project about sessions?")[0] == "Sessions last 14 days"


@pytest.mark.parametrize("said, question", [
    ("Wir haben den Preis auf zwölf Euro festgelegt", "Was war mit den Preisen?"), ("我们决定把价格定在十二美元", "价格是多少"), ("会議は金曜日に変更されました", "会議はいつですか"), ("회의는 금요일로 옮겼습니다", "회의 언제야"),
    ("الاجتماع يوم الجمعة في المكتب", "متى الاجتماع؟"), ("La réunion est déplacée à vendredi", "C'est quand, les réunions ?"), ("Η συνάντηση είναι την Παρασκευή", "Πότε είναι η συνάντηση;"), ("Cuộc họp chuyển sang thứ sáu", "Khi nào họp?"),
    ("Spotkanie przeniesione na piątek", "Kiedy jest spotkanie?"), ("A reunião foi mudada para sexta", "Quando é a reunião?"), ("La riunione è spostata a venerdì", "Quando è la riunione?"), ("De vergadering is op vrijdag", "Wanneer is de vergadering?"),
    ("El médico cambió la cita al viernes", "¿Cuándo es la cita?"), ("Fix the readSelection function", "read selection")])
def test_every_language(kept, said, question):
    s, m = kept
    say(s, "Something else entirely about bicycles")
    say(s, said)
    assert found(m, s, question)[0] == said


def test_later_statements_are_among_the_found(kept):
    s, m = kept
    for i in range(40):
        say(s, f"The price, the price, what about the price of plan {i}", f"2026-07-{i % 28 + 1:02} 09:00")
    say(s, "Okay, the price is twelve from now on", "2026-12-02 09:00")
    assert "Okay, the price is twelve from now on" in found(m, s, "What is the price?")


@pytest.mark.parametrize("question, first, last, sure", [
    ("What was yesterday's lecture about?", "2026-12-20", "2026-12-20", True), ("What did we decide last week?", "2026-12-13", "2026-12-20", True), ("what did we say in March", "2026-03-01", "2026-03-31", True),
    ("What is due on Friday?", "2026-12-18", "2026-12-18", False), ("three days ago", "2026-12-18", "2026-12-18", True), ("What did I say on October 3?", "2026-10-03", "2026-10-03", True), ("vor zwei Wochen", "2026-12-06", "2026-12-13", True),
    ("im März", "2026-03-01", "2026-03-31", False), ("il y a trois jours", "2026-12-18", "2026-12-18", True), ("昨天说了什么", "2026-12-20", "2026-12-20", True), ("3月の会議", "2026-03-01", "2026-03-31", False), ("지난주", "2026-12-13", "2026-12-20", True),
    ("wczoraj", "2026-12-20", "2026-12-20", True), ("χθες", "2026-12-20", "2026-12-20", True), ("أمس", "2026-12-20", "2026-12-20", True), ("tuần trước", "2026-12-13", "2026-12-20", True), ("What did I say in the last two weeks?", "2026-12-06", "2026-12-21", True)])
def test_when(question, first, last, sure):
    s = when.find(question, NOW)
    assert (f"{datetime.fromtimestamp(s.start):%Y-%m-%d}", f"{datetime.fromtimestamp(s.end - 1):%Y-%m-%d}", s.sure) == (first, last, sure)


@pytest.mark.parametrize("question", ["May I ask who has the key?", "the major problem", "What are we going to do?", "goal for the summer", "when does it start"])
def test_no_time(question):
    assert when.find(question, NOW) is None


@pytest.mark.parametrize("question, text, holds", [
    ("What did the lecturer say about dolphins?", "The octopus is colour blind, the lecturer said", False),
    ("When is Jonas getting married?", "So the wedding is in Porto now, not in Lisbon", False),
    ("When is Lena getting married?", "So the wedding is in Porto now, not in Lisbon", True),   # elsewhere she says so
    ("What did we decide about an app for the Apple Watch?", "No phone app, the website is enough", False),
    ("What did we decide about the price?", "Twelve dollars a month", True), ("What does Hetzner cost?", "The box at hats ner is seven euros a month", True), ("Wo ist die Hochzeit?", "The wedding is in Porto", True)])
def test_what_an_answer_can_come_from(kept, question, text, holds):
    s, m = kept
    s.add_word("Hetzner", "hats ner")
    others = ["Lena is getting married in Lisbon", "The dolphins class is full", "Jonas looks after the payments", "The price is nine dollars", text]
    for x in others:
        say(s, x)
    assert m.find(question, s.personal(), now=NOW).query.holds(text, others) == holds


@pytest.mark.parametrize("question, answer, holds", [
    ("What did we decide about the cookie banner?", "You took the cookie banner down", False), ("What did we decide about the banner?", "You took the banner down", True),
    ("When does the shop open in the morning?", "The shop opens in the morning on October 20", False), ("When does the shop open?", "It opens on October 20", True)])
def test_a_word_that_is_only_copied_from_the_question(kept, question, answer, holds):
    s, m = kept
    text = "Take the banner down, the shop will open on October 20"
    for x in (text, "Mornings are best for the plumber", *(f"Something else, number {i}" for i in range(30))):
        say(s, x)
    assert m.find(question, s.personal(), now=NOW).query.holds(text, [], answer) == holds


def test_a_rare_name_counts_more_than_what_is_said_of_everything(kept):
    s, m = kept
    for i in range(60):
        say(s, f"Nothing much today, number {i}", "2026-07-01 09:00")
    for i in range(8):
        say(s, f"The plan costs {i} dollars, that is the cost", f"2026-08-0{i + 1} 09:00")
    say(s, "The new box at Hetzner costs seven euros", "2026-09-09 09:00")
    say(s, "Hetzner has moved", "2026-09-10 09:00")
    assert all("Hetzner" in x for x in found(m, s, "What does Hetzner cost?"))
    say(s, "Lena is getting married in Lisbon", "2026-07-20 09:00")
    say(s, "The wedding is in Porto now", "2026-09-20 09:00")
    assert "The wedding is in Porto now" in found(m, s, "Where is Lena's wedding?")


def test_little_words_alone_find_nothing(kept):
    s, m = kept
    say(s, "I'm going to get the bread")
    assert not found(m, s, "Who is going to the opera?") and found(m, s, "What did I say about the bread?")


def test_plain():
    assert plain("Fröhliche Straße, $1,450!") == "frohliche strasse dollar 1 450" and plain("read_selection readSelection") == "read selection readselection read selection" and plain("价格12元") == "价 格 12 元"


def test_without_full_text_search(monkeypatch, tmp_path):
    monkeypatch.setattr(memory, "SCHEMA", "CREATE VIRTUAL TABLE IF NOT EXISTS said USING fts9(words)")
    s = Store(tmp_path / "sotto.db")
    say(s, "Still here")
    assert s.history() and Memory(tmp_path / "sotto.db").find("here").moments == [] and "no full-text search" in Memory(tmp_path / "sotto.db").trouble
    s.delete_history()


def test_many_entries_are_quick(tmp_path):
    s, m = Store(tmp_path / "sotto.db"), Memory(tmp_path / "sotto.db")
    words = (Path(memory.__file__).parent / "data/common-en.txt").read_text().split()
    with s.db:
        s.db.executemany("INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms) VALUES(?,'',?,'Slack',1,1,1)", ((NOW - i * 900, " ".join(words[(i * 7 + k * k * 13) % 9000] for k in range(25))) for i in range(20000)))
    say(s, "The spare key is with Mrs. Halloran")
    m.refresh()
    begun = time.perf_counter()
    for _ in range(5):
        assert found(m, s, "Who has the spare key?")[0] == "The spare key is with Mrs. Halloran"
    assert (time.perf_counter() - begun) / 5 < 0.25  # about 0.01 on a laptop; test machines are slow


def test_you_and_the_call(kept):
    """In a captured call the two sides are heard apart, and an answer has to know which is which."""
    from sotto.recall import Recall, _shown, as_data, excerpt
    s, m = kept
    n = record(s, "Call with Harbour", "meeting", "2026-12-18 09:00")
    s.add_part(n, 0, 0, "x", "When can you deliver?", who="call")
    s.add_part(n, 1, 9, "x", "The timetables are ready on Friday", who="you")
    got = m.find("When are the timetables ready?", now=NOW).moments[0]
    assert (got.who, got.said) == ("You", "You: The timetables are ready on Friday") and excerpt(got).startswith("You: ")
    text = Recall(None, m).passages([got], set())[0][1]
    assert text == "Call: When can you deliver? You: The timetables are ready on Friday" and '"You" is the person who asks' in _shown(got)
    from sotto.recall import Answer
    assert as_data(Answer("?", sources=[got]))["sources"][0]["who"] == "You"


def test_somebody_with_a_name(kept):
    """Voices that were told apart get names later, here or on another device. From then on they are found by them, and the notes say them too."""
    from sotto.recall import Recall
    s, m = kept
    n = record(s, "Weekly", "meeting", "2026-12-18 09:00")
    for i, (who, words) in enumerate((("s1", "Shall we talk about how much the printer is allowed to cost this time?"), ("s2", "Not more than four hundred euros, everything included, I would say."), ("you", "Agreed."))):
        s.add_part(n, (i + 1) * 1000, i * 9, words, words, who=who)  # numbers with gaps, as pieces are cut where the speaker changes
    s.set_note(n, written="### Printer\n\nSpeaker 2 set the limit at four hundred euros.")
    got = m.find("How much is the printer allowed to cost?", now=NOW).moments
    assert {x.who for x in got if x.source == "parts"} >= {"Speaker 1"}
    asked = next(x for x in got if x.who == "Speaker 1")
    assert [x.who for x in m.shelf.around(asked)] == ["Speaker 1", "Speaker 2", "You"]
    assert "Speaker 2: Not more than four hundred" in Recall(None, m).passages([asked], set())[0][1]
    assert not any(x.who == "Speaker 2" for x in m.find("What did Priya say?", now=NOW).moments)
    s.name_speaker(n, "s2", "Priya")
    m.refresh()
    got = m.find("What did Priya say about the money?", now=NOW).moments
    assert got[0].who == "Priya" and any(x.source == "notes" and "Priya set the limit" in x.text for x in got)


def test_notes_with_the_time_of_day(kept):
    s, m = kept
    record(s, "Standup", "meeting", "2026-12-18 14:00", (0, "Hello"), written="Short one.\n\n### Release (2:05 PM)\n\n- Ship on Tuesday")
    got = next(x for x in m.find("When do we ship the release?", now=NOW).moments if x.source == "notes")
    assert (got.heading, got.start) == ("Release", 300)
