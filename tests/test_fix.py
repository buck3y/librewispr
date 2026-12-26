"""Putting the last text right: what is replaced, when it may be, and the card. Real programs: tests/tools/fix.py."""
import time

import pytest

from sotto import fix, project
from sotto.engine import Caret
from sotto.learn import Personal, Term
from sotto.system import MAC

OLD, NEW = "Please ask Kowalsky about it.", "Please ask Kowalski about it."


def test_only_what_comes_after_the_first_change_is_replaced():
    assert fix.changed_end(OLD, NEW) == ("Kowalsky about it.", "Kowalski about it.")
    assert fix.changed_end("One two", "One two three") == ("two", "two three")
    assert fix.changed_end("One two three", "One two") == ("two three", "two")
    assert fix.changed_end("Hi\nthere", "Hi\nThere") == ("there", "There")
    assert fix.changed_end("a", "b") == ("a", "b")
    for old, new in ((OLD, NEW), ("One two three", "One two"), (" lead", " Lead")):
        gone, there = fix.changed_end(old, new)
        assert old[:len(old) - len(gone)] + there == new and there


@pytest.fixture(autouse=True)
def _no_terminals(monkeypatch, request):
    if "terminal_in_it" not in request.node.name:
        monkeypatch.setattr(project, "runs_a_terminal", lambda pid: False)


@pytest.mark.parametrize("app, title, ok", [
    ("Google-chrome", "Inbox - Gmail", True), ("Slack", "general", True), ("libreoffice-writer", "Letter", False), ("Xed", "notes.txt", True),
    ("Google-chrome", "sam@server: ~", False), ("firefox", "Web Terminal", False), ("Google-chrome", "Budget - Google Sheets", False),
    ("Code", "main.py", False), ("Cursor", "main.py", False), ("org.gnome.Terminal", "", False), ("libreoffice-calc", "Budget", False), ("org.remmina.Remmina", "work", False), ("", "", False)])
def test_windows_that_may_be_touched(app, title, ok):
    assert fix.can_reach({"class": app, "title": title, "window": 7, "terminal": False, "pid": 0}, "some words") is ok


def test_texts_that_are_better_left_alone(monkeypatch):
    here = {"class": "Slack", "title": "", "window": 7, "terminal": False, "pid": 1}
    assert not fix.can_reach(here, "x" * 1300) and not fix.can_reach(here, "ask שלום now") and not fix.can_reach(here, "one\ntwo") and not fix.can_reach({**here, "window": 0}, "words")
    monkeypatch.setattr(project, "runs_a_terminal", lambda pid: True)  # one nobody has heard of, or an editor with a terminal in it
    assert not fix.can_reach(here, "words")


def test_words_said_into_the_middle_of_a_sentence():
    assert fix.fitting("Kowalski.", "Please ask ", " about it.") == "Kowalski"
    assert fix.fitting("The report.", "Send me ", " today") == "the report"
    assert fix.fitting("Kowalski.", "Please ask", "") == " Kowalski."  # at the end, the full stop is right
    assert fix.fitting("Kowalski.", "Please ask ", ".") == "Kowalski"
    assert fix.fitting("I think so.", "Well, ", "") == "I think so."
    assert fix.fitting("Thanks. See you.", "Good. ", "\nSam") == "Thanks. See you."
    assert fix.fitting("Monday", "on ", "at nine") == "Monday "
    assert fix.fitting("Anna.", "Please ask ", " about it.", "Kowalsky") == "Anna" and fix.fitting("Better.", "that's ", ", then", "bettor") == "better"


def test_the_words_it_marks():
    personal = Personal([Term("Qwen")])
    said = "Hi Anna, please ask Kowalsky for the soundboard and the Qwen notes. It's 14 euros."
    assert fix.unsure(said, "", personal) == {"anna", "kowalsky", "soundboard"} - ({"soundboard"} if fix.ordinary("soundboard") else set())
    assert fix.unsure("Kannst du bitte morgen die Unterlagen schicken?", "", personal) == set()  # it only knows which words are rare in English


def test_it_says_only_what_is_always_true():
    assert fix.thanks(["Kowalski"]) == "Got it. LibreWispr listens for Kowalski now."
    assert fix.thanks(["Kowalski", "Qwen"]) == "Got it. LibreWispr listens for Kowalski and Qwen now."
    assert fix.thanks(["Kowalski", "Qwen", "Czech"]) == "Got it. LibreWispr listens for 3 new words now." and fix.thanks([]) == ""


# --- the card, in the window it really has ------------------------------------------------------------------------------------------

