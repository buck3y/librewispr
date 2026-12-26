"""What a paste leaves behind: on the clipboard, and before the next words. The clipboard here is a stand-in. The real one: tests/tools/platform_e2e.py."""
import time

import pytest
from PySide6.QtCore import QMimeData, QTimer
from PySide6.QtGui import QClipboard

from sotto import app, engine


class Board:
    """A clipboard that belongs to this program, as on X11 after a paste."""
    Mode = QClipboard.Mode

    def __init__(self):
        self.on = {self.Mode.Clipboard: QMimeData(), self.Mode.Selection: QMimeData()}

    def setMimeData(self, data, mode=QClipboard.Mode.Clipboard):
        self.on[mode] = data

    def mimeData(self, mode=QClipboard.Mode.Clipboard):
        return self.on[mode]

    def text(self, mode=QClipboard.Mode.Clipboard):
        return self.on[mode].text()

    def clear(self):
        self.on[self.Mode.Clipboard] = QMimeData()

    def ownsClipboard(self):
        return True


class Desk:
    """One app in front, which fetches what is pasted a moment later."""
    def __init__(self, board):
        self.board, self.pasted, self.enters = board, [], 0
        self.front = {"class": "gedit", "title": "", "terminal": False, "window": 1, "pid": 0}

    def focused(self):
        return self.front

    def read_clipboard(self, found, until):
        found["UTF8_STRING"] = b"OLD"
        return True

    def paste(self, target):
        QTimer.singleShot(20, lambda: self.pasted.append(self.board.text()))

    def press_enter(self):
        self.enters += 1

    def modifiers_down(self):
        return False

    def clicked(self):
        return False

    def clipboard_serial(self):
        return 0

    def key_down(self, _):
        return False

    def shift_down(self):
        return False


@pytest.fixture
def desk(window, monkeypatch):
    w = window()
    board = Board()
    for module in (engine, app):
        monkeypatch.setattr(module, "QGuiApplication", type("App", (), {"clipboard": staticmethod(lambda: board)}))
    w.board, w.desk = board, Desk(board)
    w.engine.desktop = w.desk

    def say(words, **more):
        e, n = w.engine, len(w.desk.pasted)
        s = e._new_session(w.desk.front)
        e.pending.append(s)
        e._on_done(s, {"raw": words, "text": words, "polished": False, **more})
        assert w.wait(lambda: len(w.desk.pasted) > n, 2)
        return w.desk.pasted[-1]
    w.say = say
    return w


def test_what_was_copied_before_comes_back(desk):
    desk.say("Some words.")
    assert desk.board.text() == "Some words." and desk.wait(lambda: desk.board.text() == "OLD", 3)


@pytest.mark.parametrize("late", [300, 1000, 3000])
def test_a_slow_app_never_gets_what_was_copied_before(desk, late):
    """In 0.9.1 to 0.9.3 our own look at the words counted as the app's, and the old clipboard came back after 0.8 seconds."""
    desk.desk.paste = lambda target: QTimer.singleShot(late, lambda: desk.desk.pasted.append(desk.board.text()))
    s = desk.engine._new_session(desk.desk.front)
    desk.engine.pending.append(s)
    desk.engine._on_done(s, {"raw": "Some words.", "text": "Some words.", "polished": False})
    assert desk.wait(lambda: desk.desk.pasted, 5) and desk.desk.pasted == ["Some words."]
    assert desk.wait(lambda: desk.board.text() == "OLD", 3)


def test_the_next_words_wait_until_the_app_has_fetched_the_ones_before(desk):
    """Until 0.9.3 they went on the clipboard at once. A busy app then got them twice, and the ones before never."""
    late = iter([900, 20, 700, 20])
    desk.desk.paste = lambda target: QTimer.singleShot(next(late), lambda: desk.desk.pasted.append(desk.board.text()))
    for words in ("One.", "Two.", "Three.", "Four."):
        s = desk.engine._new_session(desk.desk.front)
        desk.engine.pending.append(s)
        desk.engine._on_done(s, {"raw": words, "text": words, "polished": False})
    assert desk.wait(lambda: len(desk.desk.pasted) == 4, 12) and desk.desk.pasted == ["One.", " Two.", " Three.", " Four."]


