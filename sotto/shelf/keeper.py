"""The folder's own thread. The interface only says that something has changed, and never waits: not for a disk, and not for a drive that has gone to sleep.

At rest, nothing runs: the system says when somebody changes a file. Every few minutes there's one look at the times of all files, for changes that it didn't mention."""
from __future__ import annotations

import threading

from PySide6.QtCore import QEventLoop, QFileSystemWatcher, QObject, QTimer, Signal

from sotto_cli import places

from ..config import Config
from ..store import Store
from . import moving
from .mirror import Mirror

SOON_MS = 700            # more may follow: another word, or the rest of a file that is being saved
LOOK_MS = 5 * 60_000
AGAIN_S, AT_MOST_S = 30, 900  # when something is in the way


class _Worker(QObject):
    def __init__(self, shelf: Shelf):
        super().__init__()
        self.shelf, self.mirror, self._wait, self._files = shelf, Mirror(shelf.home, shelf.store.path, shelf.config, shelf._configure, shelf._came.emit, shelf.busy), 0, True
        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(self.seen)
        self.watcher.directoryChanged.connect(self.seen)
        self.soon = QTimer(self, singleShot=True)
        self.soon.timeout.connect(self.work)
        self.later = QTimer(self, singleShot=True)
        self.later.timeout.connect(self.seen)

    def seen(self, *_) -> None:
        """Something is different in the folder, perhaps."""
        self._files = True
        self.soon.start(SOON_MS)

    def nudge(self) -> None:
        """Something is different in the index, perhaps."""
        if not self.soon.isActive():
            self.soon.start(SOON_MS)

    def work(self) -> None:
        files, self._files = self._files, False
        fine = self.mirror.round(look=files)
        if self.mirror.waiting:
            QTimer.singleShot(3000, self.seen)
        self._wait = 0 if fine else min(AT_MOST_S, max(AGAIN_S, self._wait * 2))
        self.later.start(self._wait * 1000 or LOOK_MS)
        want = {str(p) for p in self.mirror.watched()}
        have = {*self.watcher.files(), *self.watcher.directories()}
        if old := have - want:
            self.watcher.removePaths(sorted(old))
        if new := want - have:
            self.watcher.addPaths(sorted(new))
            self.seen()  # somebody may have been quicker than that
        self.report()
        if fine and not self.mirror.left():
            moving.finished()
            if not self.mirror.done():
                self.shelf.moved.emit()

    def report(self) -> None:
        self.shelf._told.emit({"trouble": dict(self.mirror.trouble), "notices": self.mirror.notices[-5:], "left": self.mirror.left()})

    def do(self, job) -> None:
        """Something that the user has asked for: job(mirror)."""
        job(self.mirror)
        self.shelf.home = self.mirror.home
        self.work()

    def close(self) -> None:
        self.mirror.round(last=True)
        self.mirror.store.db.close()
        self.shelf._loop.quit()


class Shelf(QObject):
    """`state`: what's in the way (by file, "" is the folder), what else to tell the user, and how many files are waiting to be written."""
    changed = Signal()
    trouble = Signal(str)       # something to tell the user, once
    moved = Signal()            # everything from an earlier version is in the folder
    _nudge = Signal()
    _close = Signal()
    _ask = Signal(object)
    _told = Signal(dict)
    _came = Signal(str)
    _put = Signal(object, object)

    def __init__(self, config: Config, store: Store, hub, busy=set):
        super().__init__()
        self.busy = busy
        self.config, self.store, self.hub, self.home = config, store, hub, places.home()
        self.state: dict = {"trouble": {}, "notices": [], "left": 0}
        self._said: set[str] = set()
        self._seen = (store.db.total_changes, config.saves)
        self._over, self._ready = False, threading.Event()
        self._told.connect(self._tell)
        self._came.connect(self._news)
        self._put.connect(self._set)
        self._thread = threading.Thread(target=self._work, name="sotto-folder", daemon=True)

    def begin(self) -> None:
        self._thread.start()

    def _work(self) -> None:
        self._loop = QEventLoop()
        worker = _Worker(self)
        self._nudge.connect(worker.nudge)
        self._close.connect(worker.close)
        self._ask.connect(worker.do)
        self._ready.set()
        if self._over:
            return worker.close()
        worker.work()
        self._loop.exec()

    def beat(self) -> None:
        """Called now and then. Nothing here has to remember to say that it has changed something."""
        now = (self.store.db.total_changes, self.config.saves)
        if now != self._seen:
            self._seen = now
            self._nudge.emit()

    def nudge(self) -> None:
        self._nudge.emit()

    def ask(self, job, wait: float = 600) -> dict:
        """job(mirror) runs on the folder's thread. For any other thread but the interface's: returns the job's answer, or {"error": …}."""
        done, got = threading.Event(), {}

        def run(mirror: Mirror) -> None:
            try:
                got.update(job(mirror) or {})
            except OSError as e:
                got["error"] = e.strerror or str(e)
            finally:
                done.set()
        if self._ready.wait(30):  # it begins a moment after the app
            self._ask.emit(run)
        return got if done.wait(wait if self._ready.is_set() else 0) else {"error": "The folder doesn't answer. Is it on a drive that has gone?"}

    def _tell(self, state: dict) -> None:
        if state != self.state:
            self.state = state
            for text in [*state["trouble"].values(), *state["notices"]]:
                if text not in self._said:
                    self._said.add(text)
                    self.trouble.emit(text)
            self.changed.emit()

    def _news(self, kind: str) -> None:
        """Changed by hand."""
        self.store.reread()
        self.hub.dataChanged.emit()

    def _set(self, values: dict, done: threading.Event) -> None:
        self.hub.configure(values)
        done.set()

    def _configure(self, values: dict) -> None:
        """The settings belong to the interface's thread. This runs on the other one."""
        done = threading.Event()
        self._put.emit(values, done)
        while not done.wait(0.1):
            if self._over:
                raise TimeoutError("Sotto is closing")

    def shutdown(self) -> None:
        self._over = True
        if self._thread.is_alive():
            self._close.emit()
            self._thread.join(3)  # a drive that doesn't answer: what is left goes there next time
