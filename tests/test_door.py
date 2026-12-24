"""The protocol: the CLI's own checks (sotto_cli/conformance.py) against the real socket, with stand-ins for the microphone and the models behind it."""
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtWidgets import QApplication
from sotto_cli import conformance, wire

from sotto import audio, cards, door, mark, presence, route
from sotto.client import Client
from sotto.config import Config
from sotto.notes import Notes
from sotto.store import Store


class Engine(QObject):
    changed, raisePill = Signal(), Signal()
    replyLabel, hotkeyLabel, free, state, quiet, bands, session, recorder = "Alt + Right Ctrl", "Right Ctrl", False, "idle", False, [0.0] * 7, None, None

    def __init__(self):
        super().__init__()
        self.did, self.keys = [], SimpleNamespace(capture_escape=lambda on: None)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *a, **k: self.did.append((name, *a))


@pytest.fixture
def core(tmp_path, monkeypatch):
    qt = QCoreApplication.instance() or QApplication([])
    short = tempfile.TemporaryDirectory(prefix="sotto-", dir=None if sys.platform == "win32" else "/tmp")  # the name of a socket can't be long
    monkeypatch.setenv("TMPDIR", short.name)
    monkeypatch.setattr(door, "SOCKET", f"sotto-door-{time.time_ns()}")
    monkeypatch.setattr(route, "agents", lambda: [])
    config, store, engine = Config(tmp_path / "config.json"), Store(tmp_path / "db"), Engine()
    client = Client(config)
    core = SimpleNamespace(config=config, store=store, engine=engine, client=client, qt=qt, name="Sotto engine", version="1.2.3", has_window=False, changed=lambda: None, models_changed=lambda: None,
                           prune=lambda: None, show=lambda: None, configure=config.update, shelf=None)
    core.notes = Notes(config, store, client, tmp_path / "recordings")
    core.cards = cards.Cards(engine)
    core.devices = SimpleNamespace(then=lambda do: do(), request=lambda q: {"on": False, "busy": False, "asked": q.get("act", "")})
    windows = [{"id": 7, "app": "zoom", "title": "Zoom Meeting", "pid": 1}, {"id": 8, "app": "firefox", "title": "Zoom help", "pid": 2}, {"id": 9, "app": "ghostty", "title": "api", "pid": 3}]
    engine.desktop = SimpleNamespace(windows=lambda: windows, focused=lambda: {"terminal": True, "window": 9})
    core.capture = SimpleNamespace(sees=True, running=False, isOpen=False, offersModel=False, last=0)
    core.capture.begin = lambda window=0, kind="", to="", clear=False, target=None: core.capture.__dict__.update(running=True) or f"Taking notes of {window or target or 'what is in front'}{', ' + kind if kind else ''}"
    core.door = door.Door(core)
    core.door.listen()
    path = core.door.address
    monkeypatch.setattr(wire, "doors", lambda here=False: [path])
    presence.tell("idle", path, mark.shown(engine, core.notes, core.cards, words=True))

    def ask(fn):  # from another thread, while this one keeps the socket going
        out = {}

        def work():
            try:
                out["got"] = fn()
            except BaseException as e:
                out["wrong"] = e
        t = threading.Thread(target=work)
        t.start()
        end = time.monotonic() + 20
        while t.is_alive() and time.monotonic() < end:
            qt.processEvents()
            time.sleep(0.001)
        if "wrong" in out:
            raise out["wrong"]
        return out["got"]
    core.ask = ask
    yield core
    core.door.server.close()
    core.notes.shutdown()
    presence.gone()
    short.cleanup()


@pytest.mark.parametrize("check", conformance.CHECKS, ids=lambda c: c.__name__)
def test_the_protocol(core, check):
    core.ask(check)


def test_everything_it_can_do_is_announced(core):
    can = core.ask(wire.hello)["can"]
    assert {"hello", "listen", "hook", "words", "settings", "models", "history", "microphone", "checkup"} <= set(can) and not [c for c in can if c.startswith("_")]


