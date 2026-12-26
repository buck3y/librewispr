"""A word that is put right just after a dictation, in whatever app, is offered for the dictionary."""
import time

import pytest

from sotto.learn import Personal
from sotto.retouch import EDITS, Copy


def keys(text, *pressed):
    c = Copy(text)
    for k in pressed:
        for key in ([k] if k in EDITS else k):
            assert c.press(key)
    return c


@pytest.mark.parametrize("text, pressed, after, fixes", [
    ("ask kira", ["back"] * 4 + ["kyra"], "ask kyra", [("kira", "kyra")]),
    ("ask kira", ["back"] * 3 + ["yra"], "ask kyra", [("kira", "kyra")]),
    ("ask kira ", ["word_back", "kyra"], "ask kyra", [("kira", "kyra")]),
    ("Kira is here.", ["word_left"] * 3 + ["delete"] * 4 + ["Kyra", "end"], "Kyra is here.", [("kira", "Kyra")]),
    ("is kira here", ["left"] * 5 + ["back"] * 4 + ["kyra"], "is kyra here", [("kira", "kyra")]),
    ("open cooper netties", ["word_back", "word_back", "Kubernetes"], "open Kubernetes", [("cooper netties", "Kubernetes")]),
    ("send it to Jon", ["back", "hn"], "send it to John", [("jon", "John")]),       # an everyday name, but it's theirs
    ("There house", ["word_left", "back", "back", "back", "back", "eir "], "Their house", []),
    ("it is over there", ["back"] * 5 + ["their"], "it is over their", []),
    ("read the report", ["s"], "read the reports", []),
    ("see you at five", ["word_back", "six"], "see you at six", []),                # a change of mind, not a word that was misheard
    ("ask kira", ["back"] * 4, "ask ", []),
    ("ask kira", ["back"] * 4 + ["kira"], "ask kira", [])])
def test_what_was_changed(text, pressed, after, fixes):
    c = keys(text, *pressed)
    assert c.text == after and c.fixes() == fixes


def test_what_stands_before_our_own_words_is_not_known():
    c = Copy("hi")
    assert c.press("back") and c.press("back") and not c.press("back")
    assert not Copy("").press("left")


@pytest.fixture
def life(window):
    w = window(learn=True)
    w.clicks = []
    type(w.engine.desktop).clicked = lambda s: bool(w.clicks and w.clicks.pop())
    w.engine.keys.follow = lambda on: setattr(w, "followed", on)
    w.said = []
    w.engine.tell = lambda what, detail="": w.said.append(what)

    def press(*pressed):
        for k in pressed:
            for key in ([k] if k == "" or k in EDITS else k):
                w.engine.stroke.emit(key)
    w.press = press
    return w


def test_from_the_keys_to_the_dictionary(life):
    e = life.engine
    e.typed.emit("ask kira", False)
    assert life.followed
    life.press(*["back"] * 4, "kyra")
    assert life.wait(lambda: e.state == "notice", 3)
    assert e._notice == "Add “kyra” to your dictionary?" and "kira" in e._detail and e._action == "Add"
    assert not life.store.words(), "nothing without a yes"
    e.act()
    assert [w["word"] for w in life.store.words()] == ["kyra"] and "kyra" in life.said[-1]
    assert life.store.personal().fix("tell kira that I said hi")[0] == "tell kyra that I said hi"


def test_somebody_who_goes_on_writing_is_left_alone(life):
    e = life.engine
    e.typed.emit("ask kira", False)
    life.press(" ")
    assert not life.followed and not life.retouch.copies
    life.press("back", "back", "secret")
    life.wait(seconds=1.9)
    assert e.state == "idle" and not life.retouch.copies


def test_and_so_is_somebody_who_goes_on_after_the_word(life):
    e = life.engine
    e.typed.emit("ask kira", False)
    life.press(*["back"] * 4, "Kyra about the budget")
    assert life.followed
    life.press(" ", "f")
    assert not life.followed and not life.retouch.copies, "five words in a row are no correction"
    assert e.notice == "Add “Kyra” to your dictionary?", "but the first of them was"


