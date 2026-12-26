"""Capture: what kind of window it is, which one is meant, what to call it, and what happens when something is unclear."""
import time
from datetime import datetime

import numpy as np
import pytest

from sotto import capture, playing
from sotto.capture import call_app, file_name, in_call, kind_of, label, pick, successor

CALLS = [("zoom", "Zoom Meeting"), ("Zoom", "Zoom Meeting 40-Minutes"), ("zoom.us", "Zoom Meeting"), ("ms-teams", "Weekly sync | Microsoft Teams"), ("Google-chrome", "Meet - abc-defg-hij - Google Chrome"),
         ("firefox", "Meet – Stand-up — Mozilla Firefox"), ("Slack", "Huddle: #general - Acme - Slack"), ("chrome", "Weekly sync | Microsoft Teams - Google Chrome"), ("webex", "Ana's meeting"),
         ("firefox", "(2) Meet – abc-defg-hij — Mozilla Firefox"), ("python3", "Lecture 7 - Zoom Meeting"), ("chrome", "Stand-up | Jitsi Meet - Google Chrome")]
LECTURES = [("firefox", "How to host a Zoom Meeting - YouTube — Mozilla Firefox"), ("Google-chrome", "Lecture 7: CPU scheduling - YouTube - Google Chrome"), ("mpv", "lecture.mp4 - mpv"), ("zoom", "Zoom Webinar"),
            ("vlc", "Meeting of minds.mkv - VLC media player"), ("chrome", "Meeting notes - Google Docs - Google Chrome"), ("Code", "zoom.py - project - Visual Studio Code"), ("firefox", "Where shall we meet? — Mozilla Firefox")]


def test_meeting_or_lecture():
    assert [w for w in CALLS if kind_of(*w) != "meeting"] == [] and [w for w in LECTURES if kind_of(*w) != "lecture"] == []


def test_a_call_or_only_its_app():
    assert [w for w in CALLS if not in_call(*w)] == []
    for w in (("zoom", "Zoom Workplace"), ("ms-teams", "Calendar | Microsoft Teams"), ("ms-teams", "Chat | Ana | Microsoft Teams"), ("Slack", "general (Channel) - Acme - Slack"), ("firefox", "Meet — Mozilla Firefox")):
        assert not in_call(*w), w
    assert call_app("Slack", "general - Acme - Slack") == "Slack"


def test_names():
    assert label("firefox", "Lecture 7: CPU scheduling - YouTube — Mozilla Firefox") == "Lecture 7: CPU scheduling"
    assert label("zoom", "Zoom Meeting") == "Zoom" and label("mpv", "") == "mpv" and len(label("mpv", "a very long name " * 9)) <= 34
    when = datetime(2026, 12, 23, 14, 5)
    assert file_name("firefox", "(3) Lecture 7: CPU / scheduling - YouTube — Mozilla Firefox", "lecture", when) == "2026-12-23 14.05 Lecture 7 CPU scheduling.md"
    assert file_name("zoom", "Zoom Meeting", "meeting", when) == "2026-12-23 14.05 Zoom call.md"
    assert file_name("", "", "lecture", when) == "2026-12-23 14.05 Lecture.md"


def window(i, app, title, **more):
    return {"id": i, "app": app, "title": title, "pid": i, **more}


def test_which_window_is_meant():
    a, b = window(1, "firefox", "A film"), window(2, "mpv", "Another")
    assert pick(1, [a, b]) is a and pick(2, [a, b]) is b
    assert pick(0, [a, b]) is None and pick(9, [a, b]) is None, "the desktop or LibreWispr is in front: ask"
    assert pick(0, [a]) is a, "there is only one"
    home, call = window(3, "zoom", "Zoom Workplace"), window(4, "zoom", "Zoom Meeting")
    assert pick(3, [home, a, call]) is call and pick(3, [home, a]) is home


def test_a_window_that_closed():
    call, full = window(4, "zoom", "Zoom Meeting"), window(5, "zoom", "Zoom Meeting")
    assert successor(call, [window(3, "zoom", "Zoom Workplace"), full]) is full, "it went full screen"
    assert successor(call, [window(3, "zoom", "Zoom Workplace")]) is None
    assert successor(window(1, "firefox", "Lecture — Mozilla Firefox"), [window(2, "firefox", "My bank — Mozilla Firefox")]) is None, "never a window nobody chose"


# --- the whole of it, with a made-up desktop -----------------------------------------------------------------

