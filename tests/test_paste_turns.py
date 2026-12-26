"""One paste after the other: who has the clipboard, when the next may begin, and what is left when something comes in between."""
import time

import days
import pytest

from sotto import engine
from test_paste import LONG, desk, end, terminal  # noqa: F401


@pytest.fixture
def board(desk):  # noqa: F811
    """The clipboard as other programs see it: what is read from it is what is on it."""
    desk.board.setMimeData(engine.plain("OLD"))
    desk.desk.read_clipboard = lambda found, until: found.update({"UTF8_STRING": desk.board.text().encode()}) or True
    return desk.board


@pytest.fixture
def as_windows(desk, monkeypatch):  # noqa: F811
    """There is nothing but Qt to read the clipboard with, and its number goes up with each change."""
    put, number = desk.board.setMimeData, [1]
    monkeypatch.setattr(engine, "WINDOWS", True)
    monkeypatch.setattr(engine, "MAC", False)
    monkeypatch.delattr(type(desk.desk), "read_clipboard")
    monkeypatch.setattr(desk.desk, "clipboard_serial", lambda: number[0])
    monkeypatch.setattr(desk.board, "setMimeData", lambda *a: (put(*a), number.insert(0, number[0] + 1))[0])
    desk.board.setMimeData(engine.plain("OLD"))


def answers(w, awake):
    """The program in front answers a ping whenever `awake` says so."""
    def ping(target):
        came = [0.0]

        def answered(last=False):
            came[0] = came[0] or (time.monotonic() if awake() else 0.0)
            return came[0]
        return answered
    w.desk.ping, w.desk.answers, w.desk.silent = ping, lambda target: True, lambda target: False


def ready(w, words, **more):
    """What was said is ready to be typed."""
    s = w.engine._new_session(w.desk.front)
    w.engine.pending.append(s)
    w.engine._on_done(s, {"raw": words, "text": words, "polished": False, **more})
    return s


def test_what_was_copied_comes_back_when_the_next_press_gave_nothing(desk):  # noqa: F811
    ready(desk, "First one.")
    ready(desk, "")
    assert desk.wait(lambda: desk.desk.pasted, 2) and desk.wait(lambda: desk.board.text() == "OLD", 3)
    assert not desk.engine.holding, "or the next thing that is copied would be replaced as well"


def test_an_instruction_about_highlighted_text_waits_for_the_text_before_it(desk, monkeypatch):  # noqa: F811
    """Its Ctrl+C needs the clipboard too. A slow program then got what had been copied before instead of the words."""
    d, board = desk.desk, desk.board
    d.paste = lambda target: engine.QTimer.singleShot(700, lambda: d.pasted.append(board.text()))
    d.owns_primary, d.copy = lambda: False, lambda target: board.setMimeData(engine.plain("what is highlighted"))
    ready(desk, "Some words.")
    assert desk.wait(lambda: board.text() == "Some words.", 2)
    desk.wait(seconds=0.15)
    s = desk.engine._new_session(d.front, True)
    desk.engine._read_selection(s)
    assert desk.wait(s.selected.is_set, 4) and d.pasted == ["Some words."] and s.selection == "what is highlighted"
    assert desk.wait(lambda: board.text() == "OLD", 3) and not desk.engine.working


# --- directly before the keys ------------------------------------------------------------------------------

def test_the_words_never_go_into_a_window_that_came_to_the_front_just_now(desk):  # noqa: F811
    ready(desk, "For the first window.")
    assert desk.wait(lambda: desk.board.text() == "For the first window.", 2) and not desk.desk.pasted
    desk.desk.front = {**desk.desk.front, "window": 2}
    assert desk.wait(lambda: desk.engine.notice == f"The window changed. Copied, so press {engine.PASTE}", 1)
    desk.wait(seconds=0.2)
    assert not desk.desk.pasted and desk.board.text() == "For the first window." and not desk.engine.working


def test_the_rest_of_a_long_text_stays_out_of_another_window(terminal):  # noqa: F811
    ready(terminal, LONG)
    assert terminal.wait(lambda: terminal.desk.pasted, 2)
    terminal.desk.front, n = {**terminal.desk.front, "window": 8}, len(terminal.desk.pasted)
    assert terminal.wait(lambda: "the end is missing there. All of it is copied" in terminal.engine.notice, 2)
    assert len(terminal.desk.pasted) == n and terminal.board.text() == LONG.strip() and not terminal.engine._parts