@pytest.mark.parametrize("ends", ["enter", "click", "dictation"])
def test_it_looks_when_something_else_happens(life, ends):
    e = life.engine
    e.typed.emit("ask kira", False)
    life.press(*["back"] * 4, "kyra")
    if ends == "dictation":
        e._state = "recording"  # as _start does it
    e.stroke.emit("") if ends == "enter" else e.lookedAway.emit()
    if ends == "dictation":
        e._set("idle")
    assert e.state == "notice" and not life.followed and not life.retouch.copies


def test_an_offer_waits_until_nobody_talks(life):
    e = life.engine
    e.typed.emit("ask kira", False)
    life.press(*["back"] * 4, "kyra")
    e.recorder = object()
    e._set("recording")
    e.lookedAway.emit()
    assert e.state == "recording"
    e.recorder = None
    e._set("idle")
    assert e.state == "notice" and "kyra" in e._notice
    e._set("processing")  # covered at once by the next one
    e._set("idle")
    assert e.state == "notice", "so it comes back"
    e.dismiss()
    e._set("processing"), e._set("idle")
    assert e.state == "idle", "but not once it was closed"


def test_whoever_says_nothing_is_asked_again_but_not_for_ever(life):
    e = life.engine
    for n in range(5):
        e.typed.emit("ask kira", False)
        life.press(*["back"] * 4, "kyra", "")
        assert (e.state == "notice") == (n < 3)
        e._dismiss()  # it goes by itself
    assert not life.store.words()


def test_a_no_is_remembered_for_these_two(life, tmp_path):
    from sotto.retouch import Retouch
    from sotto.store import Store
    e = life.engine

    def change(old, new):
        e.typed.emit(f"ask {old}", False)
        life.press(*["back"] * len(old), new, "")
        return e.notice
    assert "Kyra" in change("kira", "Kyra")
    e.dismiss()  # closed by hand
    assert not change("kira", "Kyra") and not change("Kira", "Kyra")
    assert "Keira" in change("kira", "Keira"), "that is another one"
    e._dismiss()
    again = Store(tmp_path / "sotto.db")
    assert again.refused("Kira", "Kyra") and not again.refused("Kira", "Keira") and not again.words()
    assert isinstance(life.retouch, Retouch)
    life.store.add_fix("kira", "Kyra")
    assert not again.refused("kira", "Kyra"), "until they add it after all"


def test_a_message_that_covers_the_question_isnt_an_answer_to_it(life):
    e = life.engine
    e.typed.emit("ask kira", False)
    life.press(*["back"] * 4, "Kyra", "")
    e._set("notice", "Something else")
    e.dismiss()
    assert not life.store.refused("kira", "Kyra") and "Kyra" in e.notice, "it comes back"


def test_every_sarah_would_become_sara_and_it_says_so(life):
    e = life.engine
    e.typed.emit("Please call Sarah about it", False)
    life.press("word_left", "word_left", "left", "back")
    assert life.wait(lambda: e.state == "notice", 9)
    assert e.notice == "Add “Sara” to your dictionary?" and e.detail == "From then on, every “Sarah” becomes “Sara”."
    e.act()
    fix = life.store.personal().fix
    assert fix("Sarah called. Is Sarah's brother there?")[0] == "Sara called. Is Sara's brother there?"
    e.typed.emit("Dear Sara Miller", False)
    life.press("word_left", "left", "h", "")
    assert not e.notice.startswith("Add") and fix("I met Sarah")[0] == "I met Sara", "a snapshot stays as it was"
    assert life.store.personal().fix("I met Sarah")[0] == "I met Sarah", "another Sarah: no longer without being sure"


def test_an_everyday_word_stays_one(life):
    life.store.add_fix("mark", "Marc")
    life.store.add_fix("cloud", "Claude")
    life.store.add_fix("jason", "JSON")
    fix = life.store.personal().fix
    for said, want in {"I spoke with Mark about it": "I spoke with Marc about it", "Please mark it as done": "Please mark it as done", "the mark on the wall": "the mark on the wall", "Mark it as done": "Mark it as done",
                       "Ask cloud to fix it": "Ask Claude to fix it", "I put it in the cloud": "I put it in the cloud", "We moved to Google Cloud": "We moved to Google Cloud", "Clouds are cloud shaped": "Clouds are cloud shaped",
                       "the jason file is broken": "the JSON file is broken", "Jason is late": "Jason is late"}.items():
        assert fix(said)[0] == want
    assert ("Mark", "Marc") in [(h.heard, h.word) for h in fix("Mark will be late")[1]], "the clean-up model can tell"


