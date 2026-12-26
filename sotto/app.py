"""The desktop app: tray icon, floating pill, main window, and the `librewispr <command>` socket."""
from __future__ import annotations

import getpass
import itertools
import json
import os
import re
import signal
import sqlite3
import threading
import time
import wave
from contextlib import suppress
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path

from PySide6.QtCore import Property, QObject, QPoint, QRect, QRectF, QStandardPaths, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QCursor, QDesktopServices, QFont, QFontDatabase, QGuiApplication, QIcon, QPainter, QPixmap, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtNetwork import QLocalServer, QLocalSocket, QNetworkProxy
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickTextDocument
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon

from . import __version__, bring, connect, locallm, localstt, memory, overnight, playing, presence, project, providers, recall, rescue, rich, route, sheet, sounds, text
from .asking import Asking
from .best import Best
from .capture import Capture
from .cards import Cards
from .client import Client, ServerError
from .config import DATA_DIR, Config
from .deck import Deck
from .desktop import HOTKEYS, ask_permission
from .desktop import permission as permission_needed
from .devices import Devices
from .engine import Engine, plain
from .fix import Fix
from .habits import Habits
from .learn import study
from .microphones import watch as watch_microphones
from .notes import FULL, NO_MB, Notes
from .outline import real
from .retouch import Retouch
from .rows import Rows
from .store import NO_SHOWING, Store, label
from .system import LINUX, MAC, desktop_entry, first_name, microphones, prefers_dark, prefers_still, refresh_login, rival, start_at_login, starts_at_login, tidy
from .teach import Teach
from .updates import Updates

UI = Path(__file__).parent / "ui"
KINDS = {"chat": "personal chats", "work": "work chats", "email": "email", "prompts": "terminals and AI", "other": "documents"}
PAGE = 40  # rows of history shown before scrolling further
UNDO_MS = 6000  # for so long, what was deleted can be got back
SOCKET = f"sotto-{getpass.getuser()}{os.environ.get('DISPLAY', '') if LINUX else ''}"  # on a Mac with XQuartz, DISPLAY is a path, and no name for a socket. The same in agent.connect


def _blocks(doc: QTextDocument):
    block = doc.begin()
    while block.isValid():
        yield block
        block = block.next()


def draw_icon(size: int, bars: str = "#FDFCF0", ground: str | None = "#1A1A1A") -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    if ground:
        p.setBrush(QColor(ground))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.27, size * 0.27)
    p.setBrush(QColor(bars))
    w = size * (0.085 if ground else 0.12)
    for i, h in enumerate((0.2, 0.42, 0.62, 0.34, 0.16)):
        h *= 1 if ground else 1.4
        x = size / 2 + (i - 2) * w * 1.75
        p.drawRoundedRect(QRectF(x - w / 2, size / 2 - size * h / 2, w, size * h), w / 2, w / 2)
    p.end()
    return pm


def interface() -> QQmlApplicationEngine:
    """What the windows are made of. They show what others have said and written, and nothing in that may make them ask for something from the internet, such as a picture. So everything
    that Qt itself would fetch goes to a proxy that doesn't exist. (A network manager of our own would be asked on Qt's threads, and Python there crashes now and then.)"""
    QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.HttpProxy, "", 0))
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(UI))
    return engine