def test_something_copied_right_after_a_paste_stays_and_holds_nothing_up(desk):
    """Chrome gets a moment to put the words in. Whoever copies something just then keeps it, and can go on dictating."""
    desk.say("Some words.")
    desk.board.setMimeData(engine.plain("NEW"))
    assert desk.wait(lambda: not desk.engine.working, 1) and desk.board.text() == "NEW"
    assert desk.say("More.") == " More." and desk.wait(lambda: desk.engine._ours is None, 3)


def test_enter_is_pressed_when_the_words_are_there(desk):
    """Chrome puts them in 0.2 seconds after it has fetched them."""
    s = desk.engine._new_session(desk.desk.front)
    desk.engine.pending.append(s)
    desk.engine._on_done(s, {"raw": "Send it.", "text": "Send it.", "polished": False, "enter": True})
    assert desk.wait(lambda: desk.desk.pasted, 2)
    desk.wait(seconds=0.25)
    assert not desk.desk.enters and desk.wait(lambda: desk.desk.enters == 1, 1)


def test_no_keys_before_the_window_in_front_has_answered(desk):
    answer = [0.0]
    desk.desk.ping, desk.desk.answers, desk.desk.silent = lambda target: lambda last=False: answer[0], lambda target: True, lambda target: False
    s = desk.engine._new_session(desk.desk.front)
    desk.engine.pending.append(s)
    desk.engine._on_done(s, {"raw": "Some words.", "text": "Some words.", "polished": False})
    desk.wait(seconds=0.6)
    assert not desk.desk.pasted and desk.engine.working
    answer[0] = time.monotonic()
    assert desk.wait(lambda: desk.desk.pasted == ["Some words."], 2)


def test_a_window_that_never_answers_leaves_the_words_copied(desk, monkeypatch):
    monkeypatch.setattr(engine, "PATIENT_S", 0.3)
    desk.desk.ping, desk.desk.answers, desk.desk.silent = lambda target: lambda last=False: 0.0, lambda target: True, lambda target: False
    s = desk.engine._new_session(desk.desk.front)
    desk.engine.pending.append(s)
    desk.engine._on_done(s, {"raw": "Some words.", "text": "Some words.", "polished": False})
    assert desk.wait(lambda: "isn't answering" in desk.engine.notice, 2) and not desk.desk.pasted and not desk.engine.working
    desk.wait(seconds=0.5)
    assert desk.board.text() == "Some words."


def test_a_program_that_cannot_answer_gets_the_words_all_the_same(desk):
    """Programs made with Qt say that they answer a ping, and never do."""
    desk.desk.ping, desk.desk.answers, desk.desk.silent = lambda target: lambda last=False: 0.0, lambda target: False, lambda target: False
    s = desk.engine._new_session(desk.desk.front)
    desk.engine.pending.append(s)
    desk.engine._on_done(s, {"raw": "Some words.", "text": "Some words.", "polished": False})
    assert desk.wait(lambda: desk.desk.pasted == ["Some words."], 1.5)


def test_another_window_came_to_the_front_meanwhile(desk):
    answer = [0.0]
    desk.desk.ping, desk.desk.answers, desk.desk.silent = lambda target: lambda last=False: answer[0], lambda target: True, lambda target: False
    s = desk.engine._new_session(desk.desk.front)
    desk.engine.pending.append(s)
    desk.engine._on_done(s, {"raw": "Some words.", "text": "Some words.", "polished": False})
    desk.wait(seconds=0.5)
    desk.desk.front, answer[0] = {**desk.desk.front, "window": 9}, time.monotonic()
    assert desk.wait(lambda: "window changed" in desk.engine.notice, 2) and not desk.desk.pasted and desk.board.text() == "Some words."


def test_an_app_that_is_as_fast_as_the_clock(desk):
    """On Windows the words are fetched before the clock has moved on. What was copied before still comes back after a second, not after seven."""
    desk.desk.paste = lambda target: desk.desk.pasted.append(desk.board.text())
    desk.say("Some words.")
    assert desk.wait(lambda: desk.board.text() == "OLD", 2)