class Desk:
    """A desktop on which one app is in front, and what is done to it."""
    def __init__(self):
        self.front = {"class": "Slack", "title": "", "terminal": False, "window": 7, "pid": 0}
        self.swapped, self.works = [], True

    def focused(self):
        return self.front

    def swap(self, words, target, stopped, done):
        self.swapped.append((words, target["window"]))
        done(time.monotonic() if self.works else 0.0)

    def to_front(self, window):
        pass

    def modifiers_down(self):
        return False

    def clipboard_serial(self):
        return 0

    def key_down(self, _):
        return True

    def shift_down(self):
        return False

    def read_clipboard(self, found, until):
        return True


@pytest.fixture
def card(window):
    from PySide6.QtCore import QUrl

    from sotto import app
    w = window(learn=True, history=True)
    w.qml.load(QUrl.fromLocalFile(str(app.UI / "FixCard.qml")))
    w.main, w.card = w.win, w.qml.rootObjects()[-1]
    w.edit = w.card.findChild(object, "edit")
    w.fix.opened.connect(lambda: (w.card.show(), w.card.requestActivate()))
    w.fix.closed.connect(w.card.hide)
    w.desk = w.engine.desktop = Desk()
    w.engine._swapped.connect(lambda when: when and w.desk.works != "locked" and w.engine._ours.reads.append(time.monotonic() + 0.001))  # the app comes for the words

    def dictated(words=OLD, raw="please ask kowalsky about it", untouched=True):
        w.engine._last_id = w.store.add(raw, words, "Slack", 2, 100, False, w.config["history"])
        w.engine._last_text, w.engine._last_raw = words, raw
        w.engine._caret = Caret("Slack", time.monotonic(), words, w.desk.front) if untouched else None

    def opened():
        w.fix.open()
        assert w.wait(lambda: w.fix.active, 2)
        w.win = w.card
    w.dictated, w.opened = dictated, opened
    dictated()
    yield w
    w.card.hide()
    w.card = w.edit = None
    w.win = w.main


def press_and_let_go(w, key):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyPress(w.card, key, Qt.KeyboardModifier.NoModifier)
    w.wait()
    still = w.fix.isOpen
    QTest.keyRelease(w.card, key, Qt.KeyboardModifier.NoModifier)
    w.wait(lambda: not w.engine._pasting, 2)
    w.wait()
    return still


def test_tab_type_enter(card):
    from PySide6.QtCore import Qt
    card.opened()
    assert card.edit.property("text") == OLD and card.edit.property("cursorPosition") == len(OLD)
    card.press(Qt.Key.Key_Tab)
    assert card.edit.property("selectedText") == "Kowalsky"
    card.type("Kowalski")
    assert press_and_let_go(card, Qt.Key.Key_Return)  # it counts when Enter is let go, or it would repeat in the app
    assert not card.fix.isOpen and card.desk.swapped == [("Kowalsky about it.", 7)]
    row = card.store.entry(card.engine._last_id)
    assert row["text"] == NEW and row["edited"] == "1" and "Kowalski" in [x["word"] for x in card.store.words()]
    assert card.engine._notice == "Got it. LibreWispr listens for Kowalski now." and card.engine._caret.text == NEW
    assert not card.complaints


def test_the_line_comes_once_for_each_word(card):
    card.fix.open()
    card.fix.save(NEW), card.fix.close()
    card.wait(lambda: not card.engine._pasting, 2)
    card.engine._dismiss()
    card.dictated()
    card.fix.open()
    card.fix.save(NEW), card.fix.close()
    card.wait(lambda: not card.engine._pasting, 2)
    assert card.engine._notice == "" and len(card.desk.swapped) == 2


def test_the_same_code_learns_from_the_pen_on_home(card):
    card.hub.editEntry(card.engine._last_id, NEW)
    by_pen = (card.store.words(), card.store.db.execute("SELECT * FROM confusions").fetchall(), card.store.entry(1)["edited"])
    assert card.engine._last_text == NEW and by_pen[0]  # "Paste the last one again" pastes the right version, too
    card.store.forget_learned()
    card.dictated()
    card.fix.open()
    card.fix.save(NEW), card.fix.close()
    assert [w["word"] for w in card.store.words()] == [w["word"] for w in by_pen[0]] and [tuple(r) for r in card.store.db.execute("SELECT * FROM confusions")] == [tuple(r) for r in by_pen[1]]