@pytest.fixture(scope="module")
def qt():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class Desktop:
    sees_windows, glance = True, 50

    def __init__(self):
        self.here = [window(1, "mpv", "CPU scheduling"), window(2, "zoom", "Zoom Meeting")]
        self.one, self.moved = 1, 0

    def windows(self):
        return self.here

    def front(self):
        return self.one

    def place(self, i):
        return {"rect": (100 + self.moved, 100, 640, 400), "shown": True} if any(w["id"] == i for w in self.here) else None

    def picture(self, i):
        return None

    def focused(self):
        return None

    def composited(self):
        return True

    def overlay(self, i):
        pass


class Silent:
    """Stands for the computer's sound and for the microphone."""
    made = []

    def __init__(self, *what):
        self.what, self.alone, self.stopped = what, True, False
        Silent.made.append(self)

    def start(self, new_lane):
        pass

    def read(self):
        time.sleep(0.02)
        return b"" if self.stopped else bytes(640)

    def stop(self):
        self.stopped = True

    close = stop


@pytest.fixture
def made(qt, tmp_path, monkeypatch):
    from PySide6.QtCore import QObject, Signal

    from sotto import audio
    from sotto.config import Config
    from sotto.notes import Notes
    from sotto.store import Store
    from sotto.system import StayAwake

    class Engine(QObject):
        takeNotes, escaped = Signal(bool), Signal()
        hotkeyLabel, recorder = "Right Ctrl", None

        def __init__(self):
            super().__init__()
            self.desktop, self.said, self.offers = Desktop(), [], []
            self.keys = type("Keys", (), {"capture_escape": lambda *a: None})()

        def tell(self, what, detail=""):
            self.said.append(what)

        def offer(self, what, button, do, detail="", seconds=0):
            self.offers.append((what, button, detail))
            self.do = do

    class Client:
        writer = "server"

        def transcribe(self, pcm):
            return ""

        def check(self, warm=False):
            return {}
    monkeypatch.setattr(playing, "Playing", Silent)
    monkeypatch.setattr(playing, "available", lambda: True)
    monkeypatch.setattr(playing, "permission", lambda: "")
    monkeypatch.setattr(audio, "Later", lambda open_: Silent("mic"))
    monkeypatch.setattr(audio, "open_source", lambda *a: Silent("mic"))  # never the real one
    monkeypatch.setattr(StayAwake, "__init__", lambda self: setattr(self, "_proc", None))
    Silent.made = []
    config = Config(tmp_path / "config.json")
    config.data.update(sound="off", capture_folder=str(tmp_path / "notes"), capture_known=["lecture", "meeting"])
    engine = Engine()
    notes = Notes(config, Store(":memory:"), Client(), folder=tmp_path / "recordings")
    notes.desktop = engine.desktop
    c = capture.Capture(notes, engine)
    yield c, engine, notes, config, tmp_path
    c.shutdown()
    notes.shutdown()


def test_at_once_or_the_card_first(made):
    c, engine, notes, config, tmp = made
    config.data["capture_known"] = []
    engine.takeNotes.emit(False)
    assert c.isOpen and not notes.active and not c.outline.visible and c.kind == "lecture" and not c.voice, "the first time there is the card, and nothing is looked at"
    c.set("voice", True)
    c.go()
    assert notes.active and not c.isOpen and c.outline.visible and notes.window["id"] == 1 and config["capture_known"] == ["lecture"]
    assert config["capture"]["lecture"] == {"screen": True, "sound": True, "voice": True, "everything": False}
    engine.takeNotes.emit(False)
    assert not notes.active and not c.outline.visible and not c.running, "the same again ends it"
    engine.desktop.one = 2
    c.toggle()
    assert c.isOpen and "Ask them first" in c.askFirst and c.voice, "the first call: say that the others aren't told"
    c.close()
    assert not notes.active and config["capture_known"] == ["lecture"]
    c.toggle()
    c.go()
    c.toggle()
    c.toggle()
    assert notes.active and not c.isOpen and engine.said[-1] == "Taking notes of Zoom", "from then on it starts at once"


def test_escape_in_the_first_seconds(made):
    c, engine, notes, config, tmp = made
    c.toggle()
    file = next((tmp / "notes").glob("*.md"))
    engine.escaped.emit()
    assert not notes.active and not c.outline.visible and not file.exists() and notes.store.notes() == [] and "Thrown away" in engine.said[-1]
    c.toggle()
    c._undo.stop()  # five seconds pass
    engine.escaped.emit()
    assert notes.active, "later, Escape belongs to the app in front again"