def test_what_was_typed_of_the_beginning_is_not_typed_again(terminal):  # noqa: F811
    """The window changes in the middle of what is typed early. Back in it, only what is missing follows."""
    s, home = terminal.talk(LONG.strip(), "Before the last."), terminal.desk.front
    assert terminal.wait(lambda: terminal.desk.pasted, 2)
    terminal.desk.front = {**home, "window": 8}
    assert terminal.wait(lambda: not terminal.engine._pasting, 2)
    assert s.sent == "".join(terminal.desk.pasted) and terminal.board.text() == "OLD" and not terminal.engine.notice
    terminal.desk.front = home
    terminal.engine._on_done(s, end(s, "Before the last.", "The end."))
    assert terminal.wait(lambda: "".join(terminal.desk.pasted) == LONG.strip() + " Before the last. The end.", 3)


def test_what_is_copied_just_before_the_keys_is_not_pasted_and_stays(desk, board):  # noqa: F811
    ready(desk, "Some words.")
    assert desk.wait(lambda: board.text() == "Some words.", 2) and not desk.desk.pasted
    board.setMimeData(engine.plain("a password"))
    assert desk.wait(lambda: desk.desk.pasted, 2) and desk.desk.pasted == ["Some words."]
    assert desk.wait(lambda: board.text() == "a password" and not desk.engine.holding, 3)


def test_what_is_copied_between_two_texts_stays_too(desk, board):  # noqa: F811
    desk.say("One.")
    board.setMimeData(engine.plain("NEW"))
    ready(desk, "Two.")
    assert desk.wait(lambda: desk.desk.pasted == ["One.", " Two."], 2) and desk.wait(lambda: board.text() == "NEW" and not desk.engine.holding, 3)


@pytest.mark.parametrize("held", [0.4, 60])
def test_a_program_that_keeps_the_clipboard_open(desk, as_windows, monkeypatch, held):  # noqa: F811
    """On Windows, Qt then gives up without a word, and what had been copied before was pasted."""
    monkeypatch.setattr(engine, "CLIPBOARD_S", 0.8)
    until, put = time.monotonic() + held, desk.board.setMimeData
    desk.board.setMimeData(engine.plain("a password"))
    monkeypatch.setattr(desk.board, "setMimeData", lambda *a: put(*a) if time.monotonic() > until else None)
    ready(desk, "Some words.")
    if held < 1:
        assert desk.wait(lambda: desk.desk.pasted, 3) and desk.desk.pasted == ["Some words."]
    else:
        assert desk.wait(lambda: desk.engine.notice.startswith("Another program was using the clipboard"), 3) and not desk.desk.pasted and not desk.engine.working


def test_a_program_that_copies_over_our_words_again_and_again(desk, board):  # noqa: F811
    """They would never be pasted, or something else would in their place. So they're left on the clipboard, and that is said."""
    put = board.setMimeData
    board.setMimeData = lambda data, *a: (put(data, *a), isinstance(data, engine.ClipboardText) and engine.QTimer.singleShot(10, lambda: put(engine.plain("something else"))))
    ready(desk, "Some words.")
    assert desk.wait(lambda: desk.engine.notice.startswith("Another program keeps changing the clipboard"), 3)
    assert not desk.desk.pasted and board.text() == "Some words." and not desk.engine.working


@pytest.mark.parametrize("target, talking, waits", [({}, False, True), ({"insert": True}, True, True), ({"insert": True, "xterm": True}, True, False), ({}, True, False)])
def test_a_key_that_is_pressed_in_the_last_moment(desk, monkeypatch, target, talking, waits):  # noqa: F811
    """Shift would turn Ctrl+V into something else, and Right Ctrl, held for the next dictation, does that to Shift+Insert."""
    monkeypatch.setattr(engine, "MAC", False)
    desk.engine.config.data["hotkey"] = "Control_R"
    desk.desk.front = {**desk.desk.front, **target}
    ready(desk, "Some words.")
    assert desk.wait(lambda: desk.board.text() == "Some words.", 2) and not desk.desk.pasted
    desk.engine.recorder, desk.desk.modifiers_down = object() if talking else None, lambda: True
    assert desk.wait(lambda: desk.desk.pasted, 0.4) is not waits
    desk.engine.recorder, desk.desk.modifiers_down = None, lambda: False
    assert desk.wait(lambda: desk.desk.pasted, 1) and desk.desk.pasted == ["Some words."]


# --- after them: a program that stands still, and who comes for the words ------------------------------------