def test_a_slow_program_still_gets_the_words(desk, monkeypatch):
    """Some take seconds before they ask for what was pasted. Putting the old clipboard back before that would paste that instead."""
    monkeypatch.setattr(desk.desk, "paste", lambda target: QTimer.singleShot(1500, lambda: desk.desk.pasted.append(desk.board.text())))
    assert desk.say("Some words.") == "Some words."


@pytest.mark.parametrize("key, waits", [("Control_Super", True), ("Alt_R", True), ("Control_R", False), ("Caps_Lock", False)])
def test_a_paste_waits_when_the_next_dictation_would_make_another_shortcut_of_it(desk, monkeypatch, key, waits):
    """Ctrl + V while Super is held is Ctrl + Super + V."""
    monkeypatch.setattr(engine, "MAC", False)
    e = desk.engine
    e.config.data["hotkey"] = key
    s = e._new_session(desk.desk.front)
    e.pending.append(s)
    e._on_done(s, {"raw": "One.", "text": "One.", "polished": False})
    assert desk.wait(lambda: desk.board.text() == "One.", 3) and not desk.desk.pasted, "it's on the clipboard, and the keys come in a moment"
    e.recorder, desk.desk.modifiers_down = object(), lambda: True
    assert desk.wait(lambda: desk.desk.pasted, 0.5) is not waits
    e.recorder, desk.desk.modifiers_down = None, lambda: False
    assert desk.wait(lambda: desk.desk.pasted, 1) and desk.desk.pasted == ["One."]


def test_what_is_copied_in_sottos_own_window_soon_after_stays(desk):
    desk.say("Some words.")
    desk.wait(seconds=0.2)
    desk.hub.copy("NEW")  # the copy button of another dictation
    desk.wait(seconds=1.4)
    assert desk.board.text() == "NEW"


def test_what_could_not_be_typed_soon_after_a_paste_stays_too(desk):
    desk.say("Some words.")
    desk.wait(seconds=0.2)
    desk.engine._leave("The next words.")
    desk.wait(seconds=1.4)
    assert desk.board.text() == "The next words." and not desk.engine._pasting


def test_xterm_pastes_what_is_highlighted_so_that_has_to_be_the_words(desk):
    desk.board.setMimeData(engine.plain("something else that is highlighted"), QClipboard.Mode.Selection)
    desk.say("Some words.")
    assert desk.board.text(QClipboard.Mode.Selection) == "something else that is highlighted"  # nobody else needs it
    desk.desk.front = {**desk.desk.front, "class": "XTerm", "insert": True}
    desk.say("Some words.")
    assert desk.board.text(QClipboard.Mode.Selection) == "Some words."


def test_a_space_only_where_the_last_words_stand(desk):
    assert desk.say("One.") == "One." and desk.say("Two.") == " Two."
    first, desk.desk.front = desk.desk.front, {**desk.desk.front, "window": 2}  # another window of the same app
    assert desk.say("Three.") == "Three." and desk.say("Four.") == " Four."
    desk.desk.front = first
    assert desk.say("Five.") == "Five."


def test_reading_back_clicking_and_thinking_dont_glue_sentences_together(desk, monkeypatch):
    """In a terminal, a click moves no cursor. Any key does, or it sends what is there."""
    e = desk.engine
    desk.desk.front = {**desk.desk.front, "class": "com.mitchellh.ghostty", "terminal": True}
    assert desk.say("One.") == "One."
    e._on_key("click", time.monotonic())
    assert desk.say("Two.") == " Two."
    began = time.monotonic
    monkeypatch.setattr(engine.time, "monotonic", lambda: began() + 900)
    assert desk.say("Three, after a quarter of an hour.").startswith(" Three")
    e._on_key("other", time.monotonic())
    assert desk.say("Four.") == "Four.", "something was typed, perhaps Enter"
    desk.desk.front = {**desk.desk.front, "class": "Slack", "terminal": False, "window": 3}
    assert desk.say("Five.") == "Five." and desk.say("Six.") == " Six."
    e._on_key("click", time.monotonic())
    assert desk.say("Seven.") == "Seven.", "elsewhere, it puts the cursor somewhere"


def chat(desk, words, **more):
    """As in a chat: heard with a full stop, written without."""
    return desk.say(words.removesuffix("."), raw=words, **more)


