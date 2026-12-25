import sys
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import Qt

from sotto import system, teach
from sotto.store import Store

HERE = Path(__file__).parent


@pytest.mark.parametrize("full, name", [("Kyra Nguyen,,,", "Kyra Nguyen"), ("Sam", "Sam"), ("Kyra van der Berg", "Kyra van der Berg"), ("Dr. José O'Brien", "Dr. José O'Brien"),
                                        ("sam", ""), ("mjohnson", ""), ("Ubuntu", ""), ("Live session user", ""), ("Home PC", ""), ("4711", ""), ("Admin", ""), ("", "")])
def test_the_account_only_gives_a_name_that_looks_like_one(full, name):
    assert teach.own_name(full) == name


def test_names_are_taught_one_by_one():
    assert teach.words_of("Kyra Nguyen", "Kubernetes, Priya,, Maple Avenue\nkubernetes") == ["Kyra", "Nguyen", "Kubernetes", "Priya", "Maple Avenue"]
    assert teach.words_of("kyra van der Berg", "") == ["kyra van der Berg"] and teach.words_of("Kyra van der Berg", "") == ["Kyra", "van der Berg"]
    assert teach.words_of("kyra nguyen", "") == ["Kyra", "Nguyen"] and teach.words_of("José Łukasz Ötzi", "") == ["José", "Łukasz", "Ötzi"]
    assert teach.words_of("Dr. J. Smith", "") == ["Smith"] and teach.words_of("  ", " , x, \n") == []


@pytest.mark.parametrize("words, heard, found", [
    ("Kyra Nguyen Kubernetes", "Kira Win, Cooper Netties.", ["Kira", "Win", "Cooper Netties"]),
    ("Kyra Nguyen Kubernetes", "Um, my name is Kira Win and I use Kubernetes.", ["Kira", "Win", "Kubernetes"]),
    ("Kyra Priya Tailscale", "Kira. Pria. Tail scale. Okay, that's it.", ["Kira", "Pria", "Tail scale"]),
    ("Siobhan", "Chevonne.", ["Chevonne"]),  # it sounds like nothing in the name, but nothing else was said
    ("Kyra Priya", "Priya.", ["", "Priya"]),
    ("Kyra Nguyen Priya", "What time is dinner today, and who is cooking?", ["", "", ""]),
    ("Kyra Priya", "", ["", ""]),
])
def test_what_was_heard_is_found_for_each_word(words, heard, found):
    assert teach.match(words.split(), heard) == found


def test_what_was_misheard_comes_out_right_from_then_on():
    s = Store(":memory:")
    assert teach.keep(s, "Kyra", "Kira") == "sure" and teach.keep(s, "Kubernetes", "Kubernetes") == "right" and teach.keep(s, "Siobhan", "Chevonne") == "sure"
    assert teach.keep(s, "Nguyen", "win") == "fits" and teach.keep(s, "Claude Code", "cloud code") == "sure" and teach.keep(s, "Anoushka", "") == "missed"
    said = "Tell Kira and Chevonne that we win if cloud code runs on Kubernetes"
    assert s.personal().fix(said)[0] == "Tell Kyra and Siobhan that we win if Claude Code runs on Kubernetes"  # an everyday word is still one
    assert {w["word"]: (w["sounds"], w["source"]) for w in s.words()}["Kyra"] == ("Kira", "you") and len(s.words()) == 6


def test_teaching_a_word_again_adds_to_what_is_known():
    s = Store(":memory:")
    s.add_word("kyra", "kyrra")
    teach.keep(s, "Kyra", "Kira")
    teach.keep(s, "Kyra", "Kira")
    assert [(w["word"], w["sounds"]) for w in s.words()] == [("Kyra", "kyrra, Kira")]


def test_loudness_ignores_a_click_at_the_start():
    hum = (np.sin(np.arange(32000) / 8) * 60).astype("<i2")
    hum[:200] = 30000
    assert -60 < teach.loudness(hum.tobytes()) < teach.FAINT_DB < teach.loudness((hum * 0 + np.sin(np.arange(32000) / 8) * 6000).astype("<i2").tobytes())
    assert teach.loudness(b"") == teach.loudness(bytes(64000)) == -180


def test_the_microphone_has_a_name(monkeypatch):
    monkeypatch.setattr(teach, "microphones", lambda: [{"value": "", "label": "System default"}, {"value": "usb", "label": "USB headset"}])
    monkeypatch.setattr(teach, "LINUX", True)
    monkeypatch.setattr(teach.subprocess, "run", lambda cmd, **k: type("Done", (), {"stdout": "usb\n"})())
    assert teach.microphone("usb") == teach.microphone("") == "USB headset" and teach.microphone("gone") == ""