def test_words(core):
    add = lambda **q: core.ask(lambda: wire.ask({"do": "words", **q}))
    assert add(add=[{"word": "Qwen", "sounds": "quen"}]) == {"words": [{"word": "Qwen", "sounds": "quen"}]}
    assert "Not in" in add(remove=["Kwen"])["error"] and add(remove=["qwen"]) == {"words": []}


def test_lists_of_words(core):
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "words", **q}))
    assert ask(bring="Qwen\nKubernetes\n") == {"text": "Added 2 words"} and "error" in ask(bring="")
    got = ask(save=True)
    assert "Qwen" in got["csv"] and got["says"] == "2 words"


def test_a_file_comes_piece_by_piece(core, tmp_path, monkeypatch):
    path = tmp_path / "talk.mp4"
    path.write_bytes(b"x")
    monkeypatch.setattr(door.audio, "FileSource", lambda path: path)
    monkeypatch.setattr(door.audio, "pieces", lambda source: [(0.0, b"one"), (61.24, b"two")])
    monkeypatch.setattr(core.client, "check", lambda warm=False: {})
    monkeypatch.setattr(core.client, "transcribe", lambda pcm: pcm.decode())
    monkeypatch.setattr(core.client, "clean", lambda raw, *a: (raw.capitalize() + ".", True))
    steps = []
    assert core.ask(lambda: wire.ask({"do": "transcribe", "path": str(path)}, 10, step=steps.append)) == {"text": ""}
    assert steps == [{"at": 0.0, "said": "One."}, {"at": 61.2, "said": "Two."}]
    assert "No such file" in core.ask(lambda: wire.ask({"do": "transcribe", "path": "/nowhere"}, 10))["error"]


def test_a_private_recording_is_never_given_to_an_agent(core):
    ids = [core.store.new_note("meeting") for _ in range(2)]
    for n in ids:
        core.store.add_part(n, 1, 0.0, "raw", f"Call number {n}.")
    core.store.set_note(ids[1], private=1)
    ask = lambda **q: core.ask(lambda: wire.ask(q))
    assert [r["id"] for r in ask(do="list_recordings")["recordings"]] == [ids[0]]
    assert "Call number" in ask(do="read_recording", id=ids[0])["text"] and "no recording" in ask(do="read_recording", id=ids[1])["error"]
    assert "text" in ask(do="handoff", back=1) and "error" in ask(do="handoff", back=2)


def test_which_window_to_take_notes_of(core):
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "capture", **q}))
    assert [w["id"] for w in core.ask(lambda: wire.ask({"do": "windows"}))["windows"]] == [7, 8, 9]
    assert [w["id"] for w in ask(window="zoom")["choose"]] == [7, 8]  # nobody can point at one here, so whoever asked has to say which
    assert "no window" in ask(window="slack")["error"] and "gone" in ask(id=99)["error"] and "Nothing" in ask(stop=True)["error"]
    assert ask(window="zoom", id=8, kind="meeting") == {"text": "Taking notes of 8, meeting"}
    core.capture.running = False
    assert [w["id"] for w in ask(typed=True)["choose"]] == [7, 8]  # not the terminal it was typed in
    assert ask(window="meeting")["text"] == "Taking notes of 7"


def test_recordings_from_the_terminal(core, tmp_path):
    note = core.store.new_note("meeting")
    core.store.add_part(note, 1, 0.0, "raw", "We ship on Friday.")
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "recordings", **q}))
    assert ask()["recordings"][0]["id"] == note and "Friday" in ask(id=note)["text"] and "error" in ask(id=99)
    assert ask(id=note, title="Kick-off")["text"] == "Renamed" and ask()["recordings"][0]["title"] == "Kick-off"
    assert "Private" in ask(id=note, private=True)["text"]
    assert "private" in ask(id=note)["error"] and "Friday" in ask(id=note, person=True)["text"]  # only to a person at a terminal
    assert ask(id=note, to=str(tmp_path / "a.md"))["text"].startswith("Saved") and "Friday" in (tmp_path / "a.md").read_text()
    assert ask(id=note, delete=True) == {"text": "Deleted"} and ask()["recordings"] == []


