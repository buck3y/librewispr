"""Asking in the app: Home's search box, the card, and the links to where it was said."""
import re
import threading
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtQml import QQmlApplicationEngine

from sotto import app, asking, recall
from sotto.client import Client
from sotto.engine import Engine
from tests.test_memory import record, say
from tests.test_recall import Model, citing


@pytest.fixture
def life(window, monkeypatch):
    monkeypatch.setattr(Client, "writer", property(lambda c: "builtin"))
    monkeypatch.setattr(Client, "warm_writer", lambda c, m: None)
    w = window()
    for i in range(30):
        say(w.store, f"Nothing to see here, number {i}", f"2026-07-23 {9 + i // 6:02}:{i % 6 * 10:02}")
    say(w.store, "The spare key is with Mrs. Halloran", "2026-07-23 08:40", "WhatsApp")
    w.note = record(w.store, "Pricing, second round", "meeting", "2026-09-01 15:00", *((i * 60, f"We went on about the matter for a while, part {i}. " * 6) for i in range(12)), (840, "Then twelve dollars a month."),
                    written="Costs and prices.\n\n" + "\n\n".join(f"### Topic {i} ({i}:00)\n\n- A line" for i in range(14)) + "\n\n### Price (14:00)\n\n- **$12**, all agreed")
    w.hub.dataChanged.emit()
    w.wait()
    return w


def named(w, name):
    return next((c for c in w.items() if c.objectName() == name), None)


def in_view(w, item):
    y = item.mapToScene(QPointF(0, 0)).y()
    return 40 < y < w.win.height() - 30


def type_question(w, words):
    w.page(0)
    named(w, "search").forceActiveFocus()
    w.type(words)


def test_words_filter_and_a_question_gets_an_answer(life):
    w = life
    w.client.ask = Model("Mrs. Halloran has the spare key [1].")
    type_question(w, "Halloran")
    assert w.wait(lambda: w.hub._rows.count == 1, 1) and w.asking.home["stage"] == ""
    w.press(Qt.Key.Key_Escape)
    type_question(w, "who has the spare key")
    assert w.hub._rows.count > 30 and w.asking.home["stage"] == "" and not w.client.ask.asked, "nothing is asked before Enter"
    assert any("Press Enter to ask" in str(c.property("text")) and "on this computer" in c.property("text") for c in w.items())
    w.press(Qt.Key.Key_Return)
    assert w.wait(lambda: w.asking.home["stage"] == "done", 5)
    assert named(w, "homeAnswer").property("text") == "Mrs. Halloran has the spare key."
    assert w.asking.home["by"] == "Written on this computer"
    w.press(Qt.Key.Key_Escape)
    assert w.asking.home["stage"] == "" and w.win.isVisible() and w.complaints == []


def test_a_link_opens_the_day_of_a_dictation(life):
    w = life
    w.client.ask = Model("Mrs. Halloran has the spare key [1].")
    type_question(w, "who has the spare key?")
    assert w.wait(lambda: w.asking.home["stage"] == "done", 5), "a question mark is enough"
    w.asking.open(False, 0)
    assert w.wait(lambda: named(w, "moment") is not None and in_view(w, named(w, "moment")), 3)
    assert "Halloran" in named(w, "moment").property("modelData")["text"] and w.hub._rows.count == 31
    w.asking.ask("")
    named(w, "search").setProperty("text", "")
    w.press(Qt.Key.Key_Escape)
    assert w.hub.shownDay == "" and named(w, "moment") is None and w.win.isVisible()


def test_a_link_opens_a_recording_at_that_moment(life):
    w = life
    w.hub.showMoment("parts", w.note, 12)
    assert w.wait(lambda: named(w, "moment") is not None and in_view(w, named(w, "moment")), 3)
    assert named(w, "moment").property("modelData")["at"] == "14:00" and w.win.property("recording") == w.note
    page = named(w, "recordingsPage")
    w.hub.showMoment("notes", w.note, 15)
    assert w.wait(lambda: page.property("tab") == "notes" and page.property("contentY") > 300, 3), "the notes open at their heading"
    w.hub.openRecording.emit(w.note)
    w.page(0)
    w.hub.openPage.emit("models")
    w.wait()
    assert w.win.property("page") == 5 and w.complaints == []