@pytest.mark.parametrize(("first", "then", "put"), [
    ("Fix the import.", "Run the tests.", ". Run the tests"),
    ("Fix the import.", "run the tests.", ". run the tests"),
    ('He said "yes".', "And I agreed.", ". And I agreed"),
    ("Look in ~/notes.", "Then stop.", " Then stop"),        # it would become part of the path
    ("Ask jane@example.com.", "Then stop.", " Then stop"),
    ("Open app.py.", "Then stop.", " Then stop"),
    ("Run it with --all.", "Then stop.", " Then stop"),
    ("Fix the import.", "-la.", " -la"),
])
def test_two_quick_dictations_are_two_sentences(desk, first, then, put):
    assert chat(desk, first) == first.removesuffix(".") and chat(desk, then) == put


def test_the_parts_of_one_dictation_are_sentences_too(desk):
    """Each part is cleaned like a message of its own, and in a chat that has no full stop."""
    s = desk.engine._new_session(desk.desk.front)
    s._blocks = [("One question is still open.", "One question is still open", True, "One question is still open", 0.0), ("Is it done?", "Is it done?", True, "Is it done?", 0.0),
                 ("Look in ~/notes.", "Look in ~/notes", True, "Look in ~/notes", 0.0), ("Do that.", "Do that", True, "Do that", 0.0)]
    assert s._joined(1) == "One question is still open. Is it done? Look in ~/notes Do that" == s._joined(3)
    s.may_begin = True
    s._blocks[0] = ("One long question is still open.",) + ("One long question is still open" * 9,) * 3 + (0.0,)
    assert s.so_far() and s._joined(1).startswith(s.so_far())  # what is typed early stays the beginning of all of it


def test_a_full_stop_only_where_one_was_left_out(desk):
    assert desk.say("Is it done?") and desk.say("Good.") == " Good."  # said and written with its own sign
    assert chat(desk, "Fix it.") == " Fix it" and desk.say("and then", raw="and then") == ". and then"
    assert chat(desk, "Go on.") == " go on"  # nobody heard a full stop before this, so the sentence goes on
    desk.engine._moved(False)  # somebody typed
    assert chat(desk, "New one.") == "New one"
    chat(desk, "Send it.", enter=True)
    desk.wait(seconds=0.3)
    assert chat(desk, "The next message.") == "The next message"


def test_the_last_one_is_still_known_without_the_full_stop_before_it(desk):
    chat(desk, "Fix the import.")
    chat(desk, "Run the tests.")
    assert desk.engine._last_text == "Run the tests" and desk.engine.where("Run the tests")


def nowhere(desk, monkeypatch):
    """No program fetches the words."""
    monkeypatch.setattr(desk.desk, "paste", lambda target: desk.desk.pasted.append("") or None)
    monkeypatch.setattr(engine, "NOBODY_S", 0.3)


def test_words_that_no_text_box_took_stay_copied(desk, monkeypatch):
    nowhere(desk, monkeypatch)
    desk.say("Some words.")
    assert desk.wait(lambda: desk.engine.notice.startswith("Copied. Click a text box"), 2) and desk.engine.detail == "Some words."
    assert desk.wait(lambda: desk.engine._ours is None, 9)
    assert desk.board.text() == "Some words."  # and not what had been copied before


def test_a_program_that_takes_its_time_ends_the_message(desk, monkeypatch):
    nowhere(desk, monkeypatch)
    desk.say("Some words.")
    assert desk.wait(lambda: desk.engine.notice.startswith("Copied. Click a text box"), 2)
    assert desk.board.text() == "Some words."  # now it comes
    assert desk.wait(lambda: desk.engine._state == "idle", 1) and desk.wait(lambda: desk.board.text() == "OLD", 3)


def test_no_second_space_after_a_line_break(desk):
    assert desk.say("A list:\n- one\n") and desk.say("Two.") == "Two."


def test_no_space_after_press_enter(desk):
    desk.say("On my way.", enter=True)
    assert desk.wait(lambda: desk.desk.enters == 1, 2)
    assert desk.say("See you there.") == "See you there."


# --- a long dictation into a terminal: what is finished goes in at once, the last sentence follows -------------------------------------

LONG = "This is what I said first, and it goes on for quite a while, because there's a lot to explain about it. " * 9


