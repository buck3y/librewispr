"""The folder with its own thread, the way the app uses it."""
import json
import os
import time

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from sotto.config import Config
from sotto.shelf import keeper
from sotto.store import Store


class Hub(QObject):
    dataChanged = Signal()

    def __init__(self, config):
        super().__init__()
        self.config, self.configured = config, []

    def configure(self, values):
        self.config.update(values)
        self.configured.append(values)


class Live:
    def __init__(self, tmp_path, monkeypatch):
        monkeypatch.setenv("SOTTO_HOME", str(tmp_path / "home"))
        self.qt = QApplication.instance() or QApplication([])
        self.home, self.config, self.store = tmp_path / "home", Config(tmp_path / "settings.json"), Store(tmp_path / "index.db")
        self.hub, self.said, self.news = Hub(self.config), [], []
        self.shelf = keeper.Shelf(self.config, self.store, self.hub)
        self.shelf.trouble.connect(self.said.append)
        self.hub.dataChanged.connect(lambda: self.news.append(1))

    def begin(self):
        self.shelf.begin()
        assert self.wait(lambda: self.has("words.txt", "# Added") or self.shelf.state["left"] == 0 and (self.home / "config.toml").exists())
        return self

    def has(self, name, text):
        try:
            return text in (self.home / name).read_text()
        except OSError:
            return False

    def wait(self, until, seconds=5):
        end = time.monotonic() + seconds
        while not until() and time.monotonic() < end:
            self.qt.processEvents()
            self.shelf.beat()
            time.sleep(0.01)
        return bool(until())

    def words(self):
        return {w["word"] for w in self.store.words()}


@pytest.fixture
def live(tmp_path, monkeypatch):
    got = Live(tmp_path, monkeypatch)
    yield got
    got.shelf.shutdown()


def test_changes_by_hand_are_noticed_however_they_are_saved(live):
    live.begin()
    live.store.add_word("Zed")
    assert live.wait(lambda: live.has("words.txt", "Zed"))
    words = live.home / "words.txt"
    for i in range(3):  # in place, like nano; every one of them, although Sotto's own writing replaces the file
        began = time.monotonic()
        with open(words, "a") as f:
            f.write(f"Place{i}\n")
        assert live.wait(lambda i=i: f"Place{i}" in live.words()), i
        assert time.monotonic() - began < 2
        live.store.add_word(f"App{i}")
        assert live.wait(lambda i=i: live.has("words.txt", f"App{i}"))
    new = live.home / "words.new"
    new.write_text(words.read_text() + "Swapped\n")  # like vim
    os.replace(new, words)
    assert live.wait(lambda: "Swapped" in live.words()) and live.news
    (live.home / "snippets").mkdir(exist_ok=True)
    (live.home / "snippets/bye.md").write_text("Regards\n")
    assert live.wait(lambda: [s["text"] for s in live.store.snippets()] == ["Regards"])
    (live.home / "snippets/bye.md").write_text("Cheers\n")
    assert live.wait(lambda: [s["text"] for s in live.store.snippets()] == ["Cheers"])


def test_settings_change_on_the_interfaces_thread(live):
    live.begin()
    with open(live.home / "config.toml", "r+") as f:
        text = f.read()
        f.seek(0)
        f.write('sound = "off"\n' + text)
    assert live.wait(lambda: live.config["sound"] == "off") and live.hub.configured == [{"sound": "off"}]
    (live.home / "config.toml").write_text("sound = \n")
    assert live.wait(lambda: live.said) and "config.toml, line 1" in live.said[0]
    (live.home / "config.toml").write_text('sound = "wood"\n')
    assert live.wait(lambda: live.config["sound"] == "wood" and not live.shelf.state["trouble"])


def test_what_was_said_last_is_written_when_it_closes(live):
    live.begin()
    live.store.add_word("Last")
    began = time.monotonic()
    live.shelf.beat()
    live.shelf.shutdown()
    assert live.has("words.txt", "Last") and time.monotonic() - began < 2 and json.loads(next((live.home / ".kept").glob("learned-*")).read_text())


def test_a_drive_that_does_not_answer_holds_nobody_up(live, monkeypatch):
    monkeypatch.setattr(keeper.Mirror, "round", lambda *a, **k: time.sleep(6))
    began = time.monotonic()
    live.shelf.begin()
    live.store.add_word("Zed")
    live.shelf.beat()
    live.shelf.shutdown()
    assert time.monotonic() - began < 4


def test_closing_right_away(live):
    live.shelf.begin()
    live.shelf.shutdown()


def test_a_slow_drive_slows_nothing_else(live, monkeypatch):
    from sotto.shelf import swap
    for name in ("read", "write", "look"):
        monkeypatch.setattr(swap, name, lambda *a, fn=getattr(swap, name): (time.sleep(0.1), fn(*a))[1])
    began = time.monotonic()
    live.shelf.begin()
    assert time.monotonic() - began < 0.1
    longest = 0.0
    for i in range(60):
        began = time.monotonic()
        live.store.add(f"raw {i}", f"Said {i}", "app", 1.0, 100, True, True)
        live.shelf.beat()
        live.qt.processEvents()
        longest = max(longest, time.monotonic() - began)
        time.sleep(0.01)
    assert longest < 0.25
    assert live.wait(lambda: any("Said 59" in f.read_text() for f in (live.home / "history").glob("*.md")) if (live.home / "history").exists() else False, 40)
