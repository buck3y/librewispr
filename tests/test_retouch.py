"""A word that is put right just after a dictation, in whatever app, is offered for the dictionary."""
import time

import pytest

from sotto.learn import Personal
from sotto.retouch import Copy


def keys(text, *pressed):
    c = Copy(text)
    for k in pressed:
        for key in ([k] if k in ("back", "word_back", "delete", "left", "right", "word_left", "word_right", "end") or len(k) == 1 else k):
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
    w.engine.keys.follow = lambda on: setattr(w, "followed", on)
    w.said = []
    w.engine.tell = lambda what, detail="": w.said.append(what)

    def press(*pressed):
        for k in pressed:
            for key in ([k] if k in ("", "back", "left") else k):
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
    assert not life.followed and life.retouch.copy is None
    life.press("back", "back", "secret")
    life.wait(seconds=1.9)
    assert e.state == "idle" and life.retouch.copy is None


@pytest.mark.parametrize("ends", ["enter", "click", "dictation"])
def test_it_looks_when_something_else_happens(life, ends):
    e = life.engine
    e.typed.emit("ask kira", False)
    life.press(*["back"] * 4, "kyra")
    e.stroke.emit("") if ends == "enter" else e.lookedAway.emit()
    assert e.state == "notice" and not life.followed and life.retouch.copy is None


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


def test_nobody_is_asked_again_and_again(life):
    e = life.engine
    for n in range(4):
        e.typed.emit("ask kira", False)
        life.press(*["back"] * 4, "kyra", "")
        assert (e.state == "notice") == (n < 2)
        e.dismiss()
    assert not life.store.words()


def test_a_word_they_have_needs_no_question(life):
    life.store.add_word("Kyra")
    e = life.engine
    e.typed.emit("Ask kara", False)
    life.press(*["back"] * 4, "Kyra", "")
    assert e.state == "idle" and life.store.db.execute("SELECT heard FROM confusions WHERE typed='Kyra'").fetchone()[0] == "kara"


def test_switched_off_no_key_is_looked_at(life):
    life.config.data["notice_fixes"] = False
    life.engine.typed.emit("ask kira", False)
    assert not life.followed and life.retouch.copy is None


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