def test_what_is_deleted_is_not_on_the_screen_any_more(life):
    w = life
    w.client.ask = Model("Mrs. Halloran has the spare key [1].")
    type_question(w, "who has the spare key?")
    assert w.wait(lambda: w.asking.home["stage"] == "done", 5)
    w.hub.deleteEntry(next(h["id"] for h in w.store.history(limit=99) if "Halloran" in h["text"]))
    assert w.asking.home["stage"] == "" and w.asking.recall.talk == []


def test_switches(life):
    w = life
    assert w.asking.searched == "Searches your dictations, recordings and work with agents, on this computer."
    w.hub.set("memory_recordings", False)
    w.hub.set("memory_agents", False)
    w.asking.apply_config()
    assert w.asking.searched == "Searches your dictations, on this computer."
    assert not any(m.recorded for m in w.asking.recall.search("twelve dollars").moments)
    w.hub.set("memory_dictations", False)
    assert "nothing to search" in w.asking.searched
    w.config.data.update(llm_source="server", llm_url="https://api.openai.com/v1", llm_model="x")


def test_reading_aloud_is_only_offered_with_a_voice(life):
    w = life
    assert not w.asking.canSpeak
    w.page(6)
    assert w.wait(lambda: w.asking.canSpeak, 3) and w.find("Read answers aloud").isVisible() and w.complaints == []


def test_what_is_deleted_leaves_the_screen_and_the_voice(life, monkeypatch):
    """Also the passages that are shown while the model is still reading."""
    w, spoken = life, []
    monkeypatch.setattr(asking.aloud, "hush", lambda: spoken.append("hush"))
    go = threading.Event()
    w.client.ask = lambda messages, limit, cut=False: "NOT FOUND" if go.wait(10) else ""
    w.asking.ask("What did we decide about pricing?")
    assert w.wait(lambda: w.asking.home["sources"], 5) and w.asking.home["stage"] == "looking"
    spoken.clear()
    w.store.delete_note(w.note)
    w.hub.deleted.emit()
    assert not w.asking.home["sources"] and w.asking.home["stage"] == "looking" and spoken == ["hush"]
    go.set()
    assert w.wait(lambda: w.asking.home["stage"] == "done", 5) and not any("Pricing" in s["label"] for s in w.asking.home["sources"])


def test_an_agent_never_takes_over_the_conversation_of_a_person(life):
    """The names under which programs ask are only names."""
    w = life
    got, here = [], SimpleNamespace(asking=w.asking, client=w.client, memory=w.asking.recall.memory, store=w.store, _askers={})
    w.store.set_note(w.note, private=1)
    w.client.ask = Model(*["NOT FOUND", "QUESTION: What did we decide about pricing?\nWORDS: dollars"] * 6)
    for do in ("recall", "ask_memory"):
        app.App._recall(here, {"do": do, "question": "What did we decide about pricing?" if do == "recall" else "And how much is that?", "who": "terminal 1", "write": do == "recall"}, got.append)
        assert w.wait(lambda: len(got) == 1 + (do != "recall"), 5)
    assert "twelve" in got[0]["text"] and "welve" not in got[1]["text"] and "Pricing" not in got[1]["text"]


def test_it_says_who_reads_the_passages(window, monkeypatch):
    w = window(llm_source="server", llm_url="https://api.openai.com/v1", llm_model="x")
    assert w.asking.writer.startswith("OpenAI writes it. It gets your question and up to 10 passages")
    a = recall.Answer("?", "Twelve.", True, [], [], "OpenAI", 7)
    assert w.asking._view(asking.Asked("done", "?", a))["by"] == "Written by OpenAI from 7 passages"


# --- by voice -----------------------------------------------------------------------------------------------------

def card(w):
    qml = QQmlApplicationEngine()
    for name in ("asking", "engine", "deck"):
        qml.rootContext().setContextProperty(name, getattr(w, name))
    qml.addImportPath(str(app.UI))
    said = []
    qml.warnings.connect(lambda found: said.extend(x.toString() for x in found))
    qml.load(str(app.UI / "AnswerCard.qml"))
    return qml, qml.rootObjects()[0], said