@pytest.mark.parametrize("stops", [0.0, 0.15])
def test_nothing_else_goes_on_the_clipboard_while_the_program_stands_still(desk, monkeypatch, stops):  # noqa: F811
    """The keys wait in its queue, and it takes what is there when it gets to them: the next text twice, and this one never. `stops`: how long after the keys."""
    monkeypatch.setattr(engine, "COMES_S", 2.2)
    begun, first = [0.0], []
    answers(desk, lambda: not begun[0] or time.monotonic() < begun[0] + stops or time.monotonic() > begun[0] + 3)

    def paste(target):
        begun[0] = begun[0] or time.monotonic()
        engine.QTimer.singleShot(20 if first else 3020, lambda: desk.desk.pasted.append(desk.board.text()))
        first.append(1)
    desk.desk.paste = paste
    for words in ("One.", "Two.", "Three."):
        ready(desk, words)
    assert desk.wait(lambda: len(desk.desk.pasted) == 3, 7) and desk.desk.pasted == ["One.", " Two.", " Three."]


def test_a_program_that_wakes_up_much_later_still_finds_all_of_the_words(terminal, monkeypatch):  # noqa: F811
    """They stay on the clipboard as they are: Qt refuses a program that has asked for what was there before, and Ghostty then crashed with the next paste."""
    monkeypatch.setattr(engine, "PATIENT_S", 0.5)
    w, sent, put = terminal, [], []
    answers(w, lambda: len(sent) != 1)
    w.desk.paste = lambda target: (sent.append(1), put.append(w.board.mimeData()), len(sent) > 1 and w.desk.pasted.append(w.board.text()))
    ready(w, LONG)
    ready(w, "The next one.")
    assert w.wait(lambda: w.engine.notice.endswith("Your words go in as soon as it does"), 3)
    w.wait(seconds=0.5)
    assert w.board.mimeData() is put[0] and len(sent) == 1
    w.desk.pasted.append(w.board.text())  # now it comes for them
    sent.append(1)
    assert w.wait(lambda: len(w.desk.pasted) == 2, 3) and w.desk.pasted == [LONG, "The next one."] and w.wait(lambda: w.board.text() == "OLD", 3)


def test_a_program_that_never_wakes_up_does_not_hold_up_another_one(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "PATIENT_S", 0.5)
    first, paste, sent = desk.desk.front, desk.desk.paste, []
    answers(desk, lambda: not sent or desk.desk.front is not first)
    desk.desk.paste = sent.append
    ready(desk, "Some words.")
    assert desk.wait(lambda: "isn't answering" in desk.engine.notice, 3) and desk.board.text() == "Some words."
    desk.desk.front, desk.desk.paste = {**first, "window": 2}, paste
    ready(desk, "Others.")
    assert desk.wait(lambda: desk.desk.pasted == ["Others."], 3)


def test_a_beginning_that_nobody_took_is_still_to_come(terminal, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "COMES_S", 0.3)
    paste, terminal.desk.paste = terminal.desk.paste, lambda target: None
    s = terminal.talk(LONG.strip(), "Before the last.")
    assert s.sent and terminal.wait(lambda: not s.sent and not terminal.engine._pasting, 2)
    terminal.desk.paste = paste
    terminal.engine._on_done(s, end(s, "Before the last.", "The end."))
    assert terminal.wait(lambda: "".join(terminal.desk.pasted) == LONG.strip() + " Before the last. The end.", 3)
    assert terminal.wait(lambda: terminal.board.text() == "OLD", 3)


def test_a_clipboard_manager_that_only_looks_has_not_fetched_the_words(desk):  # noqa: F811
    slow = iter([600, 20])

    def paste(target):
        desk.board.mimeData().data(engine.PASSING)
        engine.QTimer.singleShot(next(slow), lambda: desk.desk.pasted.append(desk.board.text()))
    desk.desk.paste = paste
    ready(desk, "One.")
    ready(desk, "Two.")
    assert desk.wait(lambda: len(desk.desk.pasted) == 2, 4) and desk.desk.pasted == ["One.", " Two."]