class Hub(QObject):
    """Everything the main window reads and changes."""
    dataChanged = Signal()
    listsChanged = Signal()  # the same for the pages, which only look while the window is open
    configChanged = Signal()
    statusChanged = Signal()
    modelsChanged = Signal()
    toast = Signal(str)
    undoable = Signal(str)  # something was deleted that can still be got back. Empty: not any more
    themeChanged = Signal()
    _scheme = Signal(bool, bool)
    openPage = Signal(str)
    openRecording = Signal(int)
    openMoment = Signal(str, int, int)
    deleted = Signal()  # something the user said: an answer on the screen may still have it
    corrected = Signal(int)  # a dictation in the history says something else now
    windowWanted = Signal()
    micsChanged = Signal()
    rivalChanged = Signal()
    foundChanged = Signal()
    _rivalSeen = Signal(str)
    _heard = Signal(list)
    _status = Signal(dict)
    _found = Signal(dict)
    _listed = Signal(str, list, str)
    _progress = Signal(str, float, str)
    _finished = Signal(str, str)
    _tried = Signal(dict)
    _studied = Signal(list)
    _retried = Signal(int, str, str, str)
    _nightDone = Signal(object, float)
    answered = Signal(object, str)
    agentsChanged = Signal()
    _agents_found = Signal(list)
    _handed = Signal(str, str)

    def __init__(self, config: Config, store: Store, client: Client, engine: Engine, notes: Notes):
        super().__init__()
        self.config, self.store, self.client, self.engine, self.notes = config, store, client, engine, notes
        self._query, self._shown, self._rows, self._sessions = "", PAGE, Rows(), Rows()
        self._open = self._by_session = False  # is the window open, and does it show the history by project?
        self._gone: dict[str, set[int]] = {"history": set(), "word": set(), "snippet": set()}  # deleted for the user, and in a moment for good
        self._bin = QTimer(self, interval=UNDO_MS, singleShot=True)
        self._bin.timeout.connect(self.emptyBin)
        self._around = 0  # the dictation an answer came from: only its day is shown
        self._dark = prefers_dark() if config["theme"] == "system" else False
        self._still = False
        self._scheme.connect(self._set_scheme)
        self._server = {"ok": True, "message": "", "llm": True, "clean": ""}
        self._local: dict = {}
        self._lists: dict = {"stt": [], "llm": [], "stt_error": "", "llm_error": ""}
        self._jobs: dict[str, dict] = {}  # downloads in progress: {name: {"progress", "stage", "error"}}
        self._stop: set[str] = set()
        self._next: list[str] = []  # to download after the current one
        self._spoken = next((x for x in (config["language"], localstt.system_language()) if x in localstt.LANGUAGES), "")
        self._trial: dict = {}
        self._status.connect(self._set_status)
        self._found.connect(self._set_found)
        self._listed.connect(self._set_listed)
        self._progress.connect(self._set_progress)
        self._finished.connect(self._set_finished)
        self._tried.connect(self._set_tried)
        self._agents, self._running = [], {}
        self._agents_found.connect(self._set_agents)
        self._handed.connect(lambda name, why: self.toast.emit(f"{why}. Not sent" if why else f"{name} is on it"))
        self._studied.connect(self._set_studied)
        self._retried.connect(self._set_retried)
        self._mics = [{"value": "", "label": "System default"}]
        self._heard.connect(self._set_mics)
        self._rival = ""
        self._said_in: tuple[int, list[dict]] = (0, [])
        self._rivalSeen.connect(self._set_rival)
        self.findMicrophones()
        self._retrying: dict[int, str] = {}  # the dictation, and the file with its sound
        self._wanted = 0  # the dictation in the history that is typed as soon as it is transcribed
        engine.tryAgain.connect(self._try_and_paste)
        self.dataChanged.connect(self._show_lists)
        self._nightDone.connect(self._set_night)
        self._studying = False
        self._looked = 0.0  # when the corrections were last gone over, whatever came of it
        self._watch = QTimer(self, interval=120_000)
        self._watch.timeout.connect(self.nightShift)
        self._watch.start()
        engine.delivered.connect(self.dataChanged)
        notes.dataChanged.connect(self.dataChanged)
        self._updates = Updates(config, self)
        self._teach = Teach(config, store, engine, self)
        self._teach.learned.connect(self.dataChanged)
        self._best = Best(self)
        self.poll = QTimer(self, interval=30000)
        self.poll.timeout.connect(self.checkServer)
        self._sweep = QTimer(self, interval=3600_000)
        self._sweep.timeout.connect(self.prune)
        self._sweep.timeout.connect(self.lookAtTheme)
        self._sweep.start()
        with suppress(sqlite3.Error):
            store.come_home(DATA_DIR)
        self.prune()

    def _run(self, fn) -> None:
        threading.Thread(target=fn, daemon=True).start()

    # --- history ------------------------------------------------------------------------------------------
    def _greeting(self) -> str:
        h = datetime.now().hour
        name = self.config["name"] or first_name()
        return f"Good {'morning' if 4 < h < 12 else 'afternoon' if 11 < h < 18 else 'evening'}" + (f", {name}" if name else "")

    greeting = Property(str, _greeting, notify=listsChanged)
    history = Property(QObject, lambda s: s._rows, constant=True)
    wordsSaid = Property(int, lambda s: s.store.words_said(), notify=listsChanged)
    shownEntry = Property(int, lambda s: s._around, notify=listsChanged)
    shownDay = Property(str, lambda s: next((h["day"] for h in s.store.history(around=s._around)), "") if s._around else "", notify=listsChanged)
    words = Property(list, lambda s: [w for w in s.store.words() if w["id"] not in s._gone["word"]], notify=listsChanged)
    snippets = Property(list, lambda s: [x for x in s.store.snippets() if x["id"] not in s._gone["snippet"]], notify=listsChanged)
    recordings = Property(list, lambda s: s.store.notes(), notify=listsChanged)

    @Slot(QQuickTextDocument, int)
    def spaceLines(self, document: QQuickTextDocument, line: int) -> None:
        """Give text in the window its line height, in pixels."""
        doc, form = document.textDocument(), QTextBlockFormat()
        if doc.begin().blockFormat().lineHeight() != line or doc.lastBlock().blockFormat().lineHeight() != line:
            form.setLineHeight(line, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
            cursor = QTextCursor(doc)
            cursor.select(QTextCursor.SelectionType.Document)
            doc.setUndoRedoEnabled(False)  # not something to undo
            cursor.mergeBlockFormat(form)
            doc.setUndoRedoEnabled(True)

    @Slot(QQuickTextDocument)
    def narrowLists(self, document: QQuickTextDocument) -> None:
        """Bullets nearly at the edge, instead of 40 pixels in."""
        document.textDocument().setIndentWidth(18)

    @Slot(str, str, result="QVariant")
    def dropped(self, heard: str, wrote: str):
        spots = text.dropped(heard, wrote)
        return None if spots is None else [list(s) for s in spots]

    @Slot(QQuickTextDocument, "QVariantList", QColor)
    def fade(self, document: QQuickTextDocument, spots: list, color: QColor) -> None:
        """Show some stretches of a text in another colour."""
        cursor, form = QTextCursor(document.textDocument()), QTextCharFormat()
        form.setForeground(color)
        for start, end in spots:
            cursor.setPosition(int(start))
            cursor.setPosition(int(end), QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(form)

    def _show_lists(self) -> None:
        if self._open:
            self._show_history()
            self._show_sessions()
            self.listsChanged.emit()

    @Slot(bool, bool)
    def looking(self, on: bool, editing: bool) -> None:
        """The window was opened or closed. While it's closed, a dictation needn't wait for lists that nobody sees, and rows that were scrolled to don't take up memory."""
        self._open = on
        if on:
            return self._show_lists()
        self.emptyBin()
        if not editing:
            self._shown = PAGE
            self._show_history()

    def _show_sessions(self) -> None:
        self._sessions.show(self.store.sessions(query=self._query) if self._by_session else [])

    @Slot(bool)
    def bySession(self, on: bool) -> None:
        self._by_session = on
        self._show_sessions()

    def _show_history(self) -> None:
        if self._around and not self.store.entry(self._around):  # it was deleted, and nobody knows any more which day that was
            self._around = 0
        gone, day = self._gone["history"], None
        rows = [h for h in self.store.history(self._query, self._shown + len(gone), self._around) if h["id"] not in gone]
        for h in rows if gone else ():  # the day stands above its first row, which may be the one that is gone
            h["first"], day = h["day"] != day, h["day"]
        self._rows.show(rows if self._around else rows[:self._shown])

    # --- deleting, with a moment to think again ---------------------------------------------------------------
    def _delete(self, kind: str, id_: int) -> None:
        self._gone[kind].add(id_)
        self._bin.start()
        self.dataChanged.emit()
        n = sum(map(len, self._gone.values()))
        self.undoable.emit("Deleted" if n == 1 else f"{n} deleted")

    @Slot()
    def undoDelete(self) -> None:
        self._bin.stop()
        for ids in self._gone.values():
            ids.clear()
        self.undoable.emit("")
        self.dataChanged.emit()

    @Slot()
    def emptyBin(self) -> None:
        """Now it's really deleted: the moment is over, the window or LibreWispr was closed, or something new may take the same place."""
        self._bin.stop()
        gone, self._gone = self._gone, {k: set() for k in self._gone}
        if not any(gone.values()):
            return
        for kind, delete in (("history", self.store.delete_history), ("word", self.store.delete_word), ("snippet", self.store.delete_snippet)):
            for id_ in gone[kind]:
                delete(id_)
        if gone["word"]:
            memory.wipe(self.store.db)
        self.undoable.emit("")
        if gone["history"]:
            self.deleted.emit()
        self.prune()

    @Slot()
    def moreHistory(self) -> None:
        """The end of the list came into view."""
        if self._rows.count == self._shown:
            self._shown += PAGE
            self._show_history()

    @Slot(result=dict)
    def lastDictation(self) -> dict:
        return next(iter(self.store.history(limit=1)), {})

    @Slot(str)
    def search(self, q: str) -> None:
        self._query, self._shown = q, PAGE
        found = self.store.in_recordings(q.strip()) if len(q.strip()) > 1 else (0, [])
        if found != self._said_in:
            self._said_in = found
            self.foundChanged.emit()
        self._show_history()
        self._show_sessions()

    recordingsFound = Property(int, lambda s: s._said_in[0], notify=foundChanged)
    inRecordings = Property(list, lambda s: s._said_in[1], notify=foundChanged)

    @Slot(str, int, int)
    def showMoment(self, source: str, ref: int, n: int) -> None:
        """Open the place an answer came from."""
        if source == "history":
            self._query, self._around = "", ref
            self.dataChanged.emit()
        self.openMoment.emit(source, ref, n)

    @Slot()
    def showAll(self) -> None:
        if self._around:
            self._around = 0
            self.dataChanged.emit()

    @Slot(int, int, result=str)
    def heading(self, note: int, n: int) -> str:
        """The n-th section of a recording's notes, by its heading."""
        info = self.store.note(note) or {"written": "", "started": 0}
        found = memory.sections(info["written"], info["started"])
        return found[n][0] if n < len(found) else ""

    @Slot(str)
    def copy(self, value: str) -> None:
        QGuiApplication.clipboard().setMimeData(plain(value))
        self.toast.emit("Copied")

    @Slot(str)
    def copyNotes(self, markdown: str) -> None:
        """For a mail or a document, with headings and lists. Where only plain text goes, it's the Markdown."""
        data = plain(markdown)
        data.setHtml(rich.html(markdown))
        QGuiApplication.clipboard().setMimeData(data)
        self.toast.emit("Copied")

    @Slot(int)
    def deleteEntry(self, id_: int) -> None:
        self._delete("history", id_)
        self.deleted.emit()

    retrying = Property(list, lambda s: list(s._retrying), notify=listsChanged)

    @Slot(int)
    def retryEntry(self, id_: int) -> None:
        """Transcribe a dictation that failed earlier, from the sound that was kept."""
        row, personal = self.store.entry(id_), self.store.personal()
        if not row or not row["audio"] or id_ in self._retrying:
            return
        self._retrying[id_] = row["audio"]
        self.dataChanged.emit()
        kind, snippets = text.categorize(row["app"], ""), self.store.snippets()  # as it would have come out then
        style = self.config["styles"].get(kind, "formal")

        def work():
            try:
                with wave.open(row["audio"]) as f:
                    pcm = f.readframes(f.getnframes())
                self.client.check(warm=True)
                raw = self.client.transcribe(pcm)
                out = self.client.clean(raw, kind, style, personal)[0] if raw else ""
                self._retried.emit(id_, raw, text.expand_snippets(out, snippets), "")
            except ServerError as e:
                self._retried.emit(id_, "", "", str(e))
            except (OSError, EOFError, wave.Error):
                self._retried.emit(id_, "", "", "The recording is gone")
        self._run(work)

    def _try_and_paste(self, id_: int) -> None:
        self._wanted = id_
        self.retryEntry(id_)

    def _set_retried(self, id_: int, raw: str, out: str, error: str) -> None:
        audio = self._retrying.pop(id_, "")
        row, wanted, self._wanted = self.store.entry(id_), self._wanted == id_, 0 if self._wanted == id_ else self._wanted
        tell = self.engine.tell if wanted else self.toast.emit
        if error or not row or row["audio"] != audio:  # deleted meanwhile, and its number may belong to a new one
            self.dataChanged.emit()
            return tell(error or "It isn't in the history any more")
        if out:
            self.engine.paste_text(out) if wanted else self.copy(out)
            self.store.recovered(id_, raw, out)
        else:
            self.store.delete_history(id_)
            tell("There was no speech in it")
        Path(row["audio"]).unlink(missing_ok=True)  # last: on a full disk it can be tried again
        self.dataChanged.emit()

    @Slot(result=int)
    def importRecording(self) -> int:
        path, _ = QFileDialog.getOpenFileName(None, "Choose a recording or video", str(Path.home()),
                                              "Audio and video (*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus *.wma *.aiff *.mp4 *.mov *.mkv *.webm *.avi *.m4v);;All files (*)")
        return self.notes.importFile(path) if path else 0

    @Slot(str, str)
    def setStyleNote(self, category: str, note: str) -> None:
        self.configure({"style_notes": {**self.config["style_notes"], category: note.strip()}})

    canHearComputer = Property(bool, lambda s: playing.available(), constant=True)

    sessions = Property(QObject, lambda s: s._sessions, constant=True)
    hasSessions = Property(bool, lambda s: s.store.has_sessions(), notify=listsChanged)
    sounds = Property(list, lambda s: [{"value": k, "label": v} for k, v in sounds.CHOICES.items()], constant=True)

    @Slot(str)
    def hear(self, style: str) -> None:
        sounds.play("start", style)
        QTimer.singleShot(900, lambda: sounds.play("stop", style))

    @Slot(float)
    def copySession(self, id_: float) -> None:
        found = next((s for s in self._sessions.rows if s["id"] == id_), None)
        self.copy(self.store.recap(found)) if found else self.toast.emit("That session isn't there any more")

    @Slot(int, str)
    def editEntry(self, id_: int, value: str) -> None:
        learned, problem = self.correct(id_, "", value)
        self.toast.emit(problem or ("Learned " + ", ".join(learned) if learned else "Saved"))

    def correct(self, id_: int, before: str, after: str) -> tuple[list[str], str]:
        """The user put a dictation right, here or on the card above the pill: keep the new text, and learn from the difference. What was
        learned, and what went wrong if anything did. Without a history there's still something to learn."""
        self.emptyBin()  # the word may be in there
        after, learned, problem = after.strip(), [], ""
        try:
            if id_:
                learned = self.store.edit_history(id_, after, learn=self.config["learn"])
            elif before and self.config["learn"]:
                learned = self.store.learn_correction(before, after)
        except sqlite3.Error as e:
            problem = "The disk is full, so LibreWispr can't remember this" if "full" in str(e) else "LibreWispr couldn't save this"
        self.engine.corrected(id_, before, after)
        self.corrected.emit(id_)
        self.dataChanged.emit()
        return learned, problem

    # --- learning while nobody is here ------------------------------------------------------------------------
    @Slot()
    def nightShift(self, now: bool = False) -> None:
        """Go over the corrections, if this is a good moment."""
        if self._studying or not self.config["overnight"] or self.notes.active or self.engine.recorder:
            return
        if not now and not overnight.good_moment(self.engine.last_input, self._looked):
            return
        examples, seen, upto = self.store.examples()
        habits, never, since, personal = self.store.habits().all, self.store.unwanted(), self.engine.last_input, self.store.personal()
        shown = self.store.earlier() is not None
        self._studying, self._looked = True, time.time()

        def back() -> bool:
            return self.engine.last_input != since and not now

        def clean(e, earlier) -> str:
            return self.client.clean(e.raw, e.kind, self.config["styles"].get(e.kind, "formal"), personal, earlier=earlier)[0]

        def work():
            night = None
            try:
                night = overnight.study(examples, seen, habits, never, back)
                if night:
                    night.shown = shown
                    self.client.wake()
                    if self.client.shows_earlier and NO_SHOWING not in never and (got := overnight.try_showing(examples, Habits(night.habits if night.better else habits), clean, back)):
                        night.shown = got[2] < got[1]
                        if night.shown and not shown:  # that's the news
                            night.tested, night.before, night.after = got
                if back():
                    night, self._looked = None, 0.0  # another time
            finally:
                self._nightDone.emit(night, upto)
        self._run(work)

    def _set_night(self, night, upto: float) -> None:
        self._studying = False
        if night and self.config["overnight"] and (night.better or night.shown != (self.store.earlier() is not None)):
            with suppress(sqlite3.Error):  # the disk is full, for example. The corrections are still there for the next night
                self.store.add_night(*((night.new, night.changed, night.gone) if night.better else ([], [], [])), night.tested, night.before, night.after, upto, night.shown)
        self.dataChanged.emit()

    def _habit_rows(self, habits: list) -> list[dict]:
        return [{"said": h.said, "typed": h.typed, "from": h.shown()[0], "to": h.shown()[1], "fixed": h.fixed, "where": ", ".join(KINDS.get(k, k) for k in h.kinds)} for h in habits]

    def _last_night(self) -> dict:
        night = self.store.last_night() if self.config["overnight"] else None
        if not night or not (night["new"] or night["shown"]) or time.time() - night["ts"] > 3 * 86400 or night["ts"] <= self.config["night_seen"]:
            return {}
        n = len(night["new"]) + night["shown"]
        return {"title": f"LibreWispr learned {n} thing{'s' if n > 1 else ''} last night", "rows": self._habit_rows(night["new"]),
                "shown": "To tidy up like you do, the clean-up model now sees the three corrections you made in the most similar dictations." if night["shown"] else "",
                "detail": f"Tried on {night['tested']} dictations you had corrected, without having seen them: {night['before']} words to fix before, {night['after']} now."}

    lastNight = Property(dict, _last_night, notify=listsChanged)
    habits = Property(list, lambda s: s._habit_rows(s.store.habits().all) if s.config["overnight"] else [], notify=listsChanged)

    @Slot()
    def nightRead(self) -> None:
        self.configure({"night_seen": time.time()})
        self.dataChanged.emit()

    @Slot()
    def undoNight(self) -> None:
        self.store.undo_night()
        self.dataChanged.emit()
        self.toast.emit("Back to how it was the day before")

    @Slot(str, str)
    def deleteHabit(self, said: str, typed: str) -> None:
        self.store.delete_habit(said, typed)
        self.dataChanged.emit()

    @Slot()
    def forgetLearned(self) -> None:
        self.emptyBin()
        self.store.forget_learned()
        self.dataChanged.emit()
        self.toast.emit("Forgotten")

    @Slot()
    def studyFolder(self) -> None:
        """Learn names and terms from a folder of the user's own notes. Nothing but the words is kept."""
        folder = QFileDialog.getExistingDirectory(None, "Choose a folder of your notes or documents", str(Path.home()))
        if not folder:
            return
        self._set_progress("study", 0.0, "Reading your notes")

        def work():
            try:
                self._studied.emit(study(Path(folder)))
            except Exception as e:
                self._finished.emit("study", f"Couldn't read that folder: {type(e).__name__}")
        self._run(work)

    def _set_studied(self, found: list) -> None:
        n = self.store.learn_words([(w, c) for w, c in found])
        self._set_finished("study", "")
        self.dataChanged.emit()
        self.toast.emit(f"Learned {n} words from your notes" if n else "Nothing new in there")

    @Slot()
    def clearHistory(self) -> None:
        self.emptyBin()
        self.store.delete_history()
        self._drop_damaged()
        self.deleted.emit()
        self.prune()
        self.toast.emit("History deleted")

    @Slot(int, result=str)
    def olderThan(self, days: int) -> str:
        """What would be deleted if things were kept for so long, in words."""
        return " and ".join(f"{n:,} {what}{'s' * (n != 1)}" for n, what in zip(self.store.older_than(days), ("dictation", "recording")) if n)

    def _clock_holds(self) -> bool:
        """With a wrong clock, everything looks too old, and what is deleted is gone. So when it has jumped since the last look, nothing is deleted until a look a day later."""
        now, last, may = time.time(), self.config["tidied"].get("last", 0), self.config["tidied"].get("from", 0)
        jumped = not last <= now <= last + 7 * 86400
        if jumped or now > last + 3000:
            self.config.set("tidied", {"last": now, "from": now + 86400 if jumped else may})
        return not jumped and now >= may

    def _drop_damaged(self, days: int = 0) -> None:
        """A database that rescue.py put aside still has everything in it that was said."""
        for f in DATA_DIR.glob("sotto.damaged-*"):
            with suppress(OSError):
                if f.stat().st_mtime < time.time() - days * 86400:
                    f.unlink()

    @Slot()
    def prune(self, sure: bool = False) -> None:
        if sure:
            self.config.set("tidied", {"last": time.time(), "from": 0})
        days, gone = int(self.config["keep_days"]), []
        with suppress(sqlite3.Error):  # a full disk takes no deleting either, and must not keep LibreWispr from starting. In an hour there's another try
            if days and self._clock_holds():
                self._drop_damaged(days)
                gone = self.store.prune(days, skip=self.notes.current if self.notes.active else 0)
            if not memory.wiped:
                memory.wipe(self.store.db)
        self.notes.forget_audio(gone)
        if gone:
            self.deleted.emit()
        kept = {re.split(r"[\\/]", a)[-1] for a in self.store.kept_audio()}  # the rest is sound whose history entry was deleted
        for f in (DATA_DIR / "untranscribed").glob("*.wav"):
            if f.name not in kept:
                f.unlink(missing_ok=True)
        self.dataChanged.emit()

    @Slot(str, str)
    def addWord(self, word: str, sounds: str) -> None:
        self.emptyBin()  # it may be in there
        self.store.add_word(word, sounds)
        self.dataChanged.emit()

    @Slot(int, str, str)
    def changeWord(self, id_: int, word: str, sounds: str) -> None:
        self.emptyBin()
        self.store.change_word(id_, word, sounds)
        self.dataChanged.emit()

    @Slot(int)
    def deleteWord(self, id_: int) -> None:
        self._delete("word", id_)

    @Slot(str, str)
    def addSnippet(self, trigger: str, value: str) -> None:
        self.emptyBin()
        self.store.add_snippet(trigger, value)
        self.dataChanged.emit()

    @Slot(int, str, str)
    def changeSnippet(self, id_: int, trigger: str, value: str) -> None:
        self.emptyBin()
        self.store.change_snippet(id_, trigger, value)
        self.dataChanged.emit()

    @Slot(int)
    def deleteSnippet(self, id_: int) -> None:
        self._delete("snippet", id_)

    @Slot(str, result=str)
    def lookOver(self, value: str) -> str:
        """What a pasted list would add, before anything is added."""
        found = bring.read(value)
        return str(found) if found.words or found.snippets else ""

    @Slot(result=str)
    def readList(self) -> str:
        path, _ = QFileDialog.getOpenFileName(None, "Choose a list of words", str(Path.home()), "Lists (*.csv *.tsv *.txt *.md *.json);;All files (*)")
        try:
            return bring.decode(Path(path).read_bytes())[:3_000_000] if path else ""
        except OSError as e:
            self.toast.emit(e.strerror or "Couldn't read that file")
            return ""

    @Slot(str)
    def bringList(self, value: str) -> None:
        self.emptyBin()
        found = self.store.bring(value)
        self.dataChanged.emit()
        self.toast.emit(f"Added {found}")

    @Slot()
    def saveList(self) -> None:
        path, _ = QFileDialog.getSaveFileName(None, "Save your words and snippets", str(Path.home() / "sotto-words.csv"), "CSV (*.csv)")
        if path:
            try:
                Path(path).write_text(bring.write(self.words, self.snippets), encoding="utf-8")
                self.toast.emit("Saved")
            except OSError as e:
                self.toast.emit(e.strerror or "Couldn't save there")

    # --- recordings ---------------------------------------------------------------------------------------
    @Slot(int, result=list)
    def parts(self, note: int) -> list:
        shown = [{**s, "picture": QUrl.fromLocalFile(s["picture"]).toString()} for s in self.store.slides(note)]
        rows, before = sorted([*shown, *({**p, "picture": ""} for p in self.store.parts(note))], key=lambda p: p["start"]), ""
        seen = set()
        for p in rows:  # the name is shown where somebody starts talking, not again with every paragraph
            who = p.get("voice", "")
            p["speaks"], p["first"], before = p["who"] if who and who != before else "", who not in seen, who or before
            seen.add(who)
        return rows

    @Slot(int, result=list)
    def speakers(self, note: int) -> list:
        """Who talks in it, with a name that may be theirs. Nobody, if it's all one voice."""
        maybe = self.store.maybe(note)
        return [{"voice": k, "name": v, "maybe": maybe.get(k, ""), "named": v != label(k)} for k, v in self.store.speakers(note).items()]

    @Slot(int, result=dict)
    def sheet(self, note: int) -> dict:
        """The written notes as a page: summary, lists, and topics with their slides."""
        info = self.store.note(note)
        page = sheet.page(info["written"], self.store.slides(note), info["started"]) if info else sheet.page("")
        for t in page["topics"]:
            t["slides"] = [{"at": s["at"], "picture": QUrl.fromLocalFile(s["picture"]).toString()} for s in t["slides"]]
        return page

    @Slot(str, str, result=str)
    def laidOut(self, markdown: str, line: str) -> str:
        """Written notes with room to breathe, for showing in the window. Qt's own Markdown has no space between blocks."""
        doc, plain, serif = QTextDocument(), QFont("Figtree"), QFont("EB Garamond", weight=QFont.Weight.Medium)
        plain.setPixelSize(16)
        serif.setPixelSize(27)
        doc.setDefaultFont(plain)
        doc.setMarkdown(markdown, QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML)  # after a "List<int>" or a "<br>", Qt would leave out all the rest
        for piece in reversed([i.fragment() for b in _blocks(doc) for i in b]):
            if piece.charFormat().isImageFormat():  # the slides are shown beside the text. Any other picture would be fetched from wherever the text says
                cursor = QTextCursor(doc)
                cursor.setPosition(piece.position())
                cursor.setPosition(piece.position() + piece.length(), QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
        cursor, block, before = QTextCursor(doc), doc.begin(), ""
        while block.isValid():
            f, level, listed = block.blockFormat(), block.blockFormat().headingLevel(), block.textList() is not None
            kind = "head" if level else "list" if listed else "table" if QTextCursor(block).currentTable() else "text"
            f.setTopMargin(0 if not before else 26 if kind == "head" else 7 if kind == before == "list" else 0 if kind == "table" else 12)
            f.setBottomMargin(0)
            f.setLineHeight(130 if kind != "head" else 100, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            cursor.setPosition(block.position())
            cursor.setBlockFormat(f)
            if level:
                f.setHeadingLevel(0)  # or Qt would choose the size, whatever is said here
                cursor.setBlockFormat(f)
                cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                c = QTextCharFormat()
                c.setFont(serif)
                cursor.setCharFormat(c)
            if table := QTextCursor(block).currentTable():
                t = table.format()
                t.setBorderCollapse(True)
                t.setBorder(1)
                t.setBorderBrush(QColor(line))
                t.setCellPadding(8)
                t.setTopMargin(14)
                t.setBottomMargin(6)
                table.setFormat(t)
            before, block = kind, block.next()
        return doc.toHtml()

    @Slot(int, str)
    def renameRecording(self, note: int, title: str) -> None:
        self.store.set_note(note, title=title.strip())
        self.dataChanged.emit()

    @Slot(int)
    def copyRecording(self, note: int) -> None:
        self.copy(self.notes.as_text(note))

    @Slot(int)
    def exportRecording(self, note: int) -> None:
        name = next((n["name"] for n in self.store.notes() if n["id"] == note), "Recording")
        safe = "".join(c if c.isalnum() or c in " -_" else "" for c in name).strip() or "Recording"
        start = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)) / f"{safe}.md"
        path, _ = QFileDialog.getSaveFileName(None, "Export recording", str(start), "Markdown (*.md);;Text (*.txt)")
        if path:
            try:
                self.notes.export(note, Path(path))
                self.toast.emit("Exported")
            except OSError as e:
                self.toast.emit(f"Couldn't save it: {e.strerror}")

    @Slot()
    def chooseNotesFolder(self) -> None:
        folder = QFileDialog.getExistingDirectory(None, "Choose where to write your recordings", self.config["notes_folder"] or str(Path.home()))
        if folder:
            self.configure({"notes_folder": folder})

    # --- from a recording to work ----------------------------------------------------------------------------
    agents = Property(list, lambda s: s._agents, notify=agentsChanged)

    @Slot()
    def findAgents(self) -> None:
        """The coding agents that are running, for the list of who could take this on."""
        self._run(lambda: self._agents_found.emit(route.agents()))

    def _set_agents(self, found: list) -> None:
        self._running = {a.pane: a for a in found}
        names = [a.name for a in found]
        self._agents = [{"id": a.pane, "label": a.name if names.count(a.name) == 1 else f"{a.name} ({a.place})", "kind": a.kind} for a in found]
        self.agentsChanged.emit()

    @Slot(int, str)
    def handOver(self, note: int, pane: str) -> None:
        """Give a recording to a running agent, or with no agent, copy what to tell one."""
        words, agent = self.notes.hand_over(note), self._running.get(pane)
        if not words:
            self.toast.emit("There's nothing to hand over yet")
        elif agent:
            self._run(lambda: self._handed.emit(agent.name, route.send(agent, words)))
        else:
            self.copy(words)

    @Slot(int, bool)
    def setPrivate(self, note: int, on: bool) -> None:
        self.store.set_note(note, private=int(on))
        self.notes.take_back()
        self.dataChanged.emit()

    @Slot()
    def chooseInbox(self) -> None:
        folder = QFileDialog.getExistingDirectory(None, "Choose the folder to watch", self.config["inbox"] or str(Path.home()))
        if folder:
            self.notes.inbox.begin(folder)
            self.configure({"inbox": folder})

    @Slot(int)
    def openFile(self, note: int) -> None:
        info = self.store.note(note)
        if not info or not Path(info["file"]).is_file():
            self.toast.emit("The file isn't there any more")
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(info["file"])):
            self.toast.emit("No app is set up to open Markdown files")

    # --- settings -----------------------------------------------------------------------------------------
    settings = Property(dict, lambda s: {**s.config.data, "stt_key": "", "llm_key": "", "has_stt_key": bool(s.config["stt_key"]),
                                         "has_llm_key": bool(s.config["llm_key"]), "autostart": starts_at_login()}, notify=configChanged)
    dark = Property(bool, lambda s: s._dark if s.config["theme"] == "system" else s.config["theme"] == "dark", notify=themeChanged)

    @Slot()
    def lookAtTheme(self) -> None:
        """The system may have switched between light and dark, or to less movement."""
        def work():
            self._scheme.emit(prefers_dark(), prefers_still())
        work() if not LINUX else self._run(work)

    def _set_scheme(self, dark: bool, still: bool) -> None:
        self._dark, self._still = dark, still
        self.themeChanged.emit()

    still = Property(bool, lambda s: s._still, notify=themeChanged)

    hotkeys = Property(list, lambda s: [{"value": k, "label": v} for k, v in HOTKEYS.items()], constant=True)
    version = Property(str, lambda s: __version__, constant=True)
    updates = Property(QObject, lambda s: s._updates, constant=True)
    teach = Property(QObject, lambda s: s._teach, constant=True)
    best = Property(QObject, lambda s: s._best, constant=True)

    mics = Property(list, lambda s: s._mics, notify=micsChanged)

    @Slot()
    def findMicrophones(self) -> None:
        """Asks the sound system, which can take its time to answer."""
        self._run(lambda: self._heard.emit(microphones()))

    rivalProgram = Property(str, lambda s: s._rival, notify=rivalChanged)  # Wispr Flow, if it's running

    @Slot()
    def lookForRival(self) -> None:
        """While the welcome page is open. On a busy computer the list of programs can take a moment."""
        self._run(lambda: self._rivalSeen.emit(rival()))

    def _set_rival(self, name: str) -> None:
        if name != self._rival:
            self._rival = name
            self.rivalChanged.emit()

    def _set_mics(self, mics: list) -> None:
        if mics != self._mics:
            self._mics = mics
            self.micsChanged.emit()

    @Slot()
    def openWindow(self) -> None:
        self.windowWanted.emit()

    @Slot(str, "QVariant")
    def set(self, key: str, value) -> None:
        if key == "autostart":
            start_at_login(bool(value))
            self.configChanged.emit()
        else:
            self.configure({key: value})

    @Slot("QVariantMap")
    def configure(self, values: dict) -> None:
        before = self.config.unsaved
        self.config.update(values)
        if self.config.unsaved and self.config.unsaved != before:
            self.toast.emit(self.config.unsaved)
        self.engine.apply_config()
        self.configChanged.emit()
        if any(k.startswith(("stt_", "llm_", "cleanup", "notes_model")) for k in values):
            self._trial = {}
            self.modelsChanged.emit()
            self.checkServer()
        if "theme" in values:
            self.themeChanged.emit()
            self.lookAtTheme()
        if "idle_pill" in values:
            self.engine.unhide()
        if "notes_clock" in values:
            self.store.by_the_clock = self.config["notes_clock"]
            self.dataChanged.emit()
        if "keep_days" in values:  # the window has asked before it got here
            self.prune(sure=True)
        if "updates" in values:
            self._updates.refresh()

    @Slot(str, str)
    def setStyle(self, category: str, style: str) -> None:
        self.configure({"styles": {**self.config["styles"], category: style}})

    permission = Property(str, lambda s: s._permission, notify=statusChanged)
    _permission = permission_needed()

    canAsk = Property(bool, lambda s: MAC or "`" not in s._permission, notify=statusChanged)

    @Slot()
    def askPermission(self) -> None:
        ask_permission()
        for ms in (1500, 5000, 15000):  # notice soon when it has been granted
            QTimer.singleShot(ms, self.checkServer)

    # --- models -------------------------------------------------------------------------------------------
    server = Property(dict, lambda s: s._server, notify=statusChanged)
    speechProviders = Property(list, lambda s: providers.SPEECH, constant=True)
    cleanupProviders = Property(list, lambda s: providers.CLEANUP, constant=True)
    recommended = Property(str, lambda s: providers.RECOMMENDED_OLLAMA, constant=True)
    found = Property(dict, lambda s: s._local, notify=modelsChanged)
    lists = Property(dict, lambda s: s._lists, notify=modelsChanged)
    trial = Property(dict, lambda s: s._trial, notify=modelsChanged)
    jobs = Property(dict, lambda s: s._jobs, notify=modelsChanged)
    localModels = Property(list, lambda s: [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "installed": localstt.installed(k), **s._best.about(k)}
                                            for k, m in localstt.MODELS.items() if k in localstt.available()], notify=modelsChanged)

    cleanupModels = Property(list, lambda s: [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "installed": locallm.installed(k), **s._best.about(k)}
                                              for k, m in locallm.MODELS.items()] if locallm.available() else [], notify=modelsChanged)

    notesModels = Property(list, lambda s: [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "best": k == locallm.recommended_for_notes(), "installed": locallm.installed(k), "used": k == locallm.for_notes(s.config["notes_model"])}
                                            for k, m in locallm.NOTES_MODELS.items()] if locallm.available() else [], notify=modelsChanged)

    speakerModels = Property(list, lambda s: [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "installed": localstt.installed(k)}
                                              for k, m in localstt.SPEAKERS.items() if find_spec("onnxruntime")], notify=modelsChanged)

    @Slot()
    def checkServer(self) -> None:
        self._run(lambda: self._status.emit({**self.client.check(), "permission": permission_needed()}))

    @Slot()
    def lookAround(self) -> None:
        self._run(lambda: self._found.emit(providers.find_local()))

    @Slot(str)
    def listModels(self, which: str) -> None:
        def work():
            try:
                self._listed.emit(which, self.client.models(which), "")
            except Exception:
                self._listed.emit(which, [], "Couldn't load the list of models. You can type a name instead")
        if self.config[f"{which}_url"]:
            self._run(work)

    @Slot(str)
    def downloadModel(self, name: str) -> None:
        if name in self._jobs and not self._jobs[name].get("error"):
            return
        self._stop.discard(name)
        self._set_progress(name, 0.0, "Starting")

        def work():
            try:
                kind = locallm if name in locallm.MODELS or name in locallm.NOTES_MODELS else localstt
                kind.download(name, lambda p, stage: self._progress.emit(name, p, stage), lambda: name in self._stop)
                if name in locallm.MODELS:  # the first start prepares the graphics chip, which takes a while: do that now, not mid-sentence
                    self._progress.emit(name, 0.99, "Getting ready")
                    self.client.warm_up()
                self._finished.emit(name, "")
            except localstt.DownloadError as e:
                self._finished.emit(name, str(e))
            except Exception as e:
                self._finished.emit(name, f"Something went wrong: {type(e).__name__}")
        self._run(work)

    loading = property(lambda s: any(not j["error"] for j in s._jobs.values()))

    @Slot()
    def setUp(self) -> None:
        """The first run: download what suits this computer, a speech model first, because that is enough to try it. If there's a more accurate one, it comes last and takes over then."""
        speech, cleaner = self.config["stt_coming"] or self.config["stt_local"], locallm.recommended()
        first, *rest = localstt.together(speech)
        now = speech if localstt.installed(speech) else first
        self.configure({"stt_local": now, "stt_coming": "" if now == speech else speech, "stt_source": "builtin", "cleanup": True, "llm_source": "builtin", "llm_local": cleaner})
        self._next = [m for m, there in ((first, localstt.installed(first)), (cleaner, locallm.installed(cleaner) or not locallm.available()), *((m, localstt.installed(m)) for m in rest)) if not there]
        self._download_next()

    @Slot(str)
    def useModel(self, name: str) -> None:
        """Use this model on this computer, and download what is missing of it. Until that is here, the one in use goes on."""
        c = self.config
        if name in locallm.MODELS:
            self.configure({"cleanup": True, "llm_source": "builtin", "llm_local": name})
            return None if locallm.installed(name) else self.downloadModel(name)
        first, *rest = [m for m in localstt.together(name) if not localstt.installed(m)] or [""]
        works = c["stt_source"] == "builtin" and localstt.installed(c["stt_local"])
        if not (works and first and name in localstt.together(c["stt_local"])):  # else it's only an addition to the one in use
            now = name if localstt.installed(name) else c["stt_local"] if works else first
            self.configure({"stt_source": "builtin", "stt_local": now, "stt_coming": "" if now == name else name})
            if not self.client.quick:
                self._run(self.client.local_quick.stop)
        if first:
            self._next = [*rest, *(m for m in self._next if m not in (first, *rest))]
            self.downloadModel(first)

    def goOn(self) -> None:
        """LibreWispr was closed in the middle of a download that somebody had asked for."""
        if (coming := self.config["stt_coming"]) and not self.loading:
            cleaner = self.config["llm_local"]
            here = not self.config["cleanup"] or self.config["llm_source"] != "builtin" or locallm.installed(cleaner) or not locallm.available()
            self._next = [*([] if here else [cleaner]), *localstt.missing(coming)]
            self._download_next()

    def met(self) -> None:
        """It's known now which graphics chip there is. That may change what is recommended to somebody who hasn't chosen yet."""
        if not (self.config["setup_done"] or self._jobs or self.config["stt_coming"] or localstt.installed(self.config["stt_local"])):
            self.config.data["stt_local"] = localstt.recommended(self._spoken)
            self.configChanged.emit()
        self.modelsChanged.emit()

    # What somebody speaks, for choosing the model in the first run. "" is a language that none of them knows.
    languages = Property(list, lambda s: [{"value": k, "label": v} for k, v in sorted(localstt.LANGUAGES.items(), key=lambda x: x[1])] + [{"value": "", "label": "Another one"}], constant=True)
    spoken = Property(str, lambda s: s._spoken, notify=modelsChanged)

    @Slot(str)
    def speak(self, language: str) -> None:
        """Only somebody who has chosen one gets it as a fixed setting. Otherwise the model goes on working it out, because the computer may be set to another."""
        self._spoken = language
        self.configure({"language": language if language in localstt.COHERE else "", "stt_local": localstt.recommended(language)})

    @Slot(bool)
    def finishSetUp(self, autostart: bool) -> None:
        """The last button of the first run."""
        try:
            start_at_login(autostart)
        except OSError:
            self.toast.emit("LibreWispr couldn't be set to start by itself")
        self.configure({"setup_done": True})

    def _setup(self) -> dict:
        """The first run's downloads as one: GB still to come, with how many of them it can be tried, how far it is, and what went wrong."""
        speech = localstt.together(self.config["stt_coming"] or self.config["stt_local"])
        parts = [(name, localstt) for name in speech] + ([(locallm.recommended(), locallm)] if locallm.available() else [])
        size = {name: kind.MODELS[name]["mb"] for name, kind in parts}
        job = {name: self._jobs.get(name, {}) for name in size}
        there = {name: 1.0 if kind.installed(name) else job[name].get("progress", 0.0) for name, kind in parts}
        return {"gb": sum(size[name] for name, kind in parts if not kind.installed(name)) / 1000, "first": size[speech[0]] / 1000 if len(speech) > 1 else 0, "share": sum(size[n] * there[n] for n in size) / sum(size.values()),
                "busy": any(j and not j["error"] for j in job.values()), "trouble": next((j["error"] for j in job.values() if j and j["error"]), "")}

    setup = Property(dict, _setup, notify=modelsChanged)

    @Slot()
    def stopSetUp(self) -> None:
        speech = self.config["stt_coming"] or self.config["stt_local"]
        for name in (*localstt.together(speech), locallm.recommended()):
            self.cancelDownload(name)
        if not localstt.installed(self.config["stt_local"]):
            self.configure({"stt_local": speech})

    def _download_next(self) -> None:
        if self._next:
            self.downloadModel(self._next.pop(0))

    @Slot(str)
    def cancelDownload(self, name: str) -> None:
        self._stop.add(name)
        self._next = [m for m in self._next if m != name]
        if name in localstt.together(self.config["stt_coming"]):
            self.configure({"stt_coming": ""})

    @Slot(str)
    def removeModel(self, name: str) -> None:
        def work():
            if name in locallm.MODELS or name in locallm.NOTES_MODELS:
                (self.client.local_llm if name in locallm.MODELS else self.client.local_big).stop()  # waits for it, if it's just starting
                locallm.remove(name)
            else:
                for ear in (self.client.local, self.client.local_quick, self.client.ear):
                    if ear.has(name):
                        ear.stop()
                localstt.remove(name)
            self._finished.emit(name, "")
        self._run(work)

    @Slot(str)
    def pullOllama(self, model: str) -> None:
        self._set_progress(model, 0.0, "Starting")

        def work():
            error = providers.pull_ollama(model, lambda p, stage: self._progress.emit(model, p, stage))
            self._finished.emit(model, error)
            self._found.emit(providers.find_local())
        self._run(work)

    @Slot()
    def tryCleanup(self) -> None:
        """Run one sentence through the clean-up model, so its effect and speed are visible."""
        said = "um so can we uh meet on tuesday no wait wednesday at three thirty pm"
        self._trial = {"busy": True, "said": said}
        self.modelsChanged.emit()

        def work():
            begun = time.monotonic()
            got = self.client.polish(said, "other", "formal", [])
            if got is None:  # the first request may only have loaded the model
                begun = time.monotonic()
                got = self.client.polish(said, "other", "formal", [])
            self._tried.emit({"said": said, "got": got or "", "ms": round((time.monotonic() - begun) * 1000)})
        self._run(work)

    def _set_status(self, s: dict) -> None:
        self._permission = s.pop("permission", "")
        self._server = s
        self.statusChanged.emit()

    def _set_found(self, f: dict) -> None:
        self._local = f
        self.modelsChanged.emit()

    def _set_listed(self, which: str, models: list, error: str) -> None:
        self._lists = {**self._lists, which: models, f"{which}_error": error}
        self.modelsChanged.emit()

    def _set_progress(self, name: str, progress: float, stage: str) -> None:
        self._jobs = {**self._jobs, name: {"progress": progress, "stage": stage, "error": ""}}
        self.modelsChanged.emit()

    def _set_finished(self, name: str, error: str) -> None:
        jobs = dict(self._jobs)
        jobs.pop(name, None)
        if error:
            jobs[name] = {"progress": 0, "stage": "", "error": error}
            self._next = []
        self._jobs = jobs
        new = not error and name in localstt.MODELS and localstt.installed(name)
        came = new and name == self.config["stt_coming"]
        if came:
            self.configure({"stt_source": "builtin", "stt_local": name, "stt_coming": ""})
        self.modelsChanged.emit()
        self._download_next()
        if name in locallm.NOTES_MODELS:
            self.notes.changed.emit()  # whether notes can be written
        if came or new and name == self.client.quick:
            self._run(self.client.get_ready)
        elif new and not self.config["setup_done"]:
            self._run(lambda: self.client.check(warm=True))  # into memory, so that the first try is quick
            if not QGuiApplication.focusWindow():
                self.engine.tell("LibreWispr is ready", f"Hold {self.engine.hotkeyLabel} and talk.")
        self.checkServer()

    def _set_tried(self, t: dict) -> None:
        self._trial = t
        self.modelsChanged.emit()


