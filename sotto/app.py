"""The desktop app: a window, a floating pill, cards and a tray icon around the engine (core.py)."""
from __future__ import annotations

import json
import os
import threading
import time
import wave
from datetime import datetime
from importlib.util import find_spec
from pathlib import Path

from PySide6.QtCore import Property, QObject, QPoint, QRect, QRectF, QStandardPaths, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QCursor, QDesktopServices, QFont, QFontDatabase, QGuiApplication, QIcon, QPainter, QPixmap, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickTextDocument
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon
from sotto_cli import connect, places

from . import __version__, bring, core, locallm, localstt, playing, project, providers, route, sheet, sounds, text
from .client import Client, ServerError
from .config import DATA_DIR, Config
from .desktop import HOTKEYS, ask_permission
from .desktop import permission as permission_needed
from .engine import Engine, plain
from .learn import study
from .notes import Notes
from .outline import real
from .rows import Rows
from .shelf import moving
from .shelf.keeper import Shelf
from .store import Store, label
from .system import LINUX, MAC, Login, command, desktop_entry, first_name, microphones, prefers_dark, prefers_still

UI = Path(__file__).parent / "ui"
PAGE = 40  # rows of history shown before scrolling further
LOGIN = Login("sotto", command("run", "--hidden"))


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