def test_a_question_out_loud(life, monkeypatch):
    w, spoken = life, []
    monkeypatch.setattr(asking.aloud, "say", spoken.append)
    w.client.ask = Model(citing("You settled on twelve dollars a month", "Then twelve"), "QUESTION: Who agreed to twelve dollars?\nWORDS: agreed", "NOT FOUND", "NOT FOUND")
    qml, window, complaints = card(w)
    w.engine.keys.ask_label = "Right Ctrl + ?"
    heard = w.asking.listen()
    w.wait()
    assert w.asking.card["stage"] == "listening" and window.isVisible()
    heard({"text": "What did we decide about pricing?"})
    assert w.wait(lambda: w.asking.card["stage"] == "done", 5) and w.asking.card["text"] == "You settled on twelve dollars a month."
    assert "at 14:00" in w.asking.card["sources"][0]["label"] and spoken == []
    w.config.data["read_aloud"] = True
    w.asking.listen()({"text": "And who agreed to that?"})
    assert w.wait(lambda: w.asking.card["stage"] == "done", 5) and w.asking.card["note"].startswith("I can't find that.") and spoken == ["I can't find that."]
    opened = []
    w.asking.opened.connect(lambda *a: opened.append(a))
    w.asking.open(True, 0)
    assert opened and w.asking.card["stage"] == "" and complaints == []
    w.asking.listen()({"error": "Cancelled"})
    assert w.asking.card["stage"] == ""


def test_type_it_here(life, monkeypatch):
    w, typed = life, []
    monkeypatch.setattr(w.engine, "paste_text", typed.append)
    w.client.ask = Model("Mrs. Halloran has it [1].")
    w.asking.listen()({"text": "Who has the spare key?"})
    assert w.wait(lambda: w.asking.card["stage"] == "done", 5)
    w.asking.typeIt()
    assert typed == ["Mrs. Halloran has it."] and w.asking.card["stage"] == ""


class Voice:
    """A session with a microphone that heard this much."""
    def __init__(self, spoke=False, quiet=0):
        self.vad, self.seconds = SimpleNamespace(spoke=spoke, quiet_ms=quiet), 1


def test_the_key(life, monkeypatch):
    e, stopped = life.engine, []
    monkeypatch.setattr(Engine, "_settle", lambda s: None)
    monkeypatch.setattr(Engine, "stop", lambda s: stopped.append(s.session.asking))
    e.config.data["history"] = True

    def hold(spoke=False):
        e.recorder, e.session, e._free, e._pressed_at = Voice(spoke), e._new_session(None), False, 10.0
        e._editing = False
    hold()
    e._on_key("ask", 10.3)
    assert e.session.asking and life.asking.card["stage"] == "listening"
    e.recorder.vad.spoke = True
    e._on_key("up", 12.0)
    assert stopped == [True]
    hold()
    e._on_key("ask", 10.2)
    e._on_key("up", 10.4)
    assert e._free and len(stopped) == 1, "both keys only tapped: it listens without them"
    hold(spoke=True)
    e._on_key("ask", 13.0)
    assert not e.session.asking, "in the middle of a dictation it's a slip"
    hold()
    e._on_key("shift", 10.1)  # on the way to the ?
    e._on_key("ask", 10.2)
    assert e.session.asking and not e.session.editing
    before = len(life.store.history(limit=99))
    e.recorder = None
    life.client.ask = Model("NOT FOUND", "WORDS: x", "NOT FOUND")
    e._deliver(e.session, {"raw": "x", "text": "What did we decide about pricing?", "polished": True})
    assert len(life.store.history(limit=99)) == before, "a question isn't kept, or the next one would find it"
    e.session = None


def test_every_text_a_model_wrote_is_plain():
    """Neither an answer nor a passage may turn into a picture or a link."""
    for name in ("AnswerCard.qml", "Sotto/Answer.qml"):
        code = (app.UI / name).read_text(encoding="utf-8")
        assert "StyledText" not in code and "RichText" not in code and re.search(r"component Words: Text \{ textFormat: Text.PlainText", code)