OWN = ["- call Ana\n- three pages of my own notes\n", "no line break at the end", "", "# Week 3\r\n\r\nwritten on Windows\r\n", "\ufeffnot \x00 really text"]


@pytest.mark.parametrize("own", OWN)
def test_escape_gives_back_a_file_that_was_there_before(made, own):
    c, engine, notes, config, tmp = made
    mine, pictures = tmp / "mine.md", tmp / "mine slides"
    mine.write_bytes(own.encode())
    pictures.mkdir()
    (pictures / "holiday.jpg").write_bytes(b"mine")
    c.begin(1, to=str(mine), clear=True)
    assert notes.active and b"## Transcript" in mine.read_bytes()
    engine.escaped.emit()
    assert not notes.active and mine.read_bytes() == own.encode() and (pictures / "holiday.jpg").exists()


def test_escape_keeps_what_was_typed_meanwhile(made):
    c, engine, notes, config, tmp = made
    for own, typed in (("mine\n", "mine, changed\n"), (None, "typed below the line\n")):
        file = tmp / "typed.md"
        file.unlink(missing_ok=True)
        if own:
            file.write_text(own)
        c.begin(1, to=str(file), clear=True)
        there = file.read_text().replace(own, typed) if own else file.read_text() + typed
        file.write_text(there)
        engine.escaped.emit()
        assert not notes.active and file.read_text() == there


def test_a_full_disk(made, qt, monkeypatch):
    c, engine, notes, config, tmp = made
    engine.desktop.one = 2
    put, told = notes._put, []
    notes.failed.connect(told.append)

    def full(path, pcm):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(notes, "_put", full)
    c.toggle()
    loud = np.random.default_rng(1).normal(0, 6000, 16000 * 5).astype("<i2").tobytes()
    for take in (notes._take, notes._voice):
        take.recorder._buf += loud
    notes.stop()
    qt.processEvents()
    assert not c.outline.visible and not c.running and told == ["The disk is full, so nothing was recorded"], "said once, for both streams"
    monkeypatch.setattr(notes, "_put", put)
    c.toggle()
    assert notes.active and c.outline.visible, "the key still works"
    c.toggle()
    monkeypatch.setattr(notes, "room", lambda: 1)
    Silent.made = []
    c.toggle()
    assert not notes.active and not c.running and Silent.made == [] and "disk is full" in engine.said[-1], "nothing listens, not even for a moment"


def test_every_capture_gets_a_file_of_its_own(made):
    c, engine, notes, config, tmp = made
    for _ in range(3):
        c.toggle()
        c.toggle()
    assert len(list((tmp / "notes").glob("*CPU scheduling*.md"))) == 3, "even in the same minute"
    c.begin(1, to=str(tmp / "week 3.md"))
    c.toggle()
    assert (tmp / "week 3.md").exists()


def test_the_outline_is_there_exactly_while_a_window_is_looked_at(made):
    c, engine, notes, config, tmp = made
    c.toggle()
    before = c.outline.frame
    engine.desktop.moved = 80
    c._follow()
    assert c.outline.visible and c.outline.frame.x() == before.x() + 80
    notes.pause()
    assert c.outline.paused and all(w.color == "#A3A194" for w in c.outline._sides)
    notes.pause()
    assert not c.outline.paused
    c.change()
    c.set("screen", False)
    c.go()
    assert notes.active and not c.outline.visible and notes.window == {}, "with the screen off there's only the pill"
    c.change()
    c.set("screen", True)
    c.go()
    assert c.outline.visible
    notes.stop()
    assert not c.outline.visible
    notes.start()  # an ordinary recording, and a window chosen for its slides later on
    assert not c.outline.visible
    notes.watchWindow(1)
    assert c.outline.visible
    engine.desktop.here = [window(3, "mpv", "Something else")]
    c._follow()
    assert not c.outline.visible and notes.active and notes.window == {}
    notes.stop()


def test_only_the_chosen_window_wherever_it_is(made):
    """Minimised: systems that keep such windows alive also hand out pictures of them. On another workspace, the notes go on without an outline."""
    c, engine, notes, config, tmp = made
    d, taken, where = engine.desktop, [], {"rect": (100, 100, 640, 400), "shown": True}
    d.place = lambda i: where
    d.picture = lambda i: taken.append((c.outline.visible, c.outline.frame.x()))
    c.toggle()
    notes._watch()
    where = {**where, "rect": (500, 100, 640, 400)}
    notes._watch()
    assert taken == [(True, 97), (True, 497)], "the outline is there first, and in the right place"
    where = {**where, "shown": False}
    notes._watch()
    assert len(taken) == 2 and not c.outline.visible and notes.active, "only the sound goes on"
    where = {**where, "elsewhere": True}
    notes._watch()
    assert taken.pop()[0] is False and not c.outline.visible, "there's no outline where the window isn't"
    where = {**where, "elsewhere": False}
    where = {**where, "shown": True}
    notes._watch()
    assert taken[2:] == [(True, 497)]
    c.toggle()