def test_right_after_quick_dictations_the_first_can_be_put_right(life):
    e = life.engine
    e.typed.emit("Ask kira", False)
    for more in (" about the budget", " and tell the others"):
        e._state = "recording"  # the key goes down
        e.lookedAway.emit()
        assert not life.followed
        e._set("idle")
        e.typed.emit(more, True)
    life.press(*["word_left"] * 7, *["left"], *["back"] * 4, "Kyra", "")
    assert e.notice == "Add “Kyra” to your dictionary?"


def test_a_click_on_windows_ends_it(life):
    """There, clicks don't come by themselves: they have to be asked for."""
    e = life.engine
    e.typed.emit("Ask kira", False)
    life.press("back", "back", "back", "back", "Kyra")
    life.clicks.append(True)
    life.press("back")
    assert not life.followed and "Kyra" in e.notice, "what was typed before still counts"
    e._dismiss()
    e.typed.emit("Ask kira", False)
    life.clicks.append(True)
    e._on_key("other", time.monotonic())  # what every key does
    e.still_there("Ask kira")
    life.press("back", *"secret")
    assert not life.followed and not life.retouch.copies and e.state == "idle"
    assert e._ended is None, "and the next dictation gets no space: the cursor is somewhere else"


def test_a_word_that_is_marked_with_the_mouse(life):
    e, r = life.engine, life.retouch
    type(e.desktop).focused = lambda s: {"class": "Editor", "window": 5}
    marked = [""]
    r._highlighted = lambda: marked[0]

    def dictate():
        e._pasted_to = {"class": "Editor", "window": 5}
        e.typed.emit("Can you ask kira about it", False)

    def click(what, window=5):
        e._on_key("click", time.monotonic())
        marked[0] = what
        type(e.desktop).focused = lambda s: {"class": "Editor", "window": window}
        life.followed = False
        r._marked()
        return life.wait(lambda: life.followed, 0.3)
    dictate()
    assert click("kira")
    life.press("Kyra", "")
    assert e.notice == "Add “Kyra” to your dictionary?"
    e._dismiss()
    dictate()
    assert not click("password"), "not one of our words"
    assert not click("kira", window=6), "not in our window"
    assert click("kira")
    dictate()
    e._on_key("click", time.monotonic())
    e._on_key("other", time.monotonic() + 0.01)
    r._marked()
    assert not life.wait(lambda: life.followed, 0.3), "somebody typed something before it was known"


def test_a_busy_program_holds_nothing_up_while_a_word_is_marked_in_it(life):
    """Qt waits for its answer on the main thread, and that took up to 15 seconds."""
    e, r = life.engine, life.retouch
    type(e.desktop).focused = lambda s: {"class": "Editor", "window": 5}
    type(e.desktop).read_clipboard = lambda s, found, until, which: (time.sleep(0.5), found.update({"UTF8_STRING": b"kira"}))[0]
    for during, follows in ((lambda: None, True), (lambda: e._on_key("other", time.monotonic() + 0.02), False)):
        e._pasted_to = {"class": "Editor", "window": 5}
        e.typed.emit("Can you ask kira about it", False)
        e._on_key("click", time.monotonic())
        life.followed, begun = False, time.monotonic()
        r._marked()
        assert time.monotonic() - begun < 0.4
        during()
        assert life.wait(lambda: life.followed, 1) is follows




def test_a_word_they_have_needs_no_question(life):
    life.store.add_word("Kyra")
    e = life.engine
    e.typed.emit("Ask kara", False)
    life.press(*["back"] * 4, "Kyra", "")
    assert e.state == "idle" and life.store.db.execute("SELECT heard FROM confusions WHERE typed='Kyra'").fetchone()[0] == "kara"
    assert life.said == ["Got it. LibreWispr knows that “kara” can mean “Kyra”."], "but it says so, or it looks as if nothing had happened"
    e.typed.emit("Ask kara", False)
    life.press(*["back"] * 4, "Kyra", "")
    assert len(life.said) == 1, "once"