@pytest.fixture
def terminal(desk):
    desk.desk.front = {"class": "ghostty", "title": "", "terminal": True, "window": 7, "pid": 0}

    def talk(*blocks):
        s = desk.engine._new_session(desk.desk.front)
        desk.engine.pending.append(s)
        s._blocks += [(b, b, False, b, 0.0) for b in blocks]
        s.client = type("Client", (), {"hurry": lambda self: None})()
        desk.engine._begin(s)
        s.finish(b"", 0.0)
        return s
    desk.talk = talk
    return desk


def end(s, *blocks, **more):
    words = engine.text.join([b[1] for b in s._blocks[:-1]] + list(blocks))
    return {"raw": words, "text": words, "polished": False, **more}


def test_the_finished_part_of_a_long_dictation_does_not_wait_for_the_end(terminal):
    w = terminal
    s = w.talk(LONG.strip(), "The block before the last.")
    assert w.wait(lambda: len(w.desk.pasted) >= 1, 1), "nobody has heard the last sentence yet"
    w.engine._on_done(s, end(s, "The block before the last.", "And the end.", enter=True))
    assert w.wait(lambda: "".join(w.desk.pasted).endswith("And the end."), 3)
    assert "".join(w.desk.pasted) == LONG.strip() + " The block before the last. And the end." and all(len(p) <= 700 for p in w.desk.pasted)
    assert w.wait(lambda: w.desk.enters == 1, 1), "enter only after everything"
    assert w.engine._last_text.startswith(LONG[:50]) and w.engine._last_text.endswith("And the end."), "paste it again: all of it"
    w.engine._on_done(s := w.talk("Short.", "Next."), end(s, "Next."))
    assert w.wait(lambda: w.desk.pasted[-1].endswith("Short. Next."), 2) and s.sent == "", "a short one goes in as a whole"


def test_scratch_that_at_the_end_still_works(terminal):
    w = terminal
    s = w.talk(LONG.strip(), "Send it on Monday.")
    w.engine._on_done(s, end(s, "Send it on Tuesday."))
    assert w.wait(lambda: "".join(w.desk.pasted).endswith("Tuesday."), 3) and "Monday" not in "".join(w.desk.pasted)


def test_the_end_never_goes_into_another_window(terminal):
    w = terminal
    s = w.talk(LONG.strip(), "Before the last.")
    w.wait(lambda: not w.engine._pasting and w.desk.pasted, 3)
    w.desk.front, n = {**w.desk.front, "window": 8}, len(w.desk.pasted)
    w.engine._on_done(s, end(s, "Before the last.", "The end."))
    w.wait(seconds=0.5)
    assert len(w.desk.pasted) == n and w.board.text().startswith(LONG[:50]) and w.board.text().endswith("The end."), "all of it is on the clipboard"
    assert "copied" in w.engine._notice and not w.engine._pasting
    s = w.talk(LONG.strip(), "One more.")
    w.desk.front = {**w.desk.front, "window": 9}  # changed in the same moment
    s2 = w.engine._new_session(None)
    assert s.sent and not s2.may_begin


def test_a_key_that_is_still_held_loses_nothing(terminal):
    w = terminal
    w.desk.modifiers_down = lambda: True
    s = w.talk(LONG.strip(), "Before the last.")
    assert s.sent and w.wait(lambda: s.sent == "", 8) and w.desk.pasted == [], "nothing could be typed"  # after 1.5 seconds, more on a slow computer
    w.desk.modifiers_down = lambda: False
    w.engine._on_done(s, end(s, "Before the last.", "The end."))
    assert w.wait(lambda: "".join(w.desk.pasted).endswith("The end."), 4) and "".join(w.desk.pasted).startswith(LONG[:50])


def test_trying_again_does_not_type_the_beginning_twice(terminal):
    w = terminal
    s = w.talk(LONG.strip(), "Before the last.")
    w.wait(lambda: not w.engine._pasting and w.desk.pasted, 3)
    w.engine._on_done(s, {"error": "The speech model stopped working"})
    assert w.engine._action == "Try again"
    w.engine.last.pcm = []
    w.monkey = w.engine._new_session
    w.engine.act()
    again = w.engine.pending[-1]
    assert again.sent == s.sent and not again.may_begin
    w.engine._on_done(again, end(s, "Before the last.", "The end."))
    assert w.wait(lambda: "".join(w.desk.pasted).endswith("The end."), 3) and "".join(w.desk.pasted).count("Before the last.") == 1


