"""The Devices section in Settings, and `librewispr sync`: runs sync.py on a thread of its own, so that nothing here ever waits for the network."""
from __future__ import annotations

import queue
import secrets
import threading
import time
from datetime import date, datetime

import segno
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from . import sealed
from .config import DATA_DIR, Config
from .kept import Styles
from .store import Store, day_name
from .sync import ComeIn, LetIn, Sync, Trouble, device_name, read_link

EVERY_S = 60             # look for news this often
AT_MOST_S = 900          # and this often when the server can't be reached
SOON_MS = 3000           # after a change here, wait for more of them before sending
LOOK_S = 1.5             # while another device is being let in
NOTHING = {"on": False, "stage": "", "busy": False, "error": "", "notices": [], "server": "", "name": "", "devices": [], "history": False, "recordings": False,
           "last": "", "link": "", "qr": "", "code": "", "number": "", "words": "", "replaces": False, "unwritten": False, "guest": False, "agreed": False}


def when(at: float) -> str:
    if not at:
        return ""
    if time.time() - at < 90:
        return "just now"
    d = datetime.fromtimestamp(at)
    return f"{day_name(d.date(), date.today())}, " + d.strftime("%I:%M %p").lstrip("0")


class Devices(QObject):
    """`state` is all that the interface and the command line see. stage: empty, "phrase" (show the words), "waiting" (for the other device),
    "check" (compare the number) or "finishing". replaces: the words that are shown don't count until the user has them. unwritten: nobody has said that the words from the set-up are on paper. busy: something was asked for and isn't done."""
    changed = Signal()
    _told = Signal(dict)
    _put = Signal(object, object)
    _came = Signal(list, list)

    def __init__(self, config: Config, store: Store, notes, hub):
        super().__init__()
        self.config, self.store, self.notes, self.hub = config, store, notes, hub
        self._state = {**NOTHING, "name": device_name()}
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._after: list = []
        self._asked = self._done = 0  # so that an answer to an earlier wish isn't taken for the latest one
        self._told.connect(self._tell)
        self._put.connect(self._set_config)
        self._came.connect(self._show)
        self._soon = QTimer(self, interval=SOON_MS, singleShot=True)
        self._soon.timeout.connect(lambda: self._jobs.put(self._look_here))
        if (DATA_DIR / "sync.json").exists():
            self._begin()

    state = Property(dict, lambda s: s._state, notify=changed)
    ownName = Property(str, lambda s: device_name(), constant=True)

    # --- on the interface's thread ------------------------------------------------------------------------
    def _begin(self) -> None:
        if not self._thread:
            self._thread = threading.Thread(target=self._work, name="sotto-sync", daemon=True)
            self._thread.start()
            self.hub.dataChanged.connect(self._nudge)
            self.hub.configChanged.connect(self._nudge)

    def _nudge(self) -> None:
        if self._state["on"]:
            self._soon.start()

    def _ask(self, job) -> None:
        """Something the user wants now."""
        self._begin()
        self._asked += 1
        self._state = {**self._state, "busy": True, "error": ""}
        self.changed.emit()

        def asked():
            try:
                job()
            finally:
                self._done += 1
        self._jobs.put(asked)

    def _tell(self, state: dict) -> None:
        done, before = state.pop("done"), self._state
        self._state = {**self._state, **state, "busy": done < self._asked}
        if self._state != before:
            self.changed.emit()
        if not self._state["busy"]:
            after, self._after = self._after, []
            for do in after:
                do()

    def _set_config(self, values: dict, done: threading.Event) -> None:
        self.hub.configure(values)
        done.unsaved = self.hub.config.unsaved
        done.set()

    def _show(self, kinds: list, recordings: list) -> None:
        """Things came in from another device."""
        self.store._personal = None
        self.notes.forget_audio(recordings)
        self.notes.take_back()
        if "gone" in kinds:
            self.hub.deleted.emit()
        self.hub.dataChanged.emit()

    def then(self, do) -> None:
        """Runs `do` after a look for news on the server, or after two seconds without it."""
        if not self._state["on"]:
            return do()
        waiting = [do]

        def go():
            if waiting:
                waiting.pop()()
        self._after.append(go)
        self._ask(lambda: self._round())
        QTimer.singleShot(2000, go)

    @Slot(str, str, str)
    def setUp(self, address: str, invitation: str, name: str) -> None:
        def job():
            to = read_link(address) if address.strip().startswith("sotto:") else {"do": "setup", "server": address, "invite": invitation}
            if to["do"] != "setup":
                raise Trouble("That link is for joining devices that already sync. Choose \"Join my other devices\"")
            self._not_yet()
            self._words = self.sync.set_up(to["server"], to["invite"], name or device_name())
            self._stage = "phrase"
            self._round()
        self._ask(job)

    @Slot(str, str, str)
    def join(self, address: str, code: str, name: str) -> None:
        def job():
            to = read_link(address) if address.strip().startswith("sotto:") else {"do": "join", "server": address, "room": code}
            if to["do"] != "join":
                raise Trouble("That link is an invitation for a new account. Choose \"Set up\"")
            self._not_yet()
            self._meeting = ComeIn(self.sync, to["server"], to["room"], name or device_name(), to.get("key", ""))
        self._ask(job)

    @Slot(str, str, str)
    def recover(self, address: str, words: str, name: str) -> None:
        def job():
            self._not_yet()
            self.sync.recover(address, words, name or device_name())
            self._round()
        self._ask(job)

    @Slot(bool)
    def connectDevice(self, byLink: bool) -> None:
        def job():
            if self._meeting:
                self._meeting.no()
            self._meeting = m = LetIn(self.sync, byLink)
            self._qr = segno.make(m.link, error="m").png_data_uri(scale=6, border=3, dark="#1a1a1a", light="#ffffff") if m.link else ""
        self._ask(job)

    @Slot(bool)
    def answer(self, yes: bool) -> None:
        """Do both screens show the same number?"""
        def job():
            if self._meeting and yes:
                self._meeting.yes()
            elif self._meeting:
                self._meeting.no()
                self._meeting = None
        self._ask(job)

    @Slot()
    def wordsWritten(self) -> None:
        def job():
            if self._replaces:
                self.sync.new_phrase(self._words)
            elif self._words:
                self.sync.written()
            self._no_words()
        self._ask(job)

    @Slot()
    def dropWords(self) -> None:
        """Not written down. After the set-up a reminder stays, and otherwise the old recovery phrase goes on working."""
        self._ask(self._no_words)

    @Slot(str)
    def remove(self, device: str) -> None:
        def job():
            self.sync.remove(device)
            self._round()
        self._ask(job)

    @Slot()
    def newPhrase(self) -> None:
        def job():
            self._words, self._stage, self._replaces = sealed.phrase_of(secrets.token_bytes(16)), "phrase", True
        self._ask(job)

    @Slot(str, bool)
    def switch(self, group: str, on: bool) -> None:
        def job():
            self.sync.switch(group, on)
            self._round()
        self._ask(job)

    @Slot()
    def syncNow(self) -> None:
        self._ask(lambda: self._round())

    @Slot()
    def noticed(self) -> None:
        def job():
            self._notices = []
        self._ask(job)

    @Slot(str)
    def move(self, address: str) -> None:
        def job():
            self.sync.move(address)
            self._round()
        self._ask(job)

    @Slot(bool)
    def stop(self, delete: bool) -> None:
        def job():
            self._meeting, self._last, self._notices = None, 0, []
            self._no_words()
            self.sync.stop(delete)
        self._ask(job)

    def request(self, q: dict) -> dict:
        """`librewispr sync`: does what is asked and returns the state. Whether it worked shows in a later one, once it isn't busy any more."""
        act, on = str(q.get("act", "")), self._state["on"]
        text = {k: str(q.get(k, "")) for k in ("address", "code", "name", "words", "device")}
        if act and self._state["busy"]:
            return {**self._state, "refused": "LibreWispr is still busy with the last thing you asked for"}
        if act and act not in ("setup", "join", "recover", "yes", "no", "written") and not on:
            return {**self._state, "refused": "Sync isn't set up on this device"}
        {"setup": lambda: self.setUp(text["address"], text["code"], text["name"]), "join": lambda: self.join(text["address"], text["code"], text["name"]),
         "recover": lambda: self.recover(text["address"], text["words"], text["name"]), "connect": lambda: self.connectDevice(not q.get("typed")), "yes": lambda: self.answer(True),
         "no": lambda: self.answer(False), "written": self.wordsWritten, "keep": self.dropWords, "remove": lambda: self.remove(text["device"]), "phrase": self.newPhrase, "now": self.syncNow, "noticed": self.noticed,
         "history": lambda: self.switch("history", bool(q.get("on"))), "recordings": lambda: self.switch("recordings", bool(q.get("on"))),
         "address": lambda: self.move(text["address"]), "stop": lambda: self.stop(bool(q.get("delete")))}.get(act, lambda: None)()
        return self._state

    def shutdown(self) -> None:
        if self._thread:
            self._jobs.put(None)
            self._thread.join(1)

    # --- on the thread for sync -----------------------------------------------------------------------------
    def _no_words(self) -> None:
        self._words, self._stage, self._replaces = "", "", False

    def _not_yet(self) -> None:
        if self.sync.on:
            raise Trouble("This device already syncs. Stop that first")
        if self._meeting:
            self._meeting.no()
            self._meeting = None

    def _work(self) -> None:
        self._meeting: LetIn | ComeIn | None = None
        self._error = ""
        self._no_words()
        self._notices: list[str] = []
        self._last = self._looked = self._wait = 0.0  # when it last worked, when it was last tried, how much longer to wait after trouble
        self._halted = False
        try:
            self.sync = Sync(DATA_DIR, Styles(self.config, self._config_from_here), self._notice)
        except Exception as e:  # a damaged sync.json: everything else in LibreWispr still works
            self._told.emit({"done": 1 << 30, "error": f"The keys for sync can't be read: {type(e).__name__}. Remove {DATA_DIR / 'sync.json'} and set this device up again"})
            return
        self.sync.items.kept.busy = self.notes.unfinished
        while True:
            self._report()
            due = self._looked + max(EVERY_S, self._wait) if self._looked else 0
            pause = LOOK_S if self._meeting else max(0.0, due - time.monotonic()) if self.sync.on and not self._halted else None
            try:
                job = self._jobs.get(timeout=pause)
            except queue.Empty:
                job = self._look_there if self._meeting else self._round
            if job is None:
                return self.sync.items.db.close()
            asked = job not in (self._round, self._look_here, self._look_there)
            try:
                if asked:
                    self._error = ""
                if asked or self.sync.on or self._meeting:
                    job()
            except Exception as e:  # never leave the interface waiting
                known = isinstance(e, Trouble)
                self._error, self._halted = str(e) if known else f"Something went wrong: {type(e).__name__}", known and e.why == "forged"
                if not self._halted:
                    self._wait = min(AT_MOST_S, max(EVERY_S, self._wait * 2)) if known else AT_MOST_S
                if job == self._look_there:
                    self._meeting = None

    def _round(self) -> None:
        self._halted, self._looked = False, time.monotonic()
        try:
            self.sync.round()
            self._last, self._wait, self._error = time.time(), 0.0, ""
        finally:
            kept, clashes = self.sync.items.kept, self.sync.items.clashes
            for c in clashes:
                self._notice(c)
            if kept.touched:
                self._came.emit(sorted(kept.touched), list(kept.notes_gone))
            kept.touched, kept.notes_gone, self.sync.items.clashes = set(), [], []

    def _look_here(self) -> None:
        """Something changed on this device. This comes a moment later, and sync may have been stopped by then."""
        if self.sync.on and self.sync.items.waiting() and not self._halted and not self._wait:
            self._round()

    def _look_there(self) -> None:
        self._meeting.look()
        if self._meeting.stage == "done":
            self._meeting = None
            self._round()

    def _notice(self, text: str) -> None:
        if text not in self._notices:
            self._notices = [*self._notices, text][-5:]

    def _config_from_here(self, values: dict) -> None:
        """The settings belong to the interface's thread."""
        done = threading.Event()
        self._put.emit(values, done)
        if not done.wait(10):
            raise Trouble("LibreWispr is closing", "offline")
        if done.unsaved:  # or it would count as here, and the old style go out again after the next start
            raise Trouble(done.unsaved)

    def _report(self) -> None:
        s, m = self.sync, self._meeting
        now = {**NOTHING, "done": self._done, "error": self._error, "notices": list(self._notices), "stage": m.stage if m else self._stage, "words": self._words, "replaces": self._replaces, "name": device_name()}
        if s.on:
            now |= {"on": True, "unwritten": s.unwritten, "server": s.data["server"], "name": s.data["name"], "history": s.data["on"]["history"], "recordings": s.data["on"]["recordings"], "last": when(self._last),
                    "devices": [{**d, "seen": when(d["seen"])} for d in s.devices()]}
        if m:
            now |= {"guest": isinstance(m, ComeIn), "number": f"{m.number[:3]} {m.number[3:]}" if m.stage == "check" else "", "stage": "waiting" if m.stage == "meeting" else m.stage,
                    "agreed": m.agreed}
            if isinstance(m, LetIn):
                now |= {"link": m.link, "code": "" if m.link else m.code, "qr": self._qr}
        self._told.emit(now)