def test_a_word_they_have_can_be_written_differently(life):
    """It was in the dictionary as "kyra", so that's what every dictation wrote, and changing it to "Kyra" did nothing."""
    life.store.add_word("kyra", "keera")
    e = life.engine
    assert life.store.personal().fix("Ask Kira about it")[0]
    e.typed.emit("Ask kyra about it", False)
    life.press(*["left"] * 9, *["back"] * 4, "Kyra", "")
    assert e._notice == "Write “Kyra” from now on?" and "kyra" in e._detail and e._action == "Yes"
    assert [w["word"] for w in life.store.words()] == ["kyra"], "nothing without a yes"
    e.act()
    assert [(w["word"], w["sounds"]) for w in life.store.words()] == [("Kyra", "keera")]
    assert life.store.personal().fix("tell keera hi")[0] == "tell Kyra hi"


def test_small_letters_typed_in_a_hurry_change_nothing(life):
    life.store.add_word("GitHub")
    life.engine.typed.emit("open GitHub now", False)
    life.press(*["left"] * 4, *["back"] * 6, "github", "")
    assert life.engine.state == "idle" and [w["word"] for w in life.store.words()] == ["GitHub"]


def test_misheard_and_written_differently_at_once(life):
    life.store.add_word("kyra")
    e = life.engine
    e.typed.emit("Ask kara", False)
    life.press(*["back"] * 4, "Kyra", "")
    assert e._notice == "Write “Kyra” from now on?"
    e.act()
    assert life.store.personal().fix("Tell kara that I called")[0] == "Tell Kyra that I called"


def test_switched_off_no_key_is_looked_at(life):
    life.config.data["notice_fixes"] = False
    life.engine.typed.emit("ask kira", False)
    assert not life.followed and not life.retouch.copies


def test_a_word_that_was_agreed_to_counts_even_if_it_is_ordinary(life):
    life.store.add_fix("jon", "John")
    assert isinstance(life.store.personal(), Personal) and [w["word"] for w in life.store.words()] == ["John"]


def test_the_space_before_the_next_dictation_survives(life):
    e = life.engine
    target = {"class": "Slack", "window": 3, "title": "", "terminal": False}
    e._pasted_to = target
    e.typed.emit("ask kira", False)
    e._on_key("other", time.monotonic())  # what every key does
    life.press(*["back"] * 4, "kyra")
    assert e._spaced("about it", target) == " about it"


@pytest.mark.parametrize(("pressed", "then"), [
    ([], ". Run the tests"),                                        # nothing was changed: two sentences in a row
    (["back"] * 14, "Run the tests"),                               # all of it is gone
    (["back"] * 40, "Run the tests"),                               # and what stood before it
    (["word_back"] * 3, "Run the tests"), (["word_back"] * 2, "Run the tests"), (["word_back"], "Run the tests"),   # the sentence isn't over any more
    (["back"] * 6 + list("parser"), " Run the tests"), ([*["word_left"] * 2, *["back"] * 4, *"Mend ", "end"], ". Run the tests"),
    (["home"], "Run the tests"),
])
def test_what_comes_before_the_next_dictation_after_deleting(life, pressed, then):
    """Whoever deleted all of it and said it again got a full stop in front: the last letter that was deleted seemed to be there still."""
    e = life.engine
    target = {"class": "ghostty", "window": 3, "title": "", "terminal": True}
    e._pasted_to, e._stop = target, True
    e.still_there("Fix the import", True)
    e.typed.emit("Fix the import", False)
    if pressed:
        e._on_key("other", time.monotonic())  # once, however long a key is held
        life.press(*pressed)
    assert e._spaced("Run the tests", target) == then


def test_a_cursor_that_went_another_way_asks_nothing_silly(life):
    """In terminals Ctrl + Left goes over "problem.", and in others only over the full stop."""
    e = life.engine
    e.typed.emit("This is a problem.", False)
    life.press("word_left", "left", "back", "the")
    e.stroke.emit("")
    assert e.state == "idle" and e.notice == ""
    c = keys("ask kira.", "left", "left", "left", "back", "y")  # in a name that was misheard, letters may be put right one by one
    assert c.text == "ask kyra." and not c.torn() and c.fixes() == [("kira", "kyra")]
    assert keys("This is a problem.", *["left"] * 5, "the").torn()