@pytest.mark.parametrize("late", [None, 0, 30, 200])
def test_a_clipboard_manager_that_takes_over_our_words(desk, board, late):  # noqa: F811
    """What the user had copied comes back all the same, and only once: the manager takes that over as well."""
    put, given = board.setMimeData, []

    def take(data, *a):
        put(data, *a)
        given.append(words := data.text())
        put(engine.plain(words)) if late is None else engine.QTimer.singleShot(late, lambda: put(engine.plain(words)))
    board.setMimeData = take
    ready(desk, "Some words.")
    assert desk.wait(lambda: desk.desk.pasted, 2) and desk.wait(lambda: not desk.engine.holding, 5)
    desk.wait(seconds=0.3)
    assert desk.desk.pasted == ["Some words."] and board.text() == "OLD" and given.count("OLD") == 1


@pytest.mark.parametrize("late", [None, 30, 120])
def test_a_clipboard_manager_on_windows_is_not_written_over_again_and_again(desk, as_windows, late):  # noqa: F811
    put, given = desk.board.setMimeData, []
    desk.desk.paste = lambda target: engine.QTimer.singleShot(300, lambda: desk.desk.pasted.append(desk.board.text()))

    def take(data, *a):
        put(data, *a)
        given.append(words := data.text())
        put(engine.plain(words)) if late is None else engine.QTimer.singleShot(late, lambda: put(engine.plain(words)))
    desk.board.setMimeData = take
    ready(desk, "Some words.")
    assert desk.wait(lambda: not desk.engine.working and not desk.engine.holding, 5)
    desk.wait(seconds=0.4)
    assert desk.desk.pasted == ["Some words."] and desk.board.text() == "OLD" and given == ["Some words.", "OLD"] and not desk.engine.notice


# --- "press enter" --------------------------------------------------------------------------------------------

def test_enter_comes_before_the_next_text(desk):  # noqa: F811
    press = desk.desk.press_enter
    desk.desk.press_enter = lambda: (press(), desk.desk.pasted.append("<Enter>"))
    ready(desk, "Send it.", enter=True)
    ready(desk, "The next message.")
    assert desk.wait(lambda: len(desk.desk.pasted) == 3, 3) and desk.desk.pasted == ["Send it.", "<Enter>", "The next message."]


@pytest.mark.parametrize("what", ["window", "nobody", "failed", "held"])
def test_enter_goes_nowhere_else(desk, monkeypatch, what):  # noqa: F811
    monkeypatch.setattr(engine, "COMES_S", 0.4)
    monkeypatch.setattr(engine, "PATIENT_S", 0.3)
    d, paste = desk.desk, desk.desk.paste
    if what == "failed":
        answers(desk, lambda: False)
    if what == "nobody":
        d.paste = lambda target: d.pasted.append("")
    ready(desk, "Send it.", enter=True)
    if what == "failed":
        assert desk.wait(lambda: "isn't answering" in desk.engine.notice, 3)
        answers(desk, lambda: True)
        desk.engine.pasteLast()
    assert desk.wait(lambda: d.pasted, 3)
    if what == "window":
        d.front = {**d.front, "window": 2}
    if what == "held":  # the next dictation has begun, with a key that would make Ctrl + Enter of it
        desk.engine.recorder, d.modifiers_down = object(), lambda: True
    desk.wait(seconds=1)
    assert not d.enters
    if what == "held":
        desk.engine.recorder, d.modifiers_down, d.paste = None, lambda: False, paste
        assert desk.wait(lambda: d.enters == 1, 1)
    assert desk.wait(lambda: not desk.engine.working, 2)


# --- what the user had copied, when it takes long ----------------------------------------------------------------

def test_a_big_picture_is_read_while_somebody_talks(desk, monkeypatch):  # noqa: F811
    """A program that never answers for one of its forms isn't asked again when the key comes up. The words don't wait for it once more, and it's said that the rest is gone."""
    monkeypatch.setattr(engine, "CLIPBOARD_S", 0.8)
    monkeypatch.setattr(engine, "TALKING_S", 1)
    e, asked = desk.engine, []

    def read(found, until):
        asked.append(until - time.monotonic())
        found["UTF8_STRING"] = b"OLD"
        time.sleep(max(0, until - time.monotonic()))
        return False
    desk.desk.read_clipboard = read
    e.recorder = object()
    e._look_at_clipboard()
    desk.wait(seconds=1.2)
    e.recorder = None
    e._look_at_clipboard()  # as in stop()
    begun = time.monotonic()
    ready(desk, "Some words.")
    assert desk.wait(lambda: desk.board.text() == "Some words.", 1) and time.monotonic() - begun < 0.6 and len(asked) == 1 and asked[0] > 0.9
    assert desk.wait(lambda: e.notice == "What you had copied couldn't be kept", 3) and desk.board.text() == "OLD"