def test_snippets(core):
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "snippets", **q}))
    assert ask(add={"trigger": "my address", "text": "1 Main Street"}) == {"snippets": [{"trigger": "my address", "text": "1 Main Street"}]}
    assert "no snippet" in ask(remove=["nope"])["error"] and ask(remove=["My address"]) == {"snippets": []}


def test_correcting_and_trying_again(core, tmp_path, monkeypatch):
    core.store.add("raw", "Open the quen model", "", 1, 1, True, True)
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "history", **q}, 10))
    one = ask()["dictations"][0]["id"]
    assert "text" in ask(edit=one, text="Open the Qwen model") and ask()["dictations"][0]["text"] == "Open the Qwen model"
    sound = tmp_path / "failed.wav"
    sound.write_bytes(door.audio.wav_bytes(bytes(3200)))
    failed = core.store.add_failed("", 1.0, "Can't reach the speech server", str(sound))
    assert ask()["dictations"][0]["failed"] == "Can't reach the speech server" and "no sound" in ask(retry=one)["error"]
    monkeypatch.setattr(core.client, "check", lambda warm=False: {})
    monkeypatch.setattr(core.client, "transcribe", lambda pcm: "hello there")
    monkeypatch.setattr(core.client, "clean", lambda raw, *a: ("Hello there.", True))
    assert ask(retry=failed) == {"text": "Hello there."} and ask()["dictations"][0]["text"] == "Hello there." and not sound.exists()


def test_handing_over_to_an_agent_by_name(core, monkeypatch):
    note = core.store.new_note("meeting")
    core.store.add_part(note, 1, 0.0, "raw", "We ship on Friday.")
    sent = []
    api = route.Agent("api", "claude", "/p/api", "tmux:s:%1", None)
    monkeypatch.setattr(route, "agents", lambda: [api])
    monkeypatch.setattr(route, "send", lambda to, words: sent.append((to.name, words)) or "")
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "handoff", **q}, 10))
    assert ask(to="api") == {"text": "api is on it"} and sent[0][0] == "api" and "There are api" in ask(to="kitchen")["error"]


def test_sync_is_passed_on(core):
    assert core.ask(lambda: wire.ask({"do": "sync", "act": "now"}))["sync"]["asked"] == "now"


def test_history(core):
    core.store.add("raw", "Open engine.py", "", 1, 1, True, True)
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "history", **q}))
    row, = ask(query="engine")["dictations"]
    assert row["text"] == "Open engine.py" and ask(query="nope")["dictations"] == []
    assert "error" in ask(delete=999) and ask(delete=row["id"]) == {"text": "Deleted"} and ask()["dictations"] == []


def test_settings(core):
    change = lambda key, value: core.ask(lambda: wire.ask({"do": "settings", "set": {key: value}}))
    now = lambda got: {s["key"]: s["value"] for s in got["settings"]}
    assert now(change("sound", "off"))["sound"] == "off" and now(change("cleanup", "off"))["cleanup"] is False and now(change("keep_days", "30"))["keep_days"] == 30
    for key, value in (("sound", "drums"), ("cleanup", "maybe"), ("keep_days", "soon"), ("offline_command", "rm x"), ("mic_command", "x"), ("nope", "1")):
        assert "error" in change(key, value)
    assert core.config["offline_command"] == "" and core.config["mic_command"] == ""
    secret = now(change("stt_key", "sk-secret"))
    assert secret["stt_key"] == "set" and now(change("stt_key", "$MY_KEY"))["stt_key"] == "$MY_KEY"  # a key is never shown