def speak(w, monkeypatch, heard, tmp_path, loud=1.0, seconds=1.2):
    """Hold the key and say something, with a stand-in for the microphone and for the speech model."""
    sound = tmp_path / "said.pcm"
    pcm = np.frombuffer((HERE / "data/speech.wav").read_bytes()[44:], "<i2")
    sound.write_bytes((pcm * loud).astype("<i2").tobytes())
    w.config.data["mic_command"] = f'"{sys.executable}" "{HERE / "tools/fake_mic.py"}" "{sound}"'
    monkeypatch.setattr(w.client, "transcribe", lambda pcm, *a, **k: heard)
    monkeypatch.setattr(w.client, "clean", lambda *a, **k: pytest.fail("no clean-up: what counts is what was heard"))
    w.engine._on_key("down", 100.0)
    assert w.wait(lambda: w.engine.recorder and w.engine.recorder.seconds > seconds, 8)
    w.engine._on_key("up", 100.0 + seconds)
    assert w.wait(lambda: w.engine.state == "idle" and not w.engine.pending, 8)
    w.wait()


def fields(w):
    return [c for c in w.items() if c.metaObject().className().startswith("Field")]


@pytest.fixture
def step(window, monkeypatch):
    """The first run, right after the first dictation."""
    monkeypatch.setattr(teach, "account_name", lambda: "Kyra Nguyen")
    monkeypatch.setattr(teach, "microphone", lambda chosen: "USB headset")
    asked = []
    from sotto import app
    monkeypatch.setattr(app, "start_at_login", asked.append)
    w = window(setup_done=False, name="")
    w.asked = asked
    assert w.wait(lambda: w.hub.teach.accountName, 2)
    w.store.add("um hello", "Hello.", "", 3, 600, True, True)
    w.engine.delivered.emit()
    w.wait()
    w.find("Next").click()
    w.wait()
    return w


def test_the_first_run_teaches_a_name(step, monkeypatch, tmp_path):
    w = step
    assert w.find("Now your own words") and fields(w)[0].property("text") == "Kyra Nguyen" and w.find("Skip this")
    w.type("Kubernetes, Priya")
    assert w.find("Kyra, Nguyen, Kubernetes, Priya") and w.find("Add them without saying them")
    pasted = []
    monkeypatch.setattr(w.engine, "_paste", lambda *a, **k: pasted.append(a))
    speak(w, monkeypatch, "Kira, Win, Cooper Netties, Priya.", tmp_path)
    assert w.find('Heard "Kira". From now on it writes Kyra.') and w.find('Heard "Cooper Netties". From now on it writes Kubernetes.') and w.find("Priya came out right.")
    assert any(str(c.property("text")).startswith('Heard "Win". It now writes Nguyen where the sentence fits') for c in w.items())
    assert pasted == [] and [h["text"] for h in w.store.history()] == ["Hello."]  # nothing typed, nothing kept
    assert {x["word"] for x in w.store.words()} == {"Kyra", "Nguyen", "Kubernetes", "Priya"} and w.config["name"] == "Kyra"
    w.find("Start using LibreWispr").click()
    w.wait()
    assert w.config["setup_done"] and w.asked == [True] and w.find(w.hub.greeting) and w.hub.greeting.endswith(", Kyra") and w.complaints == []


def test_one_click_skips_it_and_keeps_nothing(step):
    toggle = next(c for c in step.items() if c.property("checked") is True)
    toggle.click()
    step.find("Skip this").click()
    step.wait()
    assert step.config["setup_done"] and step.store.words() == [] and step.config["name"] == "" and step.asked == [False]


def test_words_can_be_added_without_saying_them(step):
    step.type("Kubernetes")
    step.find("Add them without saying them").click()
    step.wait()
    assert [w["word"] for w in step.store.words()] == ["Kubernetes", "Kyra", "Nguyen"] and step.config["name"] == "Kyra" and step.config["setup_done"]


def test_silence_names_the_microphone(step, monkeypatch, tmp_path):
    step.wait(lambda: step.hub.teach._mic, 2)
    speak(step, monkeypatch, "", tmp_path)
    assert step.find('No words were heard. LibreWispr is listening to "USB headset".') and step.hub.teach.deaf and step.store.words() == []
    speak(step, monkeypatch, "", tmp_path, loud=0.004)
    assert step.find('Almost nothing was heard, because the microphone is very quiet. LibreWispr is listening to "USB headset".')
    speak(step, monkeypatch, "Kira Nguyen", tmp_path, loud=0.004)  # understood all the same, but dictation won't be fun
    assert step.find('Heard "Kira". From now on it writes Kyra.') and any("very quiet" in str(c.property("text")) for c in step.items())
    speak(step, monkeypatch, "Kyra Nguyen", tmp_path)
    assert step.find("Kyra and Nguyen came out right.") and not step.hub.teach.deaf and not step.hub.teach.trouble