def test_it_ends_with_the_window(made, monkeypatch):
    c, engine, notes, config, tmp = made
    engine.desktop.one = 2
    c.toggle()
    engine.desktop.here = [window(1, "mpv", "CPU scheduling"), window(7, "zoom", "Zoom Meeting")]
    c._follow()
    assert notes.window["id"] == 7 and notes.active, "the call moved to another window"
    engine.desktop.here = [window(1, "mpv", "CPU scheduling")]
    monkeypatch.setattr(capture, "GONE_S", 0.05)
    c._follow()
    assert notes.active and not c.outline.visible
    time.sleep(0.1)
    c._follow()
    assert not notes.active and "window was closed" in engine.said[-1]


def test_where_windows_cannot_be_seen(made):
    c, engine, notes, config, tmp = made
    c.sees = False  # Wayland
    c.choose()
    assert notes.active and notes.window == {} and not c.outline.visible and not c.picker.is_open
    assert "Wayland only lets LibreWispr hear" in engine.said[-1] and Silent.made[0].what == () and c.hears == "Everything this computer plays"
    c.choose()
    assert not notes.active


def test_a_part_of_the_screen(made):
    c, engine, notes, config, tmp = made
    c.picker.windows = [dict(w, rect=r) for w, r in zip(engine.desktop.here, ((0, 0, 800, 600), (900, 0, 500, 400)))]
    c._picked({"area": "selection", "rect": (100, 100, 300, 200)})
    assert notes.active and Silent.made[0].what == (1, "mpv", 1), "the app below its middle is heard"
    assert c.outline.visible and c.outline.frame.getRect() == (97, 97, 306, 206) and next((tmp / "notes").glob("*.md")).name.endswith("CPU scheduling.md")
    notes.stop()
    c._picked({"area": "screen", "rect": (0, 0, 1500, 900)})
    assert Silent.made[1].what == () and c.kind == "meeting" and engine.said[-1] == "Taking notes of this screen", "there's a call on it"
    assert any(f.name.endswith("Screen.md") for f in (tmp / "notes").glob("*.md"))
    notes.stop()


def test_sound_and_voice(made):
    c, engine, notes, config, tmp = made
    c.toggle()
    assert [s.what for s in Silent.made] == [(1, "mpv", 1)], "a film: its own sound, and no microphone"
    notes.stop()
    engine.desktop.one = 2
    c.toggle()
    assert [s.what for s in Silent.made[1:]] == [(2, "zoom", 2), ("mic",)] and notes._voice.who == "you" and notes._take.who == "call"
    c.change()
    c.set("voice", False)
    c.go()
    assert Silent.made[2].stopped and not Silent.made[1].stopped and notes._take.who == ""
    notes.stop()


def test_all_sound_or_only_this_app(made):
    """The picture is always of the one window. The sound is that app's, or everything the computer plays: a choice that is remembered for each kind."""
    c, engine, notes, config, tmp = made
    c.toggle()
    assert c.choosesSound and not c.everything and c.app == "Mpv" and c.hears == "Only Mpv"
    c.change()
    c.set("everything", True)
    c.go()
    assert Silent.made[0].stopped and Silent.made[1].what == () and c.hears == "Everything this computer plays" and notes.window["id"] == 1, "changed while it runs"
    c.change()
    c.go()
    assert len(Silent.made) == 2, "nothing changed, so it goes on"
    notes.stop()
    c.toggle()
    assert Silent.made[2].what == () and notes.window["id"] == 1, "the next time too"
    notes.stop()
    engine.desktop.one = 2
    c.toggle()
    assert Silent.made[3].what == (2, "zoom", 2), "but a call is another kind"
    notes.stop()
    c.picker.windows = [dict(w, rect=(0, 0, 800, 600)) for w in engine.desktop.here]
    c.picker.hot = c.picker.windows[0]
    assert c.pickAll, "pick mode shows it as well"
    c.setPickAll(False)
    c._picked(c.picker.windows[0])
    assert Silent.made[-1].what == (1, "mpv", 1) and not config["capture"]["lecture"]["everything"]
    notes.stop()