class Hub(QObject):
    """Everything the main window reads and changes."""
    dataChanged = Signal()
    sessionsChanged = Signal()
    configChanged = Signal()
    statusChanged = Signal()
    modelsChanged = Signal()
    toast = Signal(str)
    themeChanged = Signal()
    _scheme = Signal(bool, bool)
    openPage = Signal(str)
    openRecording = Signal(int)
    windowWanted = Signal()
    micsChanged = Signal()
    _heard = Signal(list)
    _status = Signal(dict)
    _found = Signal(dict)
    _listed = Signal(str, list, str)
    _progress = Signal(str, float, str)
    _finished = Signal(str, str)
    _tried = Signal(dict)
    _studied = Signal(list)
    _retried = Signal(int, str, str, str)
    agentsChanged = Signal()
    _agents_found = Signal(list)
    _handed = Signal(str, str)
    folderChanged = Signal()
    _moved = Signal(str)

    def __init__(self, config: Config, store: Store, client: Client, engine: Engine, notes: Notes):
        super().__init__()
        self.config, self.store, self.client, self.engine, self.notes = config, store, client, engine, notes
        self._query, self._shown, self._rows = "", PAGE, Rows()
        self._dark = prefers_dark() if config["theme"] == "system" else False
        self._still = False
        self._scheme.connect(self._set_scheme)
        self._server = {"ok": True, "message": "", "llm": True, "clean": ""}
        self._local: dict = {}
        self._lists: dict = {"stt": [], "llm": [], "stt_error": "", "llm_error": ""}
        self._jobs: dict[str, dict] = {}  # downloads in progress: {name: {"progress", "stage", "error"}}
        self._stop: set[str] = set()
        self._next: list[str] = []  # to download after the current one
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
        self.findMicrophones()
        self._retrying: set[int] = set()
        self._shelf: Shelf | None = None
        self._moved.connect(lambda text: (self.toast.emit(text), self.folderChanged.emit()))
        self._wanted = 0  # the dictation in the history that is typed as soon as it is transcribed
        engine.tryAgain.connect(self._try_and_paste)
        self.dataChanged.connect(self._show_history)
        self.dataChanged.connect(self.sessionsChanged)
        engine.delivered.connect(self.dataChanged)
        notes.dataChanged.connect(self.dataChanged)
        self.poll = QTimer(self, interval=30000)
        self.poll.timeout.connect(self.checkServer)
        self.prune()

    def _run(self, fn) -> None:
        threading.Thread(target=fn, daemon=True).start()

    # --- history ------------------------------------------------------------------------------------------
    def _greeting(self) -> str:
        h = datetime.now().hour
        name = self.config["name"] or first_name()
        return f"Good {'morning' if 4 < h < 12 else 'afternoon' if 11 < h < 18 else 'evening'}" + (f", {name}" if name else "")

    greeting = Property(str, _greeting, notify=dataChanged)
    history = Property(QObject, lambda s: s._rows, constant=True)
    wordsSaid = Property(int, lambda s: s.store.words_said(), notify=dataChanged)
    words = Property(list, lambda s: s.store.words(), notify=dataChanged)
    snippets = Property(list, lambda s: s.store.snippets(), notify=dataChanged)
    recordings = Property(list, lambda s: s.store.notes(), notify=dataChanged)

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

    def _show_history(self) -> None:
        self._rows.show(self.store.history(self._query, self._shown))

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
        self._show_history()
        self.sessionsChanged.emit()

    @Slot(str)
    def copy(self, value: str) -> None:
        QGuiApplication.clipboard().setMimeData(plain(value))
        self.toast.emit("Copied")

    @Slot(int)
    def deleteEntry(self, id_: int) -> None:
        self.store.delete_history(id_)
        self.prune()

    retrying = Property(list, lambda s: list(s._retrying), notify=dataChanged)

    @Slot(int)
    def retryEntry(self, id_: int) -> None:
        """Transcribe a dictation that failed earlier, from the sound that was kept."""
        row, personal = self.store.entry(id_), self.store.personal()
        if not row or not row["audio"] or id_ in self._retrying:
            return
        self._retrying.add(id_)
        self.dataChanged.emit()

        def work():
            try:
                with wave.open(row["audio"]) as f:
                    pcm = f.readframes(f.getnframes())
                self.client.check(warm=True)
                raw = self.client.transcribe(pcm)
                self._retried.emit(id_, raw, self.client.clean(raw, "other", "formal", personal)[0] if raw else "", "")
            except ServerError as e:
                self._retried.emit(id_, "", "", str(e))
            except (OSError, EOFError, wave.Error):
                self._retried.emit(id_, "", "", "The recording is gone")
        self._run(work)

    def _try_and_paste(self, id_: int) -> None:
        self._wanted = id_
        self.retryEntry(id_)

    def _set_retried(self, id_: int, raw: str, out: str, error: str) -> None:
        self._retrying.discard(id_)
        row, wanted, self._wanted = self.store.entry(id_), self._wanted == id_, 0 if self._wanted == id_ else self._wanted
        tell = self.engine.tell if wanted else self.toast.emit
        if error or not row:
            self.dataChanged.emit()
            return tell(error or "It isn't in the history any more")
        Path(row["audio"]).unlink(missing_ok=True)
        if out:
            self.store.recovered(id_, raw, out)
            self.engine.paste_text(out) if wanted else self.copy(out)
        else:
            self.store.delete_history(id_)
            tell("There was no speech in it")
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

    sessions = Property(list, lambda s: s.store.sessions(query=s._query, private=True), notify=sessionsChanged)
    hasSessions = Property(bool, lambda s: s.store.has_sessions(), notify=dataChanged)
    sounds = Property(list, lambda s: [{"value": k, "label": v} for k, v in sounds.CHOICES.items()], constant=True)

    @Slot(str)
    def hear(self, style: str) -> None:
        sounds.play("start", style)
        QTimer.singleShot(900, lambda: sounds.play("stop", style))

    @Slot(float)
    def copySession(self, id_: float) -> None:
        if s := next((s for s in self.store.sessions(private=True) if s["id"] == id_), None):
            self.copy(self.store.recap(s))

    @Slot(int, str)
    def editEntry(self, id_: int, value: str) -> None:
        """The user corrected a transcript: keep the new text, and learn from the difference."""
        learned = self.store.edit_history(id_, value.strip(), learn=self.config["learn"])
        self.dataChanged.emit()
        self.toast.emit("Learned " + ", ".join(learned) if learned else "Saved")

    @Slot()
    def forgetLearned(self) -> None:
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
        self.store.delete_history()
        self.prune()
        self.toast.emit("History deleted")

    @Slot()
    def prune(self) -> None:
        core.prune(self.config, self.store, self.notes)
        self.dataChanged.emit()

    @Slot(str, str)
    def addWord(self, word: str, sounds: str) -> None:
        self.store.add_word(word, sounds)
        self.dataChanged.emit()

    @Slot(int)
    def deleteWord(self, id_: int) -> None:
        self.store.delete_word(id_)
        self.dataChanged.emit()

    @Slot(str, str)
    def addSnippet(self, trigger: str, value: str) -> None:
        self.store.add_snippet(trigger, value)
        self.dataChanged.emit()

    @Slot(int)
    def deleteSnippet(self, id_: int) -> None:
        self.store.delete_snippet(id_)
        self.dataChanged.emit()

    @Slot(str, result=str)
    def lookOver(self, value: str) -> str:
        """What a pasted list would add, before anything is added."""
        found = bring.read(value)
        return str(found) if found.words or found.snippets else ""

    @Slot(result=str)
    def readList(self) -> str:
        path, _ = QFileDialog.getOpenFileName(None, "Choose a list of words", str(Path.home()), "Lists (*.csv *.tsv *.txt *.md);;All files (*)")
        try:
            return Path(path).read_text(encoding="utf-8-sig", errors="replace")[:1_000_000] if path else ""
        except OSError as e:
            self.toast.emit(e.strerror or "Couldn't read that file")
            return ""

    @Slot(str)
    def bringList(self, value: str) -> None:
        found = self.store.bring(value)
        self.dataChanged.emit()
        self.toast.emit(f"Added {found}")

    @Slot()
    def saveList(self) -> None:
        path, _ = QFileDialog.getSaveFileName(None, "Save your words and snippets", str(Path.home() / "sotto-words.csv"), "CSV (*.csv)")
        if path:
            try:
                Path(path).write_text(bring.write(self.store.words(), self.store.snippets()), encoding="utf-8")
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
        doc.setMarkdown(markdown)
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
        self.dataChanged.emit()

    @Slot(str, bool)
    def setPrivateDay(self, day: str, on: bool) -> None:
        self.store.set_private_day(day, on)
        self.dataChanged.emit()

    # --- the folder with everything -------------------------------------------------------------------------
    def keep(self, shelf: Shelf | None) -> None:
        self._shelf = shelf
        if shelf:
            shelf.changed.connect(self.folderChanged)

    def _folder(self) -> dict:
        if not self._shelf:
            return {"path": "", "trouble": "", "vanished": False, "old": ""}
        state = self._shelf.state
        wrong = [*state["trouble"].values(), *state["notices"]]
        return {"path": places.short(self._shelf.home), "trouble": "\n".join(wrong), "vanished": any("suddenly missing" in w for w in state["trouble"].values()),
                "old": "" if wrong or state["left"] else ", ".join(places.short(p) for p in moving.old())}

    folder = Property(dict, _folder, notify=folderChanged)

    @Slot()
    def openFolder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(places.home())))

    @Slot()
    def moveFolder(self) -> None:
        to = QFileDialog.getExistingDirectory(None, "Choose where your folder goes", str(Path.home()))
        if to:
            path = Path(to)
            path = path if not any(path.iterdir()) else path / "Sotto"
            self._in_folder(lambda mirror: mirror.move(path), lambda: f"It's in {places.short(path)} now")

    @Slot(bool)
    def settleFolder(self, keep: bool) -> None:
        """After things were suddenly missing from it: put them back, or let them go."""
        self._in_folder(lambda mirror: [mirror.decide(name, keep) for name, why in mirror.trouble.items() if "suddenly missing" in why] and None, lambda: "Put back" if keep else "Deleted")

    def _in_folder(self, job, done) -> None:
        self._run(lambda: self._moved.emit(self._shelf.ask(job).get("error") or done()))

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
                                         "has_llm_key": bool(s.config["llm_key"]), "autostart": LOGIN.on()}, notify=configChanged)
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

    mics = Property(list, lambda s: s._mics, notify=micsChanged)

    @Slot()
    def findMicrophones(self) -> None:
        """Asks the sound system, which can take its time to answer."""
        self._run(lambda: self._heard.emit(microphones()))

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
            LOGIN.set(bool(value))
            self.configChanged.emit()
        else:
            self.configure({key: value})

    @Slot("QVariantMap")
    def configure(self, values: dict) -> None:
        self.config.update(values)
        self.engine.apply_config()
        self.configChanged.emit()
        if any(k.startswith(("stt_", "llm_", "cleanup")) for k in values):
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
        if "keep_days" in values:
            self.prune()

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
    localModels = Property(list, lambda s: [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "best": k == localstt.recommended(), "installed": localstt.installed(k)}
                                            for k, m in localstt.MODELS.items() if k in localstt.available()], notify=modelsChanged)

    cleanupModels = Property(list, lambda s: [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "best": k == locallm.recommended(), "installed": locallm.installed(k)}
                                              for k, m in locallm.MODELS.items()] if locallm.available() else [], notify=modelsChanged)

    notesModels = Property(list, lambda s: [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "installed": locallm.installed(k)}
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

    @Slot()
    def setUp(self) -> None:
        """The first run: download what suits this computer, speech first, because that is enough to try it."""
        speech, cleaner = self.config["stt_local"], locallm.recommended()
        self.configure({"stt_local": speech, "stt_source": "builtin", "cleanup": True, "llm_source": "builtin", "llm_local": cleaner})
        self._next = [m for m, there in ((speech, localstt.installed(speech)), (cleaner, locallm.installed(cleaner) or not locallm.available())) if not there]
        self._download_next()

    def _setup(self) -> dict:
        """The first run's downloads as one: GB still to come, how far it is, and what went wrong."""
        parts = [(self.config["stt_local"], localstt)] + ([(locallm.recommended(), locallm)] if locallm.available() else [])
        size = {name: kind.MODELS[name]["mb"] for name, kind in parts}
        job = {name: self._jobs.get(name, {}) for name in size}
        there = {name: 1.0 if kind.installed(name) else job[name].get("progress", 0.0) for name, kind in parts}
        return {"gb": sum(size[name] for name, kind in parts if not kind.installed(name)) / 1000, "share": sum(size[n] * there[n] for n in size) / sum(size.values()),
                "busy": any(j and not j["error"] for j in job.values()), "trouble": next((j["error"] for j in job.values() if j and j["error"]), "")}

    setup = Property(dict, _setup, notify=modelsChanged)

    @Slot()
    def stopSetUp(self) -> None:
        for name in (self.config["stt_local"], locallm.recommended()):
            self.cancelDownload(name)

    def _download_next(self) -> None:
        if self._next:
            self.downloadModel(self._next.pop(0))

    @Slot(str)
    def cancelDownload(self, name: str) -> None:
        self._stop.add(name)
        self._next = [m for m in self._next if m != name]

    @Slot(str)
    def removeModel(self, name: str) -> None:
        def work():
            if name in locallm.MODELS or name in locallm.NOTES_MODELS:
                (self.client.local_llm if name in locallm.MODELS else self.client.local_big).stop()  # waits for it, if it's just starting
                locallm.remove(name)
            else:
                if name in localstt.SPEAKERS:
                    self.client.ear.stop()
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
        self.modelsChanged.emit()
        self._download_next()
        if name in locallm.NOTES_MODELS:
            self.notes.changed.emit()  # whether notes can be written
        if not self.config["setup_done"] and name in localstt.MODELS and localstt.installed(name):
            self._run(lambda: self.client.check(warm=True))  # into memory, so that the first try is quick
            if not QGuiApplication.focusWindow():
                self.engine.tell("Sotto is ready", f"Hold {self.engine.hotkeyLabel} and talk.")
        self.checkServer()

    def _set_tried(self, t: dict) -> None:
        self._trial = t
        self.modelsChanged.emit()


def install_menu_entry(only_if_missing: bool = False) -> Path | None:
    """Put Sotto in the applications menu, for copies that didn't come with an installer."""
    if only_if_missing and QStandardPaths.locate(QStandardPaths.StandardLocation.ApplicationsLocation, "sotto.desktop"):
        return None
    share = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    icon, path = share / "icons/hicolor/256x256/apps/sotto.png", share / "applications/sotto.desktop"
    for f in (icon, path):
        f.parent.mkdir(parents=True, exist_ok=True)
    if not icon.exists() and isinstance(QGuiApplication.instance(), QGuiApplication):  # drawing needs a screen connection
        draw_icon(256).save(str(icon))
    path.write_text(desktop_entry(command("run"), str(icon)))
    return path


class App(core.Core):
    name, has_window = "Sotto Desktop", True

    def __init__(self, argv: list[str], hidden: bool = False):
        if LINUX and os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
            os.environ["QT_QPA_PLATFORM"] = "xcb"  # see desktop/wayland.py
            install_menu_entry(only_if_missing=True)  # desktops only grant permissions to apps they can name
        QQuickStyle.setStyle("Basic")
        # Colour-fringed text only works on opaque windows. On ours it came and went as things were redrawn, like a shadow.
        os.environ["QSG_DISTANCEFIELD_ANTIALIASING"] = "gray"
        qt = QApplication(argv)
        qt.setApplicationName("sotto")
        qt.setApplicationDisplayName("Sotto")
        qt.setDesktopFileName("sotto")
        qt.setQuitOnLastWindowClosed(False)
        qt.setWindowIcon(QIcon(draw_icon(256)))
        for f in (UI / "fonts").glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))

        super().__init__(qt)
        self.engine.unready.connect(lambda: self.engine.offer("Sotto needs a download first", "Open Sotto", self.show))
        self.hub = Hub(self.config, self.store, self.client, self.engine, self.notes)
        self.hub.configChanged.connect(self.notes.changed)
        self.hub.configChanged.connect(self.configChanged)
        self.hub.dataChanged.connect(self.dataChanged)
        self.attach(self.hub)
        self.hub.keep(self.shelf)
        self.hub.configChanged.connect(self.capture.apply_config)
        self.capture.needModel.connect(lambda: self.hub.downloadModel(locallm.NOTES))
        self.hub.modelsChanged.connect(self.write_waiting)
        self.capture.opened.connect(self._show_card)
        self.capture.closed.connect(lambda: self.choices and self.choices.hide())
        self.capture.picking_starts.connect(self._make_way)
        self.capture.picking_ended.connect(self._picked)
        self.capture.changed.connect(self._place_bar)
        self.capture.ours = self._ours
        self.choices = self.bar = None  # the capture card, and what to choose from in pick mode. Loaded when they're first needed
        self.notes.written.connect(lambda note: self.engine.offer("Your notes are ready", "Open", lambda: self._open_recording(note)))

        self.qml = QQmlApplicationEngine()
        ctx = self.qml.rootContext()
        ctx.setContextProperty("engine", self.engine)
        ctx.setContextProperty("hub", self.hub)
        ctx.setContextProperty("notes", self.notes)
        ctx.setContextProperty("devices", self.devices)
        ctx.setContextProperty("capture", self.capture)
        ctx.setContextProperty("cards", self.cards)
        self.qml.addImportPath(str(UI))
        for name in ("Cards.qml", "Pill.qml", "Hub.qml"):
            self.qml.load(QUrl.fromLocalFile(str(UI / name)))
        if len(self.qml.rootObjects()) != 3:
            raise SystemExit("The interface failed to load")
        self.card, self.pill, self.window = self.qml.rootObjects()
        self.pill.regionChanged.connect(self._region)
        self.engine.raisePill.connect(self._place)
        self.qt.primaryScreenChanged.connect(self._place)
        for screen in self.qt.screens():
            screen.availableGeometryChanged.connect(self._place)
        self._place()
        self.pill.show()
        for w in (self.pill, self.card):
            self.engine.desktop.overlay(int(w.winId()))
        self._clickable = False
        self._region()
        if not LINUX:  # no click-through regions there: let the mouse in only while it is over the pill
            self.engine.desktop.click_through(int(self.card.winId()), False)
            self._mouse = QTimer(interval=40)
            self._mouse.timeout.connect(self._follow_mouse)
            self._mouse.start()

        self._tray()
        self.hub.windowWanted.connect(self.show)
        self._sweep.timeout.connect(self.hub.lookAtTheme)
        self._glance = QTimer(self, interval=600)  # is the mark of a coding agent in view? Then the resting pill isn't needed
        self._glance.timeout.connect(self._look)
        self._glance.start()
        self.open()
        threading.Thread(target=self._bring_cli, daemon=True).start()
        self.hub.checkServer()
        self.hub.lookAtTheme()
        self.hub.poll.start()
        if not hidden or not self.config["setup_done"]:
            self.show()

    @staticmethod
    def _bring_cli() -> None:
        """This app brings the `sotto` command along. Say where it is, so that a CLI that was installed by itself finds it, and bring the files in people's agents up to date."""
        try:
            places.write(DATA_DIR / "app.json", json.dumps({"start": command(), "version": __version__}).encode(), 0o600)
            connect.refresh()
        except OSError:
            pass

    def configure(self, values: dict) -> None:
        self.hub.configure(values)

    def changed(self) -> None:
        self.hub.dataChanged.emit()

    def models_changed(self) -> None:
        self.hub.modelsChanged.emit()
        self.hub.checkServer()

    def _look(self) -> None:
        if self.engine.state != "idle":
            return
        window = (self.engine.desktop.focused() or {}) if self.config["idle_pill"] and project.live() else {}
        self.engine.set_mark_in_view(bool(window.get("terminal")) and project.agent_in_front(window.get("pid", 0)))

    def _place(self, *_) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or self.qt.primaryScreen()
        a = screen.availableGeometry()
        if a == screen.geometry():
            a.setBottom(a.bottom() - getattr(self.engine.desktop, "hidden_panel", 0))
        w, h = self.pill.width(), self.pill.height()
        self.pill.setGeometry(QRect(a.x() + (a.width() - w) // 2, a.y() + a.height() - h, w, h))
        self.pill.raise_()
        self.card.setProperty("centre", a.x() + a.width() // 2)
        self._bottom = a.y() + a.height()
        self._stack()
        self.card.raise_()  # without a compositor, the see-through part of the pill's window is black and would cover it

    def _stack(self) -> None:
        """An agent's card stands on top of whatever the pill has to say, or of its menu."""
        above = self.pill.property("hotAbove")
        if self.choices and self.choices.isVisible():
            self._place_card()
        self.card.setProperty("base", self._bottom - max(64, round(self.pill.height() - above.y()) + 10 if above.height() > 0 else 0))

    def _follow_mouse(self) -> None:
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
        for label, fn in (("Open Sotto", self.show), ("Start or stop dictating", self.engine.toggle),
                          ("Start or stop a long recording", self.notes.toggle), ("Take notes of a window", lambda: QTimer.singleShot(250, self.capture.choose)),
                          ("Paste my last dictation" + (f"\t{self.engine.lastLabel}" if self.engine.lastLabel and self.config["paste_key"] else ""), lambda: QTimer.singleShot(300, self.engine.pasteLast)), ("Type it out, key by key", lambda: QTimer.singleShot(300, self.engine.typeLast)), (None, None), ("Quit", self.qt.quit)):
            if label is None:
                self.menu.addSeparator()
            else:
                a = QAction(label, self.menu)
                a.triggered.connect(lambda _=False, fn=fn: fn())
                self.menu.addAction(a)
        self.tray.setContextMenu(self.menu)
        self.tray.setToolTip("Sotto")
        self.tray.activated.connect(lambda why: self.show() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    def _saved(self, note: int, length: str, words: str) -> None:
        self.engine.offer(f"Saved to Recordings, {length}", "Paste it", lambda: self.engine.paste_text(words))

    def _captured(self, note: int, length: str) -> None:
        self.engine.offer(f"Saved to Recordings, {length}", "Open", lambda: self._open_recording(note))

    def _show_card(self) -> None:
        """The capture card, just above the pill. It takes the keyboard: Enter starts, Escape closes."""
        if not self.choices:
            self.qml.load(QUrl.fromLocalFile(str(UI / "CaptureCard.qml")))
            self.choices = self.qml.rootObjects()[-1]
            self.choices.heightChanged.connect(self._place_card)
        self._place_card()
        self.choices.show()
        self.choices.raise_()
        self.choices.requestActivate()
        if hasattr(self.engine.desktop, "to_front"):
            self.engine.desktop.to_front(int(self.choices.winId()))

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
        return [real(self.pill, p) for p in parts] + [real(w) for w in (self.card, self.choices) if w and w.isVisible()]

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

    def _place_card(self) -> None:
        """On top of the pill, of what the pill has to say, and of an agent's card."""
        pill, above, base = self.pill.geometry(), self.pill.property("hotAbove"), self._bottom - 64
        if above.height() > 0:
            base = min(base, pill.y() + round(above.y()) - 10)
        if self.card.isVisible():
            base = min(base, self.card.y() - 10)
        self.choices.setPosition(pill.x() + (pill.width() - self.choices.width()) // 2, base - self.choices.height())

    def _open_recording(self, note: int) -> None:
        self.show()
        self.hub.openRecording.emit(note)

    def show(self) -> None:
        self.hub.dataChanged.emit()
        self.window.show()
        self.window.raise_()
        self.window.requestActivate()
        self.hub.lookAtTheme()

    def run(self) -> int:
        code = super().run()
        self.tray.hide()
        # Tear the interface down before the objects it is bound to.
        del self.qml
        return code