def test_models(core):
    got = core.ask(lambda: wire.ask({"do": "models"}))["models"]
    assert {"speech"} <= {m["for"] for m in got} and sum(m["best"] for m in got if m["for"] == "speech") == 1
    assert "no model" in core.ask(lambda: wire.ask({"do": "models", "use": "nope"}))["error"] and "Get it first" in core.ask(lambda: wire.ask({"do": "models", "use": got[0]["id"]}))["error"]


def test_getting_a_model_shows_how_far_it_is(core, monkeypatch):
    monkeypatch.setattr(door.localstt, "download", lambda name, progress, stopped: [progress(n / 4, "Downloading") for n in range(5)])
    steps = []
    name = core.ask(lambda: wire.ask({"do": "models"}))["models"][0]["id"]
    assert "is here" in core.ask(lambda: wire.ask({"do": "models", "get": name}, 10, step=steps.append))["text"]
    assert [s["progress"] for s in steps] == [0, 0.25, 0.5, 0.75, 1]


def test_an_older_cli_gets_the_answers_it_knows(core):
    """What it was given up to 0.6 has to stay as it was, to the letter: it passes these on to agents."""
    core.store.add("raw", "Open engine.py", "", 1, 1, True, True)
    old = lambda **q: core.ask(lambda: next(iter(conformance._raw(conformance._json(q)))))
    assert set(old(do="search_dictations", query="")["dictations"][0]) == {"when", "app", "text"}
    assert old(do="add_words", words=["Anoushka"]) == {"text": "Added 1 words"} and old(do="cancel") == {"text": ""}


def test_a_voice_in_the_mark():
    engine, notes = Engine(), SimpleNamespace(active=False, paused=False, elapsed="0:07")
    view = {"id": 0, "who": "", "text": "", "choices": []}
    queue = SimpleNamespace(view=view, waiting=lambda: [])
    say = lambda **k: ([setattr(engine, n, v) for n, v in k.items()], mark.shown(engine, notes, queue, words=True))[1]
    assert say() == "▂▄▆▃▁"
    assert say(state="recording", bands=[0, 0.2, 0.9, 1, 0.5, 0, 0]) == "▂▇█▅▁ listening"
    queue.view = {**view, "id": 99, "who": "api"}
    assert say().endswith("listening, for api")
    queue.view = view
    assert say(state="processing") == "▂▄▆▃▁ tidying up"
    assert say(state="notice", notice="Didn't catch that") == "▂▄▆▃▁ didn't catch that" and say(notice="Sent to api") == "▂▄▆▃▁ sent to api"
    queue.waiting = lambda: ["api", "docs"]
    assert say(state="idle") == "▂▄▆▃▁ api and docs ask"
    queue.view = {**view, "id": 1, "who": "→ api", "text": "Run the tests " * 9}
    assert say().startswith("▂▄▆▃▁ → api: Run the tests") and len(say()) < 95 and "Esc stops it" in say()
    assert "Run" not in mark.shown(engine, notes, queue, words=False)  # with a window, the card shows it
    queue.view, queue.waiting, notes.active = view, lambda: [], True
    assert say() == "▂▄▆▃▁ recording 0:07"


def test_private(core):
    note = core.store.new_note()
    core.store.set_note(note, title="Weekly call")
    core.store.add("raw", "Secret plan", "app", 1, 1, True, True, "/x")
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "private", **q}))
    assert "Weekly call is private" in ask(what="weekly")["text"] and core.store.note(note)["private"] == 1
    today = time.strftime("%Y-%m-%d")
    with core.store.db:  # shelf/ writes these
        core.store.db.execute("INSERT INTO lines SELECT id, ?, '10:00:00' FROM history", (today,))
    assert "private" in ask(what="today")["text"] and ask() == {"days": [today], "recordings": [{"id": note, "title": "Weekly call"}]}
    assert core.ask(lambda: wire.ask({"do": "search_dictations", "query": "plan"}))["dictations"] == [] and "error" in core.ask(lambda: wire.ask({"do": "recap", "folder": "/x"}))
    assert len(core.ask(lambda: wire.ask({"do": "history"}))["dictations"]) == 1  # for the person at the terminal
    assert "isn't" in ask(what=today, on=False)["text"] and "isn't" in ask(what=str(note), on=False)["text"] and ask() == {"days": [], "recordings": []} and "error" in ask(what="nothing")
    assert core.ask(lambda: wire.ask({"do": "search_dictations", "query": "plan"}))["dictations"]