# --- into a text that is there already ----------------------------------------------------------------------------

def dictated(desk, words, *there, meanwhile=lambda: None, wait=0.15, **more):
    """A whole dictation into a program that tells what stands around its cursor: before, after, marked."""
    e, n = desk.engine, len(desk.desk.pasted)
    desk.desk.around = lambda: time.sleep(more.pop("slow", 0)) or (*there, "", "")[:3]
    s = e._new_session(desk.desk.front)
    e.pending.append(s)
    e._look_around(s)
    desk.wait(seconds=wait)
    meanwhile()
    e._on_done(s, {"raw": words, "text": words, "polished": False, **more})
    assert desk.wait(lambda: len(desk.desk.pasted) > n, 2)
    return desk.desk.pasted[-1]


def test_words_go_into_the_middle_of_a_sentence(desk):
    assert dictated(desk, "Quickly.", "We should do this", " and then leave.") == " quickly"
    assert desk.engine.last_text()[1] == "quickly"  # what is there now, for whoever puts it right


def test_what_follows_our_own_words_is_a_new_sentence(desk):
    desk.say("Fix the import", raw="Fix the import.")
    assert dictated(desk, "Then run the tests", "Fix the import", raw="Then run the tests.") == ". Then run the tests"
    assert dictated(desk, "And stop.", "Fix the import. Then run the tests", " now") == ". And stop"


def test_a_message_that_was_sent_with_the_mouse_leaves_no_space_behind(desk):
    """The box is empty again, though our own words were the last thing that was typed into it."""
    desk.say("Some words.")
    assert dictated(desk, "More words.", "") == "More words."


@pytest.mark.parametrize("what", ["typed", "slow", "nothing", "broken"])
def test_when_the_place_is_not_known_the_words_stay_as_they_are(desk, what):
    e = desk.engine
    if what == "typed":
        assert dictated(desk, "Quickly.", "We should do this", meanwhile=lambda: e._moved(False)) == "Quickly."
    elif what == "slow":
        assert dictated(desk, "Quickly.", "We should do this", slow=0.5, wait=0.01) == "Quickly."
        desk.wait(lambda: not e._looking.is_alive(), 2)
    else:
        desk.desk.around = (lambda: None) if what == "nothing" else lambda: 1 / 0
        s = e._new_session(desk.desk.front)
        e.pending.append(s)
        e._look_around(s)
        desk.wait(seconds=0.1)
        e._on_done(s, {"raw": "Quickly.", "text": "Quickly.", "polished": False})
        assert desk.wait(lambda: desk.desk.pasted, 2) and desk.desk.pasted == ["Quickly."]


def test_line_breaks_that_were_said_stay(desk):
    assert dictated(desk, "\nBuy milk.\n", "We need", "more") == "\nBuy milk.\n"


@pytest.mark.parametrize("first, raw, then, put", [
    ("If it rains,", "If it rains,", "We stay at home.", " we stay at home."),
    ("I want you to", "I want you to", "Look at London first.", " look at London first."),
    ("I want you to go to", "I want you to go to", "London.", " London."),
    ("Fix the import", "Fix the import.", "Then run the tests", ". Then run the tests"),   # that was a whole sentence
    ("Fix the import.", "Fix the import.", "Then run the tests.", " Then run the tests."),
    ("Is it done?", "Is it done?", "Because I need it.", " Because I need it."),
    ("Three things:", "Three things:", "Milk, bread and eggs.", " Milk, bread and eggs."),
    ("東京", "東京", "大阪", "大阪"),
])
def test_a_sentence_that_broke_off_goes_on(desk, first, raw, then, put):
    """Everywhere, also where nothing tells what stands at the cursor: our own last words are known."""
    desk.say(first, raw=raw)
    assert desk.say(then) == put


def test_after_a_click_it_is_a_sentence_of_its_own(desk):
    desk.say("If it rains,")
    desk.engine._moved(True)
    assert desk.say("We stay at home.") == "We stay at home."