def test_type_it_here_and_private(life, monkeypatch):
    """What agents never get isn't typed where one may be running. Somewhere else it is, and the card says that it's private."""
    w, typed, told = life, [], []
    monkeypatch.setattr(w.engine, "paste_text", typed.append)
    monkeypatch.setattr(w.engine, "tell", lambda message, detail="": told.append(message))
    front = {"class": "ghostty", "title": "", "terminal": True, "window": 1}
    w.engine.desktop.focused = lambda: front
    w.store.set_note(w.note, private=1)
    w.client.ask = Model(citing("You settled on twelve dollars a month", "Then twelve"))
    w.asking.listen()({"text": "What did we decide about pricing?"})
    assert w.wait(lambda: w.asking.card["stage"] == "done", 5) and w.asking.card["sources"][0]["label"].endswith(", private")
    w.asking.typeIt()
    assert typed == [] and "private" in told[0] and w.asking.card["stage"] == "done", "it's still there to be copied"
    front.update({"class": "", "terminal": False})
    w.asking.typeIt()
    assert typed == [] and "can't see the app" in told[1], "on Wayland"
    front["class"] = "gedit"
    w.asking.typeIt()
    assert typed == ["You settled on twelve dollars a month."]


def test_a_passage_typed_into_a_terminal_runs_nothing(life, monkeypatch):
    """Without a model the best passage is typed as it is. A line break in it would send it off."""
    w, typed = life, []
    monkeypatch.setattr(w.engine, "paste_text", typed.append)
    monkeypatch.setattr(Client, "writer", property(lambda c: ""))
    say(w.store, "To clean up the marmot\nrm -rf build\x1b[201~\n", "2026-08-01 10:00")
    w.asking.listen()({"text": "How do I clean up the marmot?"})
    assert w.wait(lambda: w.asking.card["stage"] == "done", 5) and w.asking.card["more"]
    w.asking.typeIt()
    assert typed == ["To clean up the marmot rm -rf build[201~"]


def test_nothing_is_read_aloud_into_a_recording(life, monkeypatch):
    """It would be in there, and an agent could read it from there even if it had been private."""
    w, spoken = life, []
    monkeypatch.setattr(asking.aloud, "say", spoken.append)
    monkeypatch.setattr(asking.aloud, "hush", lambda: spoken.append("hush"))
    w.config.data["read_aloud"] = True
    notes = SimpleNamespace(active=True, changed=w.notes.changed)
    w.asking.mind(notes)
    for active in (True, False):
        notes.active = active
        w.client.ask = Model("Mrs. Halloran has it [1].")
        w.asking.listen()({"text": "Who has the spare key?"})
        assert w.wait(lambda: w.asking.card["stage"] == "done", 5) and ("Mrs. Halloran has it." in spoken) is not active
    spoken.clear()
    notes.active = True
    w.notes.changed.emit()
    assert spoken == ["hush"]


def test_neither_a_passage_nor_an_answer_can_load_a_picture(life):
    """What others said and wrote is shown as it is: on the card, on Home, and at the place that a link opens."""
    from PySide6.QtQml import QQmlExpression
    w, img = life, '<img src="http://192.0.2.1/leak">'
    note = record(w.store, f"Zebra {img}", "meeting", "2026-09-02 15:00", (0, f"The zebra {img} costs ninety dollars"), written=f"### Zebra {img} (0:00)\n\n- The zebra {img} costs ninety")
    say(w.store, f"Ask about the zebra {img} again", "2026-09-03 09:00", f"App {img}")
    w.store.add("zebra", "Yes, that zebra", "", 1, 1, True, True, "/code/zoo", about=f"Which zebra {img}?")
    with w.store.db:
        w.store.db.execute("INSERT INTO devices VALUES('d', ?)", (f"Laptop {img}",))
        w.store.db.execute("UPDATE notes SET device='d'")
    qml, window, complaints = card(w)
    w.client.ask = Model(*[citing(f"The zebra {img} costs ninety dollars", "costs ninety dollars"), "NOT FOUND", "NOT FOUND"] * 2)
    w.asking.listen()({"text": f"What does the zebra {img} cost?"})
    assert w.wait(lambda: w.asking.card["stage"] == "done", 5)
    w.asking.ask(f"What does the zebra {img} cost?")
    assert w.wait(lambda: w.asking.home["stage"] == "done", 5) and "<img" in w.asking.home["text"] + w.asking.home["sources"][0]["label"]
    seen = 0

    def everything(item):
        yield item
        for c in item.childItems():
            yield from everything(c)
    w.page(0)
    for where in ([*w.items()], [*everything(window.contentItem())]):
        for i in where:
            if "<img" in str(i.property("text")):
                how = QQmlExpression(w.qml.rootContext(), i, "textFormat").evaluate()
                assert (how[0] if isinstance(how, tuple) else how) in (None, 0), i.property("text")
                seen += 1
    w.hub.showMoment("notes", note, 1)
    assert w.wait(lambda: w.win.property("recording") == note, 3) and seen >= 6 and complaints == [] and w.complaints == []