def test_something_else_was_said(step, monkeypatch, tmp_path):
    speak(step, monkeypatch, "What time is dinner today, and who is cooking?", tmp_path)
    assert "doesn't sound like these words" in step.hub.teach.trouble and step.store.words() == [] and not step.hub.teach.deaf


def test_a_microphone_that_is_gone_is_named(step, monkeypatch):
    step.wait(lambda: step.hub.teach._mic, 2)
    step.config.data["mic_command"] = "/no/such/program"
    step.engine._on_key("down", 100.0)
    assert step.wait(lambda: step.hub.teach.trouble, 5)
    assert step.hub.teach.trouble == 'Can\'t open the microphone. LibreWispr is listening to "USB headset".' and step.hub.teach.deaf


def test_a_tap_is_not_an_answer(step):
    step.config.data["mic_command"] = f'"{sys.executable}" "{HERE / "tools/fake_mic.py"}" "{HERE / "data/speech.wav"}"'
    seen = []
    step.hub.teach.changed.connect(lambda: seen.append(step.hub.teach.stage))
    step.engine._on_key("down", 100.0)
    assert step.wait(lambda: "hearing" in seen, 3)
    step.engine._on_key("up", 100.2)
    assert step.wait(lambda: step.engine.state == "idle", 3)
    step.wait()
    assert step.hub.teach.stage == "" and step.hub.teach.trouble == "" and step.store.words() == []


def test_the_dictionary_opens_the_same_step(window, monkeypatch, tmp_path):
    monkeypatch.setattr(teach, "microphone", lambda chosen: "")
    w = window(name="Sam").page(2)
    page = next(c for c in w.items() if c.property("saying") is not None)
    page.setProperty("saying", True)
    w.wait()
    assert len(fields(w)) == 1  # the name was asked for before
    w.type("Priya")
    speak(w, monkeypatch, "Prea.", tmp_path)
    assert w.find('Heard "Prea". From now on it writes Priya.') and w.find("Priya") and w.config["name"] == "Sam"
    w.press(Qt.Key.Key_Escape)
    assert not page.property("saying") and w.win.isVisible()  # one step back, not out
    pasted = []
    monkeypatch.setattr(w.engine, "_paste", lambda words, *a, **k: pasted.append(words))
    for name, value in (("focused", {"class": "notes"}), ("clicked", False)):
        monkeypatch.setattr(w.engine.desktop.__class__, name, lambda s, value=value: value, raising=False)
    w.client.clean = lambda raw, *a, **k: (raw, False)
    monkeypatch.setattr(w.client, "transcribe", lambda pcm, *a, **k: "And from here on it types again.")
    w.engine._on_key("down", 200.0)
    assert w.wait(lambda: w.engine.recorder and w.engine.recorder.seconds > 1, 8)
    w.engine._on_key("up", 201.5)
    assert w.wait(lambda: pasted == ["And from here on it types again."], 8) and w.complaints == []


def test_the_login_file_is_written(monkeypatch, tmp_path, window):
    monkeypatch.setattr(system, "_login_file", lambda: tmp_path / "autostart/sotto.desktop")
    if system.WINDOWS:
        pytest.skip("the registry of the computer that runs the tests")
    w = window(setup_done=False)
    w.hub.finishSetUp(True)
    assert system.starts_at_login() and w.config["setup_done"]
    w.hub.finishSetUp(False)
    assert not system.starts_at_login()


def test_all_that_was_heard_has_to_come_out_right():
    s = Store(":memory:")
    assert teach.keep(s, "PostgreSQL", "post gress Q L") == "sure" and s.personal().fix("We store it in post gress Q L now")[0] == "We store it in PostgreSQL now"
    s = Store(":memory:")
    s.add_word("Post")
    assert teach.keep(s, "Gresham", "gress ham Post") != "sure" or s.personal().fix("Ask gress ham Post about it.")[0] == "Ask Gresham about it."


def test_two_quick_answers_both_belong_to_the_lesson(step):
    """The key is pressed again before the first one was worked out."""
    w = step
    w.type("Kubernetes")
    lesson, sessions = w.hub.teach, []
    for heard in ("Kira.", "Win."):
        s = type("Session", (), {"reply": None, "editing": False, "as_heard": False, "pcm": [bytes(64000)]})()
        w.engine.session = s
        lesson._follow()
        sessions.append((s, {"raw": heard}))
    w.engine.session = None
    assert all(s.as_heard for s, _ in sessions) and [lesson._take(*s) for s in sessions] == [True, True]
    other = type("Session", (), {"as_heard": False})()
    assert not lesson._take(other, {"raw": "Hello"}) and not w.store.history()[1:]