@pytest.mark.parametrize("what", ["other", "click", "terminal", "gone", "refuses", "locked", "wayland"])
def test_otherwise_it_is_copied(card, what):
    from PySide6.QtGui import QGuiApplication
    if what in ("other", "click"):
        card.engine._on_key(what, time.monotonic())
    elif what == "terminal":
        card.desk.front["terminal"] = True
    elif what == "refuses":
        card.desk.works = False
    elif what == "locked":
        card.desk.works = "locked"
    elif what == "wayland":
        card.desk.swap = None
    card.fix.open()
    if what == "gone":
        card.desk.front = {**card.desk.front, "window": 8}
    card.fix.save(NEW), card.fix.close()
    assert card.wait(lambda: "copied" in card.engine._detail, 3), (card.engine._notice, card.engine._detail)
    assert QGuiApplication.clipboard().text() == NEW and (what in ("refuses", "locked") or not card.desk.swapped)
    assert ("Ctrl+Shift+V" in card.engine._detail) is (what == "terminal" and not MAC)
    assert card.store.entry(card.engine._last_id)["text"] == NEW  # learned all the same
    card.wait(seconds=1.2)
    assert QGuiApplication.clipboard().text() == NEW, "and it stays there"


def test_nothing_waits_forever_when_the_card_goes_another_way(card):
    card.fix.open()
    card.fix.save(NEW)
    assert card.engine.working  # Enter is down, and everything is ready
    card.card.close()  # by the window manager, or the cross
    assert card.wait(lambda: not card.engine.working and not card.fix.isOpen, 3) and card.desk.swapped


def test_twice_the_key_while_the_text_is_on_its_way_opens_it_once(card):
    card.engine._pasting = True
    card.fix.open(), card.wait(), card.fix.open()
    card.engine._pasting = False
    card.wait(seconds=0.3)
    assert card.fix.isOpen


def test_a_click_on_the_pill_or_typing_on_the_card_changes_nothing_there(card):
    card.engine.on_us = lambda: True
    card.engine._on_key("click", time.monotonic())
    card.opened()
    card.engine._on_key("other", time.monotonic())
    assert card.engine._caret
    card.engine.on_us = lambda: False
    card.engine._on_key("click", time.monotonic())
    assert not card.engine._caret


def test_escape_and_no_change_do_nothing(card):
    from PySide6.QtCore import Qt
    card.opened()
    card.type("x")
    assert press_and_let_go(card, Qt.Key.Key_Escape) and not card.fix.isOpen
    card.win = card.main
    card.opened()
    assert card.edit.property("text") == OLD
    press_and_let_go(card, Qt.Key.Key_Return)
    assert not card.desk.swapped and card.store.entry(card.engine._last_id)["text"] == OLD and card.engine._notice == ""


def test_what_is_said_goes_into_the_card(card):
    from PySide6.QtCore import Qt
    card.opened()
    card.press(Qt.Key.Key_Tab)
    before = len(card.store.history())
    session = card.engine._new_session(card.fix.target)
    card.engine._deliver(session, {"raw": "Kowalski", "text": "Kowalski.", "polished": False})
    card.wait()
    assert card.edit.property("text") == NEW and len(card.store.history()) == before and card.engine._last_text == OLD


def test_without_a_history_it_still_learns(card):
    card.config.data["history"] = False
    card.dictated()
    assert card.engine._last_id == 0
    card.fix.open()
    card.fix.save(NEW), card.fix.close()
    card.wait(lambda: not card.engine._pasting, 2)
    assert "Kowalski" in [w["word"] for w in card.store.words()] and card.desk.swapped


def test_a_deleted_dictation_does_not_come_back(card):
    card.store.add("the one before", "The one before.", "", 1, 1, False, True)
    first, last = 1, card.engine._last_id
    card.store.db.execute("UPDATE history SET ts=ts-100 WHERE id<>?", (last,))
    card.store.delete_history(first)
    assert card.engine.last_text()[1] == "The one before."


def test_nothing_said_yet(card):
    card.store.delete_history(card.engine._last_id)
    card.engine._last_id, card.engine._last_text = -1, ""
    card.fix.open()
    assert not card.fix.isOpen and card.engine._notice == "There's nothing to put right yet"


def test_a_full_disk_still_puts_the_text_right(card, monkeypatch):
    import sqlite3
    monkeypatch.setattr(card.store, "edit_history", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("full")))
    card.fix.open()
    card.fix.save(NEW), card.fix.close()
    card.wait(lambda: not card.engine._pasting, 2)
    assert card.desk.swapped and "disk is full" in card.engine._notice


def test_the_two_keys_never_share_a_letter(card):
    assert card.engine._letters() == {"h": "hide", "j": "fix", "n": "notes"} and card.engine.fixLabel == f"{card.engine.hotkeyLabel} + J"
    card.config.data["notes_key"] = "j"
    assert card.engine._letters() == {"h": "hide", "j": "notes"} and card.engine.fixLabel == ""
    card.config.data["fix_key"] = "h"  # someone chose that before the pill could be put away
    assert card.engine._letters() == {"h": "fix", "j": "notes"} and card.engine.hideLabel == ""