def test_the_folder(core, tmp_path, monkeypatch):
    from sotto.shelf import keeper, moving
    monkeypatch.setenv("SOTTO_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(moving, "REMAKE", tmp_path / "remake")
    hub = QObject()
    hub.dataChanged, hub.configure = SimpleNamespace(emit=lambda: None), core.config.update
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "folder", **q}))
    assert "error" in ask()
    core.shelf = keeper.Shelf(core.config, core.store, hub, core.notes.unfinished)
    core.shelf.begin()
    core.store.add_word("Zed")
    got = ask(check=True)
    assert got["says"] == "1 word, 0 snippets, 0 dictations, 0 recordings" and got["trouble"] == {} and "Zed" in (tmp_path / "home/words.txt").read_text()
    assert "inside" in ask(move=str(tmp_path / "home/x"))["error"]
    assert ask(move=str(tmp_path / "new"))["path"] == str(tmp_path / "new") and (tmp_path / "new/words.txt").exists() and not (tmp_path / "home").exists()
    assert ask()["path"] == str(tmp_path / "new")
    ask(index=True)
    assert moving.REMAKE.exists()
    core.shelf.shutdown()


def test_speakers_from_the_terminal(core):
    note = core.store.new_note("meeting")
    for i, words in enumerate(("Priya, could you send the budget by Thursday, please?", "Yes, I will do that first thing in the morning.")):
        core.store.add_part(note, i, i * 10.0, words, words, who=f"s{i + 1}")
    core.store.suggest_names(note, {"s2": "Priya"})
    ask = lambda **q: core.ask(lambda: wire.ask({"do": "recordings", "id": note, **q}))
    got = ask()
    assert "Speaker 2: Yes" in got["text"] and got["maybe"] == {"Speaker 2": "Priya"}
    assert "Priya now" in ask(speaker={"who": "speaker 2", "name": "Priya"})["text"] and "Priya: Yes" in ask()["text"] and ask()["maybe"] == {}
    assert "There are Speaker 1, Priya" in ask(speaker={"who": "Tom", "name": "x"})["error"]


def test_a_failed_one_is_pasted_after_all(core, tmp_path, monkeypatch):
    sound = tmp_path / "7.wav"
    sound.write_bytes(audio.wav_bytes(bytes(32000)))
    failed = core.store.add_failed("app", 1.0, "no server", str(sound))
    pasted, told = [], []
    core.engine.paste_text, core.engine.tell = pasted.append, lambda *a: told.append(a[0])
    monkeypatch.setattr(core.door, "_heard", lambda pcm, personal, snippets: {"text": "", "raw": ""})
    core.door.try_and_paste(failed)
    core.ask(lambda: time.sleep(0.3))
    assert told == ["There was no speech in it"] and not pasted
    sound.write_bytes(audio.wav_bytes(bytes(32000)))
    failed = core.store.add_failed("app", 1.0, "no server", str(sound))
    monkeypatch.setattr(core.door, "_heard", lambda pcm, personal, snippets: {"text": "Hello.", "raw": "hello"})
    core.door.try_and_paste(failed)
    core.ask(lambda: time.sleep(0.3))
    assert pasted == ["Hello."] and core.store.entry(failed)["text"] == "Hello." and not sound.exists()