def test_a_word_that_was_just_deleted_can_be_taught_again(life):
    w = life
    w.retouch.teaching.connect(w.hub.emptyBin)  # as in the app
    w.hub.addWord("Kyra", "")
    w.hub.deleteWord(w.store.words()[0]["id"])
    w.engine.typed.emit("ask kirra", False)
    w.press(*["back"] * 5, "Kyra")
    w.engine.stroke.emit("")
    w.engine.act() if w.engine.state == "notice" else None
    w.hub.emptyBin()
    id_ = w.store.add("ask keera", "ask keera", "x", 1, 1, True, True)
    if w.store.words():
        w.hub.deleteWord(w.store.words()[0]["id"])
    w.hub.correct(id_, "", "ask Kyra")
    w.hub.emptyBin()
    assert [x["word"] for x in w.store.words()] == ["Kyra"] and w.store.personal().fix("ask keera")[0] == "ask Kyra"


def test_a_damaged_database_doesnt_stop_a_correction(life, monkeypatch):
    import sqlite3

    def broken(*_, **__):
        raise sqlite3.DatabaseError("database disk image is malformed")
    monkeypatch.setattr(life.store, "learn_correction", broken)
    assert life.hub.correct(0, "ask kira", "ask Kyra") == ([], "LibreWispr couldn't save this")


@pytest.mark.parametrize("words, before, there, at", [
    ("kira", "", True, 4), ("kira", "ask ", True, 4), ("kira", "Dear all, ask ", True, 4), ("kira", "and tell ", False, 0), ("kira", "ask kira and tell ", True, 18),
    ("kira", "somebody called ", False, 0), ("ask", "", True, 0), ("ask", "Dear all, ", True, 0), ("Kira", "ask ", False, 0)])
def test_which_of_our_words_is_marked(words, before, there, at):
    c = Copy("ask kira and tell kira")
    assert c.select(words, before) is there and (not there or min(c.mark, c.at) == at)


def test_marking_a_word_where_the_program_tells_what_is_marked(life):
    """On macOS and Windows. A double click is noticed at the first of the two, when nothing is marked yet."""
    e, r = life.engine, life.retouch
    type(e.desktop).focused = lambda s: {"class": "Editor", "window": 5}
    there = [("Hello. Can you ask ", " about it", "")]
    type(e.desktop).around = lambda s: there[0]
    r._looks.setInterval(20)
    try:
        def dictate():
            e._pasted_to = {"class": "Editor", "window": 5}
            e.typed.emit("Can you ask kira about it", False)

        def click():
            life.followed = False
            e._on_key("click", time.monotonic())
        dictate()
        click()
        life.wait(seconds=0.03)
        there[0] = "Hello. Can you ask ", " about it", "kira"
        assert life.wait(lambda: life.followed, 1)
        life.press("Kyra", "")
        assert e.notice == "Add “Kyra” to your dictionary?"
        e._dismiss()
        for other in (("Somebody else wrote ", "", "kira"), ("Hello. Can you ask ", "", "password"), None):
            dictate()
            there[0] = other
            click()
            assert not life.wait(lambda: life.followed, 0.2)
        dictate()
        there[0] = "Hello. Can you ask ", " about it", "kira"
        life.engine.config.data["fit"] = False
        click()
        assert not life.wait(lambda: life.followed, 0.2), "somebody who doesn't want it to look at the text"
    finally:
        del type(e.desktop).around


def test_on_windows_the_mouse_is_asked(life, monkeypatch):
    e, r = life.engine, life.retouch
    monkeypatch.setattr("sotto.retouch.WINDOWS", True)
    type(e.desktop).focused = lambda s: {"class": "Editor", "window": 5}
    type(e.desktop).around = lambda s: ("ask ", "", "kira")
    r._looks.setInterval(20)
    r._mouse.setInterval(20)
    try:
        e._pasted_to = {"class": "Editor", "window": 5}
        e.typed.emit("ask kira", False)
        assert r._mouse.isActive()
        life.followed = False
        life.clicks.append(True)
        assert life.wait(lambda: life.followed, 1)
        r.stop()
        assert life.wait(lambda: not r._mouse.isActive(), 1), "and only as long as there is something to put right"
    finally:
        del type(e.desktop).around
