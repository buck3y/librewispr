import os
import tempfile

# Never touch the real settings or history, whatever a test does.
# Test workers are started from here and would nest their folders, until the paths of sockets are too long for macOS.
_tmp = tempfile.mkdtemp(prefix="sotto-tests-", dir=os.environ.setdefault("SOTTO_TESTS_IN", tempfile.gettempdir()))
for _v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{_v}_HOME"] = _tmp
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Nor the running app, or the terminals and agents that are open.
os.environ.update(HOME=_tmp, TMPDIR=_tmp, TMUX_TMPDIR=_tmp)
for _v in [v for v in os.environ if v.startswith(("TMUX_PANE", "HERDR_", "CLAUDE")) or v == "TMUX"]:
    del os.environ[_v]
tempfile.tempdir = None
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import gc  # noqa: E402
import time  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _tidy():
    """As in the app: only this thread clears away what isn't used any more. See system.tidy."""
    gc.disable()
    yield
    if gc.get_count()[0] > 5000:
        gc.collect()


class Keyboard:
    """Stands in for the watcher of the dictation key, and for the desktop, so that no test needs a screen or presses a real key."""
    label, LAST = "", "Alt + Shift + Z"

    def follow(self, on):
        pass

    def __init__(self, *_):
        pass

    def __getattr__(self, name):
        return lambda *a, **k: None


class Window:
    """The real window on a screen that doesn't exist, with everything behind it except the keyboard and the models."""

    def __init__(self, tmp_path, monkeypatch, **settings):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QFontDatabase
        from PySide6.QtQuickControls2 import QQuickStyle
        from PySide6.QtWidgets import QApplication

        from sotto import app, asking, engine
        QQuickStyle.setStyle("Basic")
        self.qt = QApplication.instance() or QApplication([])
        for f in (app.UI / "fonts").glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))
        for left in (engine.DATA_DIR / "untranscribed").glob("live-*.pcm"):  # a test before this one ended in the middle of a dictation, and its sound would be put into this history
            end = time.monotonic() + 5
            while left.exists():
                try:
                    left.unlink(missing_ok=True)
                except PermissionError:  # on Windows, whoever wrote it may still be closing it
                    if time.monotonic() > end:
                        raise
                    time.sleep(0.05)
        monkeypatch.setattr(engine, "KeyWatcher", Keyboard)
        monkeypatch.setattr(engine, "Desktop", lambda: type("Desktop", (), {"focused": lambda s: None, "shift_down": lambda s: False, "key_down": lambda s, k: True})())
        monkeypatch.setattr(app, "microphones", lambda: [{"value": "", "label": "System default"}])
        monkeypatch.setattr(asking.aloud, "command", lambda: ("true",))
        monkeypatch.setattr(app, "prefers_dark", lambda: False)
        monkeypatch.setattr(app, "prefers_still", lambda: self.still)
        self.still = False
        self.config = app.Config(tmp_path / "config.json")
        self.config.data.update({"setup_done": True, "sound": "off", "name": "Sam", "stt_source": "server", "cleanup": False, **settings})
        self.store, self.client = app.Store(tmp_path / "sotto.db"), app.Client(self.config)
        self.client.check = lambda warm=False: dict(self.hub._server)
        self.engine = engine.Engine(self.config, self.store, self.client)
        self.notes = app.Notes(self.config, self.store, self.client, tmp_path / "recordings")
        self.hub = app.Hub(self.config, self.store, self.client, self.engine, self.notes)
        self.devices = app.Devices(self.config, self.store, self.notes, self.hub)
        from sotto.capture import Capture
        self.capture = Capture(self.notes, self.engine)
        self.qml = app.interface()
        self.asking = app.Asking(self.engine, app.recall.Recall(self.client, app.memory.Memory(tmp_path / "sotto.db", lambda: app.recall.kinds(self.config))))
        self.asking.opened.connect(self.hub.showMoment)
        self.hub.deleted.connect(self.asking.forget)
        self.hub.corrected.connect(self.asking.corrected)
        self.cards, self.fix = app.Cards(self.engine), app.Fix(self.hub)
        self.deck = app.Deck(self.cards, self.asking, self.fix, self.capture)
        self.retouch = app.Retouch(self.engine, self.store)
        self.engine.wordsLearned.connect(self.hub.dataChanged)
        for name in ("engine", "hub", "notes", "asking", "devices", "capture", "cards", "fix", "deck"):
            self.qml.rootContext().setContextProperty(name, getattr(self, name))
        self.complaints = []
        self.qml.warnings.connect(lambda found: self.complaints.extend(w.toString() for w in found))
        self.qml.load(QUrl.fromLocalFile(str(app.UI / "Hub.qml")))
        self.win = self.qml.rootObjects()[0]
        self.win.setWidth(1080)  # the screen that doesn't exist is small
        self.win.setHeight(740)
        self.win.show()
        self.win.requestActivate()
        self.wait(lambda: self.win.isActive(), 2)

    def wait(self, until=lambda: False, seconds=0.15) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            self.qt.processEvents()
            time.sleep(0.002)
        return bool(until())

    def page(self, n: int):
        self.win.setProperty("page", n)
        self.wait()
        return self

    def press(self, key, modifiers=None) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        QTest.keyClick(self.win, key, modifiers or Qt.KeyboardModifier.NoModifier)
        self.wait()

    def type(self, text: str) -> None:
        from PySide6.QtTest import QTest
        for c in text:
            QTest.keyClick(self.win, c)
        self.wait()

    def items(self, at=None):
        """Everything on the page that can be seen, in the order in which it is drawn."""
        for c in (at or self.win.contentItem()).childItems():
            if c.isVisible():
                yield c
                yield from self.items(c)

    def find(self, text: str):
        return next((c for c in self.items() if c.property("text") == text), None)

    def close(self) -> None:
        self.engine._ours = None  # or what it has pasted would go back on the clipboard in the middle of a later test
        self.qt.clipboard().clear()  # without a screen, Qt lets go of what is on it only after Python has gone, and crashes
        if self.engine.recorder:  # the test ended in the middle of a dictation
            self.engine.recorder.stop()
        self.notes.shutdown()
        self.hub.updates._soon.stop()  # 20 seconds later it would clear up in the folder of another test
        self.win.close()
        self.win = self.qml = None  # before what it is bound to
        self.engine.write_down()
        self.client.http.close()
        self.store.db.close()  # on a Mac all tests run in one program, and it may only have so many files open. Not the index: somebody may still be reading in it


@pytest.fixture
def window(tmp_path, monkeypatch):
    opened = []

    def open_(**settings) -> Window:
        opened.append(Window(tmp_path, monkeypatch, **settings))
        return opened[-1]
    yield open_
    for w in opened:
        w.close()
    opened.clear()
    gc.collect()  # the next window comes to a clean desk