def test_the_pill_goes_away_and_comes_back(card):
    e, said = card.engine, []
    e.tell = lambda what, detail="": said.append((what, detail))
    e._on_key("hide", time.monotonic())
    assert not e.idlePill and not card.config["idle_pill"] and card.wait(lambda: said, 2)
    assert e.hotkeyLabel in said[0][1], "how to get it back"
    e._tapped()  # the dictation key, once
    assert e.idlePill and card.config["idle_pill"]
    e._tapped()
    assert e.idlePill, "a tap never puts it away"
    e.togglePill()
    e.togglePill()
    assert e.idlePill and len(said) == 1, "it says that only once"
    e.hideForAnHour()
    assert not e.idlePill and card.config["idle_pill"]
    e._tapped()
    assert e.idlePill and not e.hiddenUntil, "also when it was put away for an hour"


def test_nothing_ever_holds_the_x_server():
    """It would be tempting, and it freezes the whole screen as soon as Qt asks the server something at that moment: see swap() in x11.py."""
    from pathlib import Path
    assert not [f for f in Path(fix.__file__).parent.rglob("*.py") if "grab_server(" in f.read_text(encoding="utf-8")]


@pytest.mark.skipif(not __import__("os").path.isdir("/proc"), reason="Linux")
def test_a_program_with_a_terminal_in_it():
    import subprocess
    import sys
    code = "import os, pty, time, sys\npid, fd = pty.fork()\nif not pid: time.sleep(9)\nprint('x', flush=True); time.sleep(9)"
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    plain = subprocess.Popen([sys.executable, "-c", "import subprocess, sys\nq = subprocess.Popen(['sleep', '9'])\nprint('x', flush=True); q.wait()"], stdout=subprocess.PIPE)
    try:
        p.stdout.readline(), plain.stdout.readline()
        assert project.runs_a_terminal(p.pid) and not project.runs_a_terminal(plain.pid) and project.runs_a_terminal(0)
    finally:
        p.kill(), plain.kill()


@pytest.mark.parametrize("said, before, after, then", [
    # in the middle of a sentence
    ("Quickly.", "We should do this ", " and then leave.", "quickly"),
    ("Because it rains.", "We stay at home", "", " because it rains."),
    ("And the tests.", "Fix the import, ", "", "and the tests."),
    ("Really good idea.", "That was a ", " of yours", "really good idea"),
    ("London.", "We fly to ", " on Friday", "London"),
    ("Google said no.", "I heard that ", "", "Google said no."),
    ("I'll be there.", "Tell them ", "", "I'll be there."),
    ("I am late.", "Tell them ", "", "I am late."),
    ("Mark called.", "He says ", "", "Mark called."),
    ("iPhone.", "a new ", " case", "iPhone"),
    ("NASA.", "somebody from ", " came", "NASA"),
    ("Kestrel.", "the project ", " is done", "Kestrel"),
    ("Two. And three.", "One, ", " more", "two. And three."),
    ("What do you think?", "So ", "", "what do you think?"),
    ("Apples, etc.", "We need ", " for the cake", "apples, etc."),
    # between two sentences, and at the beginning of a line
    ("New one.", "First one. ", "Second one.", "New one. "),
    ("New one.", "First one.", " Second one.", " New one."),
    ("Buy milk.", "- ", "", "Buy milk."),
    ("Buy milk.", "1. ", "", "Buy milk."),
    ("Buy milk.", "2) ", "", "Buy milk."),
    ("Buy milk.", "- [ ] ", "", "Buy milk."),
    ("Can you look?", "@anna ", "", "Can you look?"),
    ("The rest.", "A line without a stop\n", "", "The rest."),
    ("The rest.", "Dear Anna,\n\n", "\n\nBest", "The rest."),
    ("See below.", "Note: ", "", "See below."),
    ("Hello.", "", "", "Hello."),
    ("Hello.", "", "there", "Hello "),
    # spaces
    ("Yes.", 'He said "', '" and left', "Yes"),
    ("And left.", 'He said "yes"', "", " and left."),
    ("The first one.", "(", ")", "The first one"),
    ("Twenty.", "costs $", " a month", "Twenty"),
    ("Main.", "src/", "/index", "Main"),
    ("東京", "私は", "です", "東京"),
    # inside of a word: that can't be meant
    ("The rest.", "hel", "lo", "The rest."),
])
def test_words_fit_into_what_is_there(said, before, after, then):
    assert fix.fitting(said, before, after) == then


def test_what_the_user_writes_with_a_capital_keeps_it():
    assert fix.fitting("Notes are done.", "I think ", "", own={"notes"}) == "Notes are done."
    assert fix.fitting("Die Hand tut weh.", "Ich sage, ", "") == "Die Hand tut weh."  # in another language, only what is certain
    assert fix.fitting("Better.", "that's ", ", then", "bettor") == "better"
    assert fix.fitting("Then run it.", "Fix the import", " and stop", follows=True) == "Then run it"
