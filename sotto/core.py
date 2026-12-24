"""The engine: everything but the window. Settings, history, models, the key, long recordings, what agents ask, the socket and the small file for the mark.

App (app.py) puts a window, a pill, cards and a tray icon around it. Headless (headless.py) is for people who live in the terminal, and shows nothing."""
from __future__ import annotations

import signal

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from sotto_cli import places

from . import __version__, localstt, mark, presence, project
from .capture import Capture
from .cards import Cards
from .client import Client
from .config import Config
from .devices import Devices
from .door import Door
from .engine import Engine
from .notes import Notes
from .shelf import moving
from .shelf.keeper import Shelf
from .store import Store
from .system import tidy


def prune(config: Config, store: Store, notes: Notes) -> None:
    """Delete what the user doesn't want to keep any longer."""
    gone = store.prune(int(config["keep_days"]), skip=notes.current if notes.active else 0)
    notes.forget_audio(gone)
    kept = store.kept_audio()  # sound whose history entry was deleted
    for f in (store.work / "untranscribed").glob("*.wav"):
        if str(f) not in kept:
            f.unlink(missing_ok=True)


class Core(QObject):
    dataChanged = Signal()    # the history, the dictionary or the recordings
    configChanged = Signal()
    name, has_window = "Sotto engine", False
    version = __version__

    def __init__(self, qt: QGuiApplication):
        super().__init__()
        self.qt = qt
        found = moving.begin()
        moved = found != "old"
        self.config = Config() if moved else Config(moving.OLD_SETTINGS)
        if not self.config.path.exists():  # from now on, the old places don't matter
            self.config.save()
        if self.config["stt_local"] not in localstt.available() or not (self.config["setup_done"] or localstt.installed(self.config["stt_local"])):
            self.config.data["stt_local"] = localstt.recommended()
        self.store = Store() if moved else Store(moving.OLD_INDEX)
        if found == "again":
            moving.leftovers(self.store)
        self.shelf: Shelf | None = None
        self._moved = moved
        self.store.by_the_clock = self.config["notes_clock"]
        self.client = Client(self.config)
        self.engine = Engine(self.config, self.store, self.client)
        self.notes = Notes(self.config, self.store, self.client)
        self.engine.longRecording.connect(self.notes.toggle)
        self.cards = Cards(self.engine)
        self.notes.desktop = self.engine.desktop
        self.notes.failed.connect(self.engine.tell)
        self.notes.stopped.connect(lambda: self.engine.busy(True))
        self._slow = QTimer(self, interval=30_000, singleShot=True)  # the speech server is away or there's a lot to do: don't keep the user waiting
        self._slow.timeout.connect(lambda: self.engine.busy(False))
        self.notes.stopped.connect(self._slow.start)
        self.notes.finished.connect(self._recorded)
        self.door = Door(self)
        self._voice = QTimer(self, interval=150, singleShot=True)  # how often the mark moves with it
        self._voice.timeout.connect(self._presence)
        for changed in (self.engine.changed, self.notes.changed, self.cards.changed):
            changed.connect(self._presence)
        self.engine.bandsChanged.connect(lambda: None if self._voice.isActive() or not project.live() else self._voice.start())
        self._minute = QTimer(self, interval=30_000)
        self._minute.timeout.connect(presence.alive)
        self._minute.start()
        self._sweep = QTimer(self, interval=3600_000)
        self._sweep.timeout.connect(self.prune)
        self._sweep.start()
        # Let Python see Ctrl+C / SIGTERM while Qt's loop is running.
        signal.signal(signal.SIGINT, lambda *_: self.qt.quit())
        signal.signal(signal.SIGTERM, lambda *_: self.qt.quit())
        self._beat = QTimer(self, interval=400)
        tidy(first=True)
        self._beat.timeout.connect(tidy)
        self._beat.start()

    def attach(self, hub: QObject) -> None:
        """Sync, and taking notes of a window. `hub` is who changes settings and says what is new: the window's, or this."""
        self.devices = Devices(self.config, self.store, self.notes, hub)
        self.capture = Capture(self.notes, self.engine, shows=self.has_window)
        if self._moved:
            self.shelf = Shelf(self.config, self.store, hub, self.notes.unfinished)
            self.shelf.trouble.connect(lambda text: self.engine.tell("Your Sotto folder needs you", text))
            self.shelf.moved.connect(self._moved_in)
            self._beat.timeout.connect(self.shelf.beat)
            self.dataChanged.connect(self.shelf.nudge)
            QTimer.singleShot(1500, self.shelf.begin)  # after what the user is waiting for

    def open(self) -> None:
        """Everything is there. From here on, others can ask for something."""
        self.door.listen()
        self._presence()

    def _moved_in(self) -> None:
        if moving.OLD_INDEX.exists():  # there was something to move
            self.engine.tell(f"Everything that's yours is in {places.short(self.shelf.home)} now", "As files that you can read and change. The old ones aren't used any more.")

    # --- what the window does differently -------------------------------------------------------------------------
    def configure(self, values: dict) -> None:
        self.config.update(values)
        self.store.by_the_clock = self.config["notes_clock"]
        self.engine.apply_config()
        self.configChanged.emit()

    def changed(self) -> None:
        """Something in the history, the dictionary or the recordings is different now."""
        self.dataChanged.emit()

    def models_changed(self) -> None:
        """A model came or went."""
        self.write_waiting()

    def show(self) -> None:
        pass

    def prune(self) -> None:
        prune(self.config, self.store, self.notes)

    def _recorded(self, note: int, length: str) -> None:
        """A long recording has ended and is transcribed."""
        self._slow.stop()
        self.engine.busy(False)
        if not length:
            return self.engine.tell("There was nothing to hear" if note == self.capture.last else "Didn't catch that")
        if note == self.capture.last:
            return self.engine.tell(f"Saved, {length}", "Your notes are being written.") if self.config["notes_write"] and self.client.writer else self._captured(note, length)
        words = self.notes.as_text(note)
        if self.notes.belongs_in(note, self.engine.desktop.focused()):
            return self.engine.paste_text(words)
        self._saved(note, length, words)

    def _saved(self, note: int, length: str, words: str) -> None:
        self.engine.tell(f"Saved to your recordings, {length}")

    def _captured(self, note: int, length: str) -> None:
        self.engine.tell(f"Saved to your recordings, {length}")

    def write_waiting(self) -> None:
        """The model for notes arrived after the capture it was downloaded for had ended."""
        note, info = self.capture.last, self.store.note(self.capture.last)
        if info and not info["written"] and self.config["notes_write"] and self.client.writer and self.store.parts(note) and not self.notes.left(note):
            self.notes.write(note)

    # --- the mark -------------------------------------------------------------------------------------------------
    def _presence(self) -> None:
        state = "recording" if self.notes.active and not self.notes.paused else self.engine.state
        presence.tell(state, self.door.address, mark.shown(self.engine, self.notes, self.cards, words=not self.has_window))

    # --- the end --------------------------------------------------------------------------------------------------
    def run(self) -> int:
        code = self.qt.exec()
        self.capture.shutdown()
        presence.gone()
        self.devices.shutdown()
        self.notes.shutdown()
        if self.shelf:
            self.shelf.shutdown()
        self.engine.shutdown()
        for model in (self.client.local, self.client.ear, self.client.local_llm, self.client.local_big):
            model.close()
        return code