def test_calls_are_offered_once_and_never_started(made, monkeypatch, qt):
    c, engine, notes, config, tmp = made
    monkeypatch.setattr(playing, "mic_in_use", lambda: False)
    c._look_for_call()
    time.sleep(0.05)
    qt.processEvents()
    assert engine.offers == [], "no microphone, no call"
    monkeypatch.setattr(playing, "mic_in_use", lambda: True)
    for _ in range(3):
        c._look_for_call()
        time.sleep(0.05)
        qt.processEvents()
    assert [o[:2] for o in engine.offers] == [("Take notes of this call?", "Take notes")] and not notes.active
    assert not c._calls.isActive(), "off unless switched on"
    config.data["offer_calls"] = True
    c.apply_config()
    assert c._calls.isActive()


def test_a_model_is_offered_at_the_start(made, monkeypatch):
    from sotto import locallm
    monkeypatch.setattr(locallm, "memory_gb", lambda: 16)  # with more, the larger one is offered
    c, engine, notes, config, tmp = made
    notes.client.writer = ""
    monkeypatch.setattr(capture.locallm, "available", lambda: True)
    c.toggle()
    assert notes.active and engine.offers[-1] == ("Taking notes of “CPU scheduling”", "Download", "To write notes, LibreWispr needs a model once: 3.4 GB.")


def test_the_sentence_for_the_chat_is_true(made):
    c, engine, notes, config, tmp = made
    assert "my own computer" not in c.sentence(), "notes are written by a server"
    notes.client.writer = "builtin"
    assert "my own computer" in c.sentence()
    config.data["stt_source"] = "server"
    assert "my own computer" not in c.sentence()


# --- sound -----------------------------------------------------------------------------------------------------

def speech(seconds, seed):
    """Loudness for each 20 ms of somebody talking: syllables and pauses."""
    q, out = np.random.default_rng(seed), []
    while len(out) < seconds * 50:
        out += [*(-22 - q.random(q.integers(8, 40)) * 18), *(-62 + q.random(q.integers(5, 30)) * 4)]
    return np.array(out[:seconds * 50])


def test_an_echo_is_not_the_user():
    call = speech(15, 1)
    late = np.concatenate([np.full(7, -62.0), call[:-7]]) - 14 + np.random.default_rng(2).random(750) * 3
    assert playing.echo(late, call) and not playing.echo(speech(15, 5), call)
    assert not playing.echo(speech(15, 5), np.full(750, -90.0)), "nobody else is talking"
    both = np.maximum(late - 8, speech(15, 9))
    assert not playing.echo(both, call), "the user talks over the others"


def test_silence_is_not_transcribed():
    q = np.random.default_rng(1)
    quiet = (q.normal(0, 12, 16000 * 3)).astype("<i2")
    talk = quiet.copy()
    talk[16000:22000] += (np.sin(np.arange(6000) / 9) * 4000).astype("<i2")
    assert not playing.spoken(bytes(64000)) and not playing.spoken(quiet.tobytes()) and playing.spoken(talk.tobytes())


def test_two_sounds_in_step():
    m = playing.Mixed()
    a, b = m._lane("playing"), m._lane("mic")
    a.put(np.full(3200, 1000, "<i2").tobytes())
    b.put(np.full(3200, 500, "<i2").tobytes())
    first = np.frombuffer(m.read(), "<i2")
    assert len(first) == 320 and first[0] == 1500
    for _ in range(9):
        m.read()
    begun = time.monotonic()
    assert [m.read() for _ in range(5)] == [bytes(640)] * 5 and 0.05 < time.monotonic() - begun < 0.3, "silence takes its time as well"
    a.over = True
    m.read()
    assert a not in m._lanes["playing"]
    m.stop()
    assert m.read() == b""


def test_which_streams_belong_to_the_app():
    if not hasattr(playing, "linux"):
        pytest.skip("Linux only")
    family = {50: [50, 40, 1], 40: [40, 1], 70: [70, 1]}
    streams = [{"index": 1, "properties": {"application.process.id": "50", "application.name": "Chromium"}}, {"index": 2, "properties": {"application.process.id": "70", "application.name": "Spotify"}},
               {"index": 3, "properties": {"application.process.id": "2", "application.process.binary": "zoom"}}]
    choose = playing.linux.choose
    assert choose(streams, 40, "chrome", lambda p: family.get(p, [])) == [1], "played by a child of the window's process"
    assert choose(streams, 999, "zoom", lambda p: family.get(p, [])) == [3], "in a sandbox, the numbers don't match"
    assert choose(streams, 999, "firefox", lambda p: family.get(p, [])) == []