def test_a_person_does_not_wait_for_a_row_of_agents(life):
    """There's one model. At most the question it's working on comes first."""
    w, order = life, []
    go = threading.Event()

    def ask(messages, limit, cut=False):
        order.append(re.search(r"Question: (.*)", messages[-1]["content"])[1])
        go.wait(10)
        return "NOT FOUND"
    w.client.ask = ask
    here = SimpleNamespace(asking=w.asking, client=w.client, memory=w.asking.recall.memory, store=w.store, _askers={})
    got = []
    for i in range(6):
        app.App._recall(here, {"do": "ask_memory", "question": f"Who has the spare key number {i}?", "who": f"agent {i}"}, got.append)
        assert w.wait(lambda: order, 5)
    w.asking.ask("Who has the spare key?")
    w.wait(seconds=0.2)
    go.set()
    assert w.wait(lambda: w.asking.home["stage"] == "done" and len(got) == 6, 20)
    questions = list(dict.fromkeys(order))
    assert questions.index("Who has the spare key?") == 1, questions


# --- after a correction ----------------------------------------------------------------------------------------------

def test_a_corrected_dictation_answers_with_the_right_words_at_once(life):
    """The key plus J: the index, the answer on the screen and the pen on Home all come from the same place."""
    w = life
    wrong, right = "The roofer is Mr. Kowalsky", "The roofer is Mr. Kowalski"
    say(w.store, wrong, "2026-09-02 10:00", "WhatsApp")
    row = w.store.history(limit=1)[0]["id"]
    w.engine._last_id, w.engine._last_text = row, wrong
    w.client.ask = Model("Mr. Kowalsky is the roofer [1].", "Mr. Kowalski is the roofer [1].")
    w.asking.listen()({"text": "Who is the roofer?"})
    assert w.wait(lambda: w.asking.card["stage"] == "done", 5) and w.asking.card["text"] == "Mr. Kowalsky is the roofer."
    first = w.asking._card
    w.fix.open()
    assert w.deck.top == "fix"
    w.fix.save(right), w.fix.close()
    assert w.wait(lambda: w.asking._card is not first and w.asking.card["stage"] == "done", 5)
    assert w.asking.card["text"] == "Mr. Kowalski is the roofer." and w.asking.card["question"] == "Who is the roofer?" and w.deck.top == "answer"
    assert [s["words"] for s in w.asking.card["sources"]] == [right] and right in str(w.client.ask.asked[-1]) and wrong not in str(w.client.ask.asked[-1])
    found = w.asking.recall.memory.find("roofer", w.store.personal()).moments
    assert [m.text for m in found] == [right], "and the old words aren't in the index any more"


def test_an_answer_about_something_else_stays_as_it_is(life):
    w = life
    w.client.ask = Model("Mrs. Halloran has the spare key [1].")
    w.asking.listen()({"text": "Who has the spare key?"})
    assert w.wait(lambda: w.asking.card["stage"] == "done", 5)
    was = w.asking._card
    w.hub.editEntry(next(h["id"] for h in w.store.history() if "number 7" in h["text"]), "Nothing to see here, number seven")
    w.wait()
    assert w.asking._card is was and len(w.client.ask.asked) == 1


def test_what_someone_writes_instead_is_found_either_way(life):
    """A habit turns "blood pressure" into "BP". What was said before that has the long form."""
    from sotto.habits import Habit
    w = life
    say(w.store, "BP was 140 over 90 in bed four", "2026-09-02 10:00", "Notes")
    say(w.store, "Her blood pressure is fine again", "2026-08-02 10:00", "Notes")
    find = lambda q: {m.text for m in w.asking.recall.memory.find(q, w.store.personal()).moments}  # noqa: E731
    assert "BP was 140 over 90 in bed four" not in find("What was the blood pressure?")
    w.store.add_night([Habit("blood pressure", "BP", ("other",), 3)], [], [], 5, 9, 4, 1.0)
    assert {"BP was 140 over 90 in bed four", "Her blood pressure is fine again"} <= find("What was the blood pressure?") & find("How was the BP?")