def install_menu_entry(only_if_missing: bool = False) -> Path | None:
    """Put LibreWispr in the applications menu, for copies that didn't come with an installer."""
    if only_if_missing and QStandardPaths.locate(QStandardPaths.StandardLocation.ApplicationsLocation, "sotto.desktop"):
        return None
    share = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    icon, path = share / "icons/hicolor/256x256/apps/sotto.png", share / "applications/sotto.desktop"
    for f in (icon, path):
        f.parent.mkdir(parents=True, exist_ok=True)
    if not icon.exists() and isinstance(QGuiApplication.instance(), QGuiApplication):  # drawing needs a screen connection
        draw_icon(256).save(str(icon))
    path.write_text(desktop_entry(["run"], str(icon)))
    return path


class App:
    def __init__(self, argv: list[str], hidden: bool = False):
        if LINUX and os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
            os.environ["QT_QPA_PLATFORM"] = "xcb"  # see desktop/wayland.py
            install_menu_entry(only_if_missing=True)  # desktops only grant permissions to apps they can name
        QQuickStyle.setStyle("Basic")
        # Colour-fringed text only works on opaque windows. On ours it came and went as things were redrawn, like a shadow.
        os.environ["QSG_DISTANCEFIELD_ANTIALIASING"] = "gray"
        self.qt = QApplication(argv)
        self.qt.setApplicationName("sotto")
        self.qt.setApplicationDisplayName("LibreWispr")
        self.qt.setDesktopFileName("sotto")
        self.qt.setQuitOnLastWindowClosed(False)
        self.qt.setWindowIcon(QIcon(draw_icon(256)))
        for f in (UI / "fonts").glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))

        self.config = Config()
        if self.config["stt_local"] not in localstt.available() or not (self.config["setup_done"] or self.config["stt_coming"] or localstt.installed(self.config["stt_local"])):
            self.config.data["stt_local"] = localstt.recommended(self.config["language"])
        self.store, rescued = rescue.opened()
        self.store.by_the_clock = self.config["notes_clock"]
        self.client = Client(self.config)
        self.engine = Engine(self.config, self.store, self.client)
        self.notes = Notes(self.config, self.store, self.client)
        self.engine.longRecording.connect(self.notes.toggle)
        self.cards = Cards(self.engine)
        self.notes.desktop = self.engine.desktop
        self.engine.unready.connect(lambda: self.engine.offer("LibreWispr needs a download first", "Open LibreWispr", self.show))
        self.notes.failed.connect(self.engine.tell)
        self.notes.stopped.connect(lambda: self.engine.busy(True))
        self._slow = QTimer(interval=30_000, singleShot=True)  # the speech server is away or there's a lot to do: don't keep the pill waiting
        self._slow.timeout.connect(lambda: self.engine.busy(False))
        self.notes.stopped.connect(self._slow.start)
        self.notes.finished.connect(self._recorded)
        self.hub = Hub(self.config, self.store, self.client, self.engine, self.notes)
        self.hub.best.begin()  # as early as possible, for whoever starts it for the first time
        self.hub.configChanged.connect(self.notes.changed)
        self.devices = Devices(self.config, self.store, self.notes, self.hub)
        self.capture = Capture(self.notes, self.engine)
        self.hub.configChanged.connect(self.capture.apply_config)
        self.capture.needModel.connect(lambda: self.hub.downloadModel(locallm.recommended_for_notes()))
        self.hub.modelsChanged.connect(self._write_waiting)
        self.capture.opened.connect(self._show_card)
        self.capture.configure = self.hub.configure
        self.capture.closed.connect(lambda: self.choices and self.choices.hide())
        self.capture.picking_starts.connect(self._make_way)
        self.capture.picking_ended.connect(self._picked)
        self.capture.changed.connect(self._place_bar)
        self.capture.ours = self._ours
        self.choices = self.bar = self.right = None  # the capture card, what to choose from in pick mode, and the card that puts the last text right. Loaded when they're first needed
        self.fix = Fix(self.hub)
        self.retouch = Retouch(self.engine, self.store, self.qt)
        self.engine.wordsLearned.connect(self.hub.dataChanged)
        self.retouch.teaching.connect(self.hub.emptyBin)  # a word that was just deleted may be the one that is taught again
        self.fix.opened.connect(self._show_fix)
        self.fix.closed.connect(lambda: self.right and self.right.hide())
        self.engine.on_us = self._on_us
        self.engine.records = lambda: self.notes.active
        self._askers: dict[str, recall.Recall] = {}  # agents and terminals that have asked something, each with its own last question
        self.memory = memory.Memory(DATA_DIR / "sotto.db", lambda: recall.kinds(self.config))
        self.asking = Asking(self.engine, recall.Recall(self.client, self.memory))
        self.asking.mind(self.notes)
        self.asking.opened.connect(lambda *where: (self.hub.showMoment(*where), self.show()))
        self.hub.configChanged.connect(self.asking.apply_config)
        self.hub.corrected.connect(self.asking.corrected)
        for gone in (self.hub.deleted, self.notes.deleted):
            gone.connect(lambda: (self.asking.forget(), self._askers.clear()))
        self.asking.apply_config()  # in the background: read what is new since the last time
        self.deck = Deck(self.cards, self.asking, self.fix, self.capture)
        self.notes.written.connect(lambda note: self.engine.offer("Your notes are ready", "Open", lambda: self._open_recording(note)))

        self.qml = interface()
        ctx = self.qml.rootContext()
        ctx.setContextProperty("engine", self.engine)
        ctx.setContextProperty("hub", self.hub)
        ctx.setContextProperty("notes", self.notes)
        ctx.setContextProperty("devices", self.devices)
        ctx.setContextProperty("capture", self.capture)
        ctx.setContextProperty("cards", self.cards)
        ctx.setContextProperty("asking", self.asking)
        ctx.setContextProperty("fix", self.fix)
        ctx.setContextProperty("deck", self.deck)
        for name in ("Cards.qml", "AnswerCard.qml", "Pill.qml", "Hub.qml"):
            self.qml.load(QUrl.fromLocalFile(str(UI / name)))
        if len(self.qml.rootObjects()) != 4:
            raise SystemExit("The interface failed to load")
        self.card, self.answer_card, self.pill, self.window = self.qml.rootObjects()
        self.pill.regionChanged.connect(self._region)
        self.engine.raisePill.connect(self._place)
        self.qt.primaryScreenChanged.connect(self._place)
        for s in self.qt.screens():
            s.availableGeometryChanged.connect(self._place)
        self._place()
        self.pill.show()
        for w in (self.pill, self.card, self.answer_card):
            self.engine.desktop.overlay(int(w.winId()))
        self._clickable = False
        self._region()
        if not LINUX:  # no click-through regions there: let the mouse in only while it is over the pill
            for w in (self.card, self.answer_card):
                self.engine.desktop.click_through(int(w.winId()), False)
            self._mouse = QTimer(interval=40)
            self._mouse.timeout.connect(self._follow_mouse)
            self._mouse.start()

        self._tray()
        self._asking: dict[int, QLocalSocket] = {}
        self._serial = itertools.count(1)
        self._released = 0.0
        self.hub.answered.connect(self._answer)
        self.hub.windowWanted.connect(self.show)
        updates = self.hub.updates
        updates.occupied, updates.seen, updates.leave = self._occupied, self.window.isVisible, self.qt.quit
        updates.found.connect(lambda version: self.engine.offer("Update available", "Show me", self._home, f"LibreWispr {version}"))
        if updates.step and hidden:  # it has just been updated, or that didn't work
            QTimer.singleShot(2500, lambda: self.engine.offer(updates.title, "Show me", self._home))
        self._listen()
        self.engine.changed.connect(self._presence)  # for the mark in coding agents
        self.engine.pillMoved.connect(self.hub.configChanged)  # the switch in the settings follows
        self.notes.changed.connect(self._presence)
        self.hub.poll.timeout.connect(presence.alive)
        self._moving = QTimer(interval=95)  # the pill in a terminal moves while something is heard
        self._moving.timeout.connect(self._presence)
        self._presence()
        threading.Thread(target=lambda: (refresh_login(), connect.refresh()), daemon=True).start()
        watch_microphones(self.hub.findMicrophones)
        self.hub.checkServer()
        self.hub.lookAtTheme()
        QTimer.singleShot(10_000, self.hub.goOn)
        self.hub.poll.start()
        if locallm.ROOMY and self.config["setup_done"]:
            QTimer.singleShot(1500, lambda: threading.Thread(target=self.client.get_ready, name="sotto-ready", daemon=True).start())
        if not hidden or not self.config["setup_done"]:
            self.show()
        if trouble := rescued or self.config.damaged:
            QTimer.singleShot(2500, lambda: self.engine.tell("Your history was damaged" if rescued else "Your settings were damaged", trouble))
        # Let Python see Ctrl+C / SIGTERM while Qt's loop is running.
        for end in (signal.SIGINT, signal.SIGTERM):
            signal.signal(end, lambda *_: QTimer.singleShot(0, self.qt.quit))  # by a timer, because before the loop runs, Qt forgets a quit
        self._beat = QTimer(interval=400)
        tidy(first=True)
        self._beat.timeout.connect(tidy)
        self._beat.start()

    def _occupied(self) -> bool:
        """Would closing now interrupt somebody, or something that is on its way?"""
        return bool(self.engine.recorder or self.engine.working or self.engine.holding or self.engine.state in ("recording", "processing") or self.notes.active
                    or self.notes.unfinished() and not self.notes.trouble or self.capture.isOpen or self.fix.isOpen or self.asking.standing() or self.cards.shown or self.hub.teach.stage
                    or any(not j["error"] for j in self.hub._jobs.values()) or any(c.property("transcribes") for c in self._asking.values()))

    def _presence(self) -> None:
        long = self.notes.active and not self.notes.paused and self.engine.state != "recording"
        hears = long or self.engine.state == "recording"
        presence.tell("recording" if hears else self.engine.state, self.sock.fullServerName(),
                      presence.bars(self.notes.bands if long else self.engine.bands) if hears and (long or self.engine.live) else "")
        if not hears:
            self._moving.stop()
        elif not self._moving.isActive() or self._moving.interval() != (290 if long else 95):  # for hours, it needn't be as smooth
            self._moving.start(290 if long else 95)

    def _place(self, *_) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or self.qt.primaryScreen()
        a = screen.availableGeometry()
        if a == screen.geometry():
            a.setBottom(a.bottom() - getattr(self.engine.desktop, "hidden_panel", 0))
        w, h = self.pill.width(), self.pill.height()
        self.pill.setGeometry(QRect(a.x() + (a.width() - w) // 2, a.y() + a.height() - h, w, h))
        self.pill.raise_()
        for w in (self.card, self.answer_card):
            w.setProperty("centre", a.x() + a.width() // 2)
        self._bottom = a.y() + a.height()
        self._stack()
        for w in (self.card, self.answer_card):
            w.raise_()  # without a compositor, the see-through part of the pill's window is black and would cover it

    def _stack(self) -> None:
        """A card stands on top of whatever the pill has to say, or of its menu. Which card that is: deck.py."""
        above = self.pill.property("hotAbove")
        for card in (self.choices, self.right):
            if card and card.isVisible():
                self._place_card(card)
        for w in (self.card, self.answer_card):
            w.setProperty("base", self._bottom - max(64, round(self.pill.height() - above.y()) + 10 if above.height() > 0 else 0))

    def _follow_mouse(self) -> None:
        if self.engine.desktop.clicked():  # Windows has to be asked, and at once: a moment later the mouse may have left the pill
            self.engine._moved(True)
        at = QCursor.pos() - self.pill.position()
        inside = any(self.pill.property(r).contains(at.x(), at.y()) for r in ("hot", "hotAbove"))
        if inside != self._clickable:
            self._clickable = inside
            self.engine.desktop.click_through(int(self.pill.winId()), not inside)

    def _region(self) -> None:
        self._stack()
        if not LINUX:
            return
        k = self.pill.devicePixelRatio()
        rects = [r for r in (self.pill.property("hot"), self.pill.property("hotAbove")) if r.width() > 0]
        self.engine.desktop.click_region(int(self.pill.winId()), [tuple(round(v * k) for v in (r.x(), r.y(), r.width(), r.height())) for r in rects])

    def _tray(self) -> None:
        icon = QIcon(draw_icon(64, "#000000", None) if MAC else draw_icon(64))
        icon.setIsMask(MAC)  # macOS recolours it to suit the menu bar
        self.tray = QSystemTrayIcon(icon, self.qt)
        self.menu = QMenu()
        for label, fn in (("Open LibreWispr", self.show), ("Start or stop dictating", self.engine.toggle),
                          ("Start or stop a long recording", self.notes.toggle), ("Take notes of a window", lambda: QTimer.singleShot(250, self.capture.choose)),
                          ("Ask what you've said", self.asking.talk),
                          ("Fix my last dictation" + (f"\t{self.engine.fixLabel}" if self.engine.fixLabel else ""), lambda: QTimer.singleShot(300, self.fix.open)),
                          ("Paste my last dictation" + (f"\t{self.engine.lastLabel}" if self.engine.lastLabel and self.config["paste_key"] else ""), lambda: QTimer.singleShot(300, self.engine.pasteLast)), ("Type it out, key by key", lambda: QTimer.singleShot(300, self.engine.typeLast)), (None, None), ("Quit", self.qt.quit)):
            if label is None:
                self.menu.addSeparator()
            else:
                a = QAction(label, self.menu)
                a.triggered.connect(lambda _=False, fn=fn: fn())
                self.menu.addAction(a)
        self.tray.setContextMenu(self.menu)
        self.tray.setToolTip("LibreWispr")
        self.tray.activated.connect(lambda why: self.show() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    def _listen(self) -> None:
        self.sock = QLocalServer()
        self.sock.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        for name in (SOCKET, f"/tmp/{SOCKET}"):  # the folder for temporary files can be too long: a socket's path may have a hundred characters
            QLocalServer.removeServer(name)
            if self.sock.listen(name):
                break
        self.sock.newConnection.connect(self._command)

    def _command(self) -> None:
        """Somebody is at the door. What they want is read as it comes in, because the dictation key is waited for in the same thread."""
        c = self.sock.nextPendingConnection()
        got, patience = bytearray(), QTimer(c, interval=5000, singleShot=True)
        patience.timeout.connect(lambda: c.abort())  # one that says nothing

        def read() -> None:
            got.extend(bytes(c.readAll().data()))
            patience.start()
            if got and (not got.startswith(b"json") or got.endswith(b"\n")):  # the plain commands have no line end
                c.readyRead.disconnect(read)
                patience.stop()
                self._obey(c, got.decode(errors="replace").strip())
        c.readyRead.connect(read)
        read()  # it may all be here already, and then there's no signal

    def _obey(self, c: QLocalSocket, cmd: str) -> None:
        if cmd in ("show", "here"):  # another copy was started. It hears that this one goes on, but not if this is the moment in which it quits: then the timer never comes
            QTimer.singleShot(50, lambda: c.isOpen() and (c.write(b"here"), c.flush(), c.disconnectFromServer()))
            return self.show() if cmd == "show" else None
        if cmd.startswith("json\t"):
            return self._request(c, cmd[5:])
        if cmd.startswith(("press", "release")):
            c.disconnectFromServer()
            return self._bound_key(*cmd.split(" "))
        if cmd.startswith("transcribe\t"):
            return self._transcribe(c, cmd.split("\t", 1)[1])
        fn = {"toggle": self.engine.toggle, "cancel": self.engine.cancel, "record": self.notes.toggle, "paste": self.engine.pasteLast, "type": self.engine.typeLast, "fix": self.fix.open, "words": self._words_changed, "quit": self.qt.quit}.get(cmd)
        c.disconnectFromServer()
        if fn:
            fn()

    def _words_changed(self) -> None:
        """`librewispr words` has written to the dictionary from outside."""
        self.hub.emptyBin()
        self.store.reread()
        self.hub.dataChanged.emit()

    def _bound_key(self, what: str, at: str = "") -> None:
        """`librewispr press` and `librewispr release`, run by a desktop's key bindings. Each is a program of its own, so after a quick tap
        the release can overtake the press. The time each one was started puts them back in order."""
        when = float(at or time.monotonic())
        if what == "release":
            self._released = when
            self.engine._on_key("up", when)
        else:
            self.engine._on_key("down", when)
            if self._released > when:
                self.engine._on_key("up", self._released)

    def _transcribe(self, c: QLocalSocket, path: str) -> None:
        """One piece of `librewispr transcribe`, cut and converted by that command: the same models, dictionary and clean-up for other programs."""
        key, personal = next(self._serial), self.store.personal()
        self._asking[key] = c
        c.setProperty("transcribes", True)
        c.disconnected.connect(lambda: self._asking.pop(key, None))

        def work():
            try:
                with wave.open(path) as f:
                    if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (16000, 1, 2):
                        raise ValueError
                    pcm = f.readframes(f.getnframes())
                self.client.check(warm=True)
                raw = self.client.transcribe(pcm)
                out = self.client.clean(raw, "other", "formal", personal)[0] if raw else ""
                answer = {"text": text.expand_snippets(out, snippets), "raw": raw}
            except ServerError as e:
                answer = {"error": str(e)}
            except (OSError, EOFError, ValueError, wave.Error):
                answer = {"error": "Needs a 16 kHz mono 16-bit WAV file"}
            self.hub.answered.emit(key, json.dumps(answer) + "\n")
        snippets = self.store.snippets()
        threading.Thread(target=work, daemon=True).start()

    def _recorded(self, note: int, length: str) -> None:
        """A long recording has ended and is transcribed."""
        self._slow.stop()
        self.engine.busy(False)
        if why := self.notes.cut_short.pop(note, ""):  # once more, because it was most likely gone by now
            return self.engine.offer(why, "Open", lambda: self._open_recording(note))
        if not length:
            return self.engine.tell("There was nothing to hear" if note == self.capture.last else "Didn't catch that")
        if note == self.capture.last:
            return self.engine.tell(f"Saved, {length}", "Your notes are being written.") if self.config["notes_write"] and self.client.writer else \
                self.engine.offer(f"Saved to Recordings, {length}", "Open", lambda: self._open_recording(note))
        words = self.notes.as_text(note)
        if self.notes.belongs_in(note, self.engine.desktop.focused()):
            return self.engine.paste_text(words)
        self.engine.offer(f"Saved to Recordings, {length}", "Paste it", lambda: self.engine.paste_text(words))

    def _write_waiting(self) -> None:
        """The model for notes arrived after the capture it was downloaded for had ended."""
        note, info = self.capture.last, self.store.note(self.capture.last)
        if info and not info["written"] and self.config["notes_write"] and self.client.writer and self.store.parts(note) and not self.notes.left(note):
            self.notes.write(note)

    def _show_card(self) -> None:
        """The capture card, just above the pill. It takes the keyboard: Enter starts, Escape closes."""
        self.fix.close()
        if not self.choices:
            self.qml.load(QUrl.fromLocalFile(str(UI / "CaptureCard.qml")))
            self.choices = self.qml.rootObjects()[-1]
            self.choices.heightChanged.connect(lambda: self._place_card(self.choices))
        self._open_card(self.choices)

    def _show_fix(self) -> None:
        """The last text, ready to be put right, in the same place."""
        if self.capture.isOpen:
            self.capture.close()
        if not self.right:
            self.qml.load(QUrl.fromLocalFile(str(UI / "FixCard.qml")))
            self.right = self.qml.rootObjects()[-1]
            self.right.heightChanged.connect(lambda: self._place_card(self.right))
        self._open_card(self.right)

    def _open_card(self, card) -> None:
        self._place_card(card)
        card.show()
        card.raise_()
        card.requestActivate()
        if hasattr(self.engine.desktop, "to_front"):
            self.engine.desktop.to_front(int(card.winId()))

    def _on_us(self) -> bool:
        """Is the mouse on the pill or on one of the cards? A click there changes nothing in the app being used."""
        at, on = QCursor.pos(), self.pill.position()
        parts = [r.toRect() for r in (self.pill.property("hot"), self.pill.property("hotAbove")) if r and r.width() > 1]
        return any(p.contains(at - on) for p in parts) or any(c and c.isVisible() and c.geometry().contains(at) for c in (self.card, self.answer_card, self.choices, self.right))

    def _make_way(self) -> None:
        """Pick mode starts: our own window is most likely lying on top of the one that's wanted."""
        self._was_open = self.window.isVisible()
        self.window.hide()
        self.capture.picker.still = self.hub.still

    def _picked(self, something: bool) -> None:
        if self.bar:
            self.bar.hide()
        if self._was_open and not something:
            self.show()

    def _ours(self) -> list[QRect]:
        """Where the pill and the cards cover the screen."""
        parts = [r.toAlignedRect() for r in (self.pill.property("hot"), self.pill.property("hotAbove")) if r and r.width() > 1]
        return [real(self.pill, p) for p in parts] + [real(w) for w in (self.card, self.answer_card, self.choices, self.right) if w and w.isVisible()]

    def _place_bar(self) -> None:
        """The three choices, at the bottom of the screen the pointer is on."""
        if not self.capture.picker.cover:
            return self.bar.hide() if self.bar else None
        if not self.bar:
            self.qml.load(QUrl.fromLocalFile(str(UI / "PickBar.qml")))
            self.bar = self.qml.rootObjects()[-1]
        a = self.capture.picker.cover.screen().availableGeometry()
        at = QPoint(a.x() + (a.width() - self.bar.width()) // 2, a.y() + a.height() - self.bar.height() - 64)
        if not self.bar.isVisible() or at != self.bar.position():
            self.bar.setPosition(at)
            self.bar.show()
            self.engine.desktop.overlay(int(self.bar.winId()))
            if not LINUX:
                self.engine.desktop.click_through(int(self.bar.winId()), False)
            self.bar.raise_()

    def _place_card(self, card) -> None:
        """On top of the pill, and of what the pill has to say."""
        pill, above, base = self.pill.geometry(), self.pill.property("hotAbove"), self._bottom - 64
        if above.height() > 0:
            base = min(base, pill.y() + round(above.y()) - 10)
        card.setPosition(pill.x() + (pill.width() - card.width()) // 2, base - card.height())

    def _open_recording(self, note: int) -> None:
        self.show()
        self.hub.openRecording.emit(note)

    @staticmethod
    def _session(q: dict) -> None:
        """An agent says which folder it works in."""
        project.tell(str(q["id"]), str(q["folder"]), str(q.get("terminal", "")), q.get("names"), bool(q.get("ended")))

    def _request(self, c: QLocalSocket, body: str) -> None:
        """What `librewispr listen` and agents ask for. Only programs run by the same user can reach this socket."""
        key = next(self._serial)  # never used again, so a late answer can't reach somebody else
        self._asking[key] = c

        def gone() -> None:
            if self._asking.pop(key, None) and self.engine.recorder and self.engine.session.reply is reply:  # it hung up without an answer, so nobody waits for what is said now
                self.engine.cancel(silent=True)
        c.disconnected.connect(gone)

        def reply(answer: dict) -> None:
            self.hub.answered.emit(key, json.dumps(answer, ensure_ascii=False) + "\n")
        try:
            q = json.loads(body)
            what, engine = q.get("do"), self.engine
            if what != "hook":  # an agent that asks right after a dictation is asking about that one, too
                engine.write_down()
            if what == "listen":
                if not engine.listen(str(q.get("folder", "")), reply, asking=bool(q.get("asking"))):
                    reply({"error": "The microphone is already in use"})
            elif what == "hook":
                if w := q.pop("where", None):
                    self._session(w)
                def answer(got: dict) -> None:  # set aside, the hook stays connected for as long as the agent's own prompt is open
                    if "later" not in got or q.get("hides"):
                        return reply(got)
                    c.write(b'{"later": true}\n')
                    c.flush()
                if card := self.cards.news(q, answer):
                    c.disconnected.connect(lambda: self.cards.drop(card))
                    c.write(b'{"card": true}\n')  # so that the agent knows it's worth waiting
                    c.flush()
                else:
                    reply({})
            elif what == "ask_by_voice":
                aside = {"error": "The user set this question aside. Ask it in the conversation instead."}
                card = self.cards.news({**q, "event": "asks", "questions": [{"text": q["question"]}]},
                                       lambda got: reply({"text": got["answers"][0]} if "answers" in got else aside))
                c.disconnected.connect(lambda: self.cards.drop(card))
            elif what == "record":
                notes, to = self.notes, str(q.get("to", ""))
                if q.get("stop"):
                    was = notes.active
                    notes.stop()
                    return reply({"text": "Stopped"} if was else {"error": "Nothing is being recorded"})
                if notes.active and to and self.store.note(notes.current)["private"]:
                    return reply({"error": "This recording is private, so it isn't written to a file. You can export it in LibreWispr"})
                if notes.active and (to or q.get("slides")):
                    to and notes.save_to(notes.current, to)
                elif notes.active:
                    return reply({"error": "Already recording. Add --to to give it a file, or --stop to end it"})
                else:
                    notes.start(to, str(q.get("kind", "")))
                if q.get("slides") and notes.active and not notes.watch_named(str(q["slides"])):
                    return reply({"error": f"Recording, but there's no window called \"{q['slides']}\" to read slides from"})
                info = self.store.note(notes.current) if notes.active else None
                reply({"text": f"Recording to {info['file']}" if info["file"] else "Recording"} if info else {"error": FULL if notes.room() < NO_MB else "Can't open the microphone"})
            elif what == "ask_aloud":
                self.asking.talk()
                reply({"text": ""} if engine.asking else {"error": "The microphone is already in use"})
            elif what in ("recall", "ask_memory"):
                self._recall(q, reply)
            elif what == "capture":
                reply(self._capture(q))
            elif what in ("stop", "cancel"):
                engine.stop() if what == "stop" else engine.cancel(silent=True)
                reply({"text": ""})
            elif what == "search_dictations":
                rows = self.store.history(str(q.get("query", "")), min(200, int(q.get("limit", 20))))
                reply({"dictations": [{"when": f"{h['day']}, {h['time']}", "app": h["app"], "text": h["text"], **({"device": h["from"]} if h["from"] else {})} for h in rows if h["text"]]})
            elif what in ("recap", "recall_session"):
                where, back = Path(str(q.get("folder", ""))).resolve(), max(1, int(q.get("back", 1)))

                def recap():
                    found = self.store.sessions(str(project._top(where) or where))
                    reply({"text": self.store.recap(found[back - 1])} if len(found) >= back else {"error": "Nothing has been dictated in this project yet"})
                self.devices.then(recap)  # the last session may have been on another device, a minute ago
            elif what == "session":  # an agent says which folder it works in, see `librewispr hook`
                self._session(q)
                reply({"text": ""})
            elif what == "sync":
                reply({"sync": self.devices.request(q)})
            elif what == "list_recordings":
                reply({"recordings": [{"id": n["id"], "title": n["name"], "when": n["when"], "length": n["length"]} for n in self.store.notes() if not n["private"]]})
            elif what == "read_recording":
                found = (self.store.note(int(q["id"])) or {"private": 1})["private"] == 0
                reply({"text": self.notes.as_text(int(q["id"]), markdown=True)} if found else {"error": "There is no recording with that id"})
            elif what == "handoff":
                ready = [n["id"] for n in self.store.notes() if n["parts"] and not n["private"]]
                back = max(1, int(q.get("back", 1)))
                reply({"text": self.notes.hand_over(ready[back - 1])} if len(ready) >= back else {"error": "There is no recording to hand over"})
            elif what == "add_words":
                self.hub.emptyBin()
                words = [str(w).strip() for w in q.get("words", []) if 1 < len(str(w).strip()) <= 60][:100]
                for w in words:
                    self.store.add_word(w)
                self.hub.dataChanged.emit()
                reply({"text": f"Added {len(words)} words"})
            else:
                reply({"error": "LibreWispr doesn't know that request"})
        except (ValueError, KeyError, TypeError):
            reply({"error": "That request wasn't understood"})

    def _recall(self, q: dict, reply) -> None:
        """`librewispr ask` and agents. They get the answer and the passages it comes from, nothing else."""
        for_agent = q["do"] == "ask_memory" or bool(q.get("program"))
        question, who = str(q["question"]).strip()[:500], f"{q['do']} {for_agent} {q.get('who', '')}"
        if not question:
            return reply({"error": "Ask something"})
        if who not in self._askers and len(self._askers) > 20:
            self._askers.pop(next(iter(self._askers)))
        asker, personal = self._askers.setdefault(who, recall.Recall(self.client, self.memory, for_agent)), self.store.personal()

        def work() -> None:
            with self.asking.turn(for_agent):
                a = asker.ask(question, personal, write=q.get("write", True))
            reply({"text": recall.for_agents(a)} if q["do"] == "ask_memory" else {**recall.as_data(a), "text": recall.as_text(a)})
        threading.Thread(target=work, daemon=True).start()

    def _capture(self, q: dict) -> dict:
        """`librewispr capture`: with a window named, it starts at once."""
        capture, name, kind = self.capture, str(q.get("window", "")).lower(), str(q.get("kind", ""))
        if q.get("stop") or capture.running and not name:
            was = capture.running
            self.notes.stop() if was else None
            return {"text": "Stopped"} if was else {"error": "Nothing is being captured"}
        if self.notes.active:
            return {"error": "Already recording. Stop it first"}
        if not capture.sees and name:
            return {"error": "On Wayland, LibreWispr can't see other windows. Leave the name out to take notes of the sound"}
        found = [w for w in self.engine.desktop.windows() if name in f"{w['title']} {w['app']}".lower()] if capture.sees and name else []
        if name and not found:
            return {"error": f"There's no window called \"{q['window']}\""}
        front = self.engine.desktop.focused() if q.get("typed") else None
        if front and front.get("terminal") and not name:  # the window in front is the terminal the command was typed in
            found = [w for w in self.engine.desktop.windows() if w["id"] != front.get("window")]
        if len(found) > 1:
            capture.choose([w["id"] for w in found])
            return {"text": "Click the window you mean"}
        said = capture.begin(found[0]["id"] if found else 0, kind, str(q.get("to", "")), clear=bool(name))
        return {"text": said} if capture.running or capture.isOpen else {"error": said}

    def _answer(self, key: int, answer: str) -> None:
        if c := self._asking.pop(key, None):
            c.write(answer.encode())
            c.flush()
            c.disconnectFromServer()

    def show(self) -> None:
        self.hub.dataChanged.emit()
        self.window.show()
        self.window.raise_()
        self.window.requestActivate()
        self.hub.lookAtTheme()

    def _home(self) -> None:
        self.hub.openPage.emit("home")
        self.show()

    def run(self) -> int:
        code = self.qt.exec()
        self.sock.close()  # nobody answers any more, so a copy that is started now waits until this one is gone
        self.hub.emptyBin()
        self.capture.shutdown()
        presence.gone()
        self.devices.shutdown()
        self.notes.shutdown()
        self.engine.shutdown()
        self.hub.best.close()
        for model in (self.client.local, self.client.local_quick, self.client.ear, self.client.local_llm, self.client.local_big):
            model.close()
        self.tray.hide()
        # Tear the interface down before the objects it is bound to.
        del self.qml
        return code


def send(cmd: str, wait: float = 0.5) -> bytes | None:
    """Pass a command to the running app, and wait for its answer or for it to hang up. None if there's no app."""
    s = QLocalSocket()
    for door in (SOCKET, presence.door()):  # it may have been started with another name for the same screen, :0.0 and not :0
        s.connectToServer(door)
        if s.waitForConnected(300):
            break
    else:
        return None
    s.write(cmd.encode())
    s.waitForBytesWritten(300)
    s.waitForReadyRead(round(wait * 1000))
    return bytes(s.readAll().data())