def test_what_goes_back_on_the_clipboard_is_tried_again_on_windows(desk, as_windows, monkeypatch):  # noqa: F811
    desk.say("Some words.")
    until, put = time.monotonic() + 1.2, desk.board.setMimeData
    monkeypatch.setattr(desk.board, "setMimeData", lambda *a: put(*a) if time.monotonic() > until else None)
    assert desk.wait(lambda: not desk.engine.holding, 3) and desk.wait(lambda: desk.board.text() == "OLD", 2)


# --- what is said about it, and what comes after --------------------------------------------------------------------

@pytest.mark.parametrize("copies", [False, True])
def test_somebody_who_talks_again_is_told_afterwards(desk, copies):  # noqa: F811
    e = desk.engine
    e.recorder = object()
    e._leave("These words went nowhere.", "The window changed")
    e._set("recording")
    desk.wait(seconds=0.1)
    assert e.state == "recording"
    if copies:
        desk.board.setMimeData(engine.plain("NEW"))
    e.recorder = None
    e._set("idle")
    desk.wait(seconds=0.1)
    assert (e.notice, e.detail) == (("", "") if copies else ("The window changed", "These words went nowhere.")) and not e._unsaid


def test_the_button_does_what_the_message_says(desk):  # noqa: F811
    """A failed dictation came up while there was another message with a button, and "Try again" did what that one offered."""
    e, opened = desk.engine, []
    s = e._new_session(desk.desk.front)
    s.pcm = [b"\0\0" * 1600]
    e.pending.append(s)
    e.offer("Your notes are ready", "Open", lambda: opened.append(1))
    e._on_done(s, {"error": "The speech server took too long"})
    assert e.action == "Try again"
    e.act()
    assert e.pending and not opened


@pytest.mark.parametrize("read", [False, True])
def test_undo_of_a_cancelled_instruction_knows_what_is_highlighted(desk, read):  # noqa: F811
    e, d = desk.engine, desk.desk
    d.owns_primary, d.copy = lambda: False, lambda target: desk.board.setMimeData(engine.plain("what is highlighted"))
    old = e._new_session(d.front, True)
    if read:
        old.selection = "what was highlighted then"
        old.selected.set()
    e.last = old
    e._set("notice", "Cancelled", "Undo")
    e.act()
    again = e.pending[-1]
    assert desk.wait(again.selected.is_set, 3) and again.selection == ("what was highlighted then" if read else "what is highlighted")


def test_the_last_one_again_after_a_restart(desk):  # noqa: F811
    """A later correction in the history has to reach it, and if it fails, all of it is copied and not one part."""
    e = desk.engine
    id_ = desk.store.add("ask kowalsky", "Ask Kowalsky.", "Slack", 2, 100, False, True)
    e.pasteLast()
    assert desk.wait(lambda: desk.desk.pasted == ["Ask Kowalsky."], 2) and (e._last_text, e._last_id, e._last_raw) == ("Ask Kowalsky.", id_, "ask kowalsky")
    e.corrected(id_, "Ask Kowalsky.", "Ask Kowalski.")
    e.pasteLast()
    assert desk.wait(lambda: desk.desk.pasted[1:] == ["Ask Kowalski."], 3)


def test_a_click_on_the_pill_or_into_a_terminal_glues_nothing_together(desk):  # noqa: F811
    """On Windows clicks are asked for, and those on the pill are among them. Terminals there and on a Mac are only known as windows for texts in parts."""
    e, clicks = desk.engine, []
    desk.desk.clicked = lambda: bool(clicks and clicks.pop())
    assert desk.say("One.") == "One."
    e.on_us = lambda: True
    clicks.append(True)
    assert desk.say("Two.") == " Two."
    e.on_us = lambda: False
    clicks.append(True)
    assert desk.say("Three.") == "Three.", "elsewhere, it puts the cursor somewhere"
    desk.desk.front = {**desk.desk.front, "class": "WindowsTerminal", "parts": True}
    assert desk.say("Four.") == "Four."
    clicks.append(True)
    assert desk.say("Five.") == " Five."


# --- many made-up days ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("may", ["windows", "windows keys enter", "still", "still enter windows", "manager", "manager windows enter"])
def test_whatever_happens_each_text_arrives_once_or_is_left_with_a_message(monkeypatch, may):
    wrong = {n: found for n in range(150) if (found := days.day(monkeypatch, n, set(may.split())))}
    assert not wrong
