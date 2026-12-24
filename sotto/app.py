"""The desktop app: tray icon, floating pill, main window, and the `sotto <command>` socket."""
from __future__ import annotations

import getpass
import json
import os
import signal
import threading
import time
import wave
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Property, QObject, QRect, QRectF, QStandardPaths, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QCursor, QDesktopServices, QFont, QFontDatabase, QGuiApplication, QIcon, QPainter, QPixmap, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon

from . import __version__, locallm, localstt, playing, project, providers, sheet, sounds, text
from .capture import Capture
from .client import Client, ServerError
from .config import DATA_DIR, Config
from .desktop import HOTKEYS, ask_permission
from .desktop import permission as permission_needed
from .engine import Engine
from .learn import study
from .notes import Notes
from .outline import real
from .store import Store
from .system import LINUX, MAC, desktop_entry, first_name, microphones, prefers_dark, start_at_login, starts_at_login

UI = Path(__file__).parent / "ui"
SOCKET = f"sotto-{getpass.getuser()}{os.environ.get('DISPLAY', '')}"  # one instance per display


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
    configChanged = Signal()
    statusChanged = Signal()
    modelsChanged = Signal()
    toast = Signal(str)
    themeChanged = Signal()
    _scheme = Signal(bool)
    openPage = Signal(str)
    openRecording = Signal(int)
    _status = Signal(dict)
    _found = Signal(dict)
    _listed = Signal(str, list, str)
    _progress = Signal(str, float, str)
    _finished = Signal(str, str)
    _tried = Signal(dict)
    _studied = Signal(list)
    _retried = Signal(int, str, str, str)
    answered = Signal(object, str)

    def __init__(self, config: Config, store: Store, client: Client, engine: Engine, notes: Notes):
        super().__init__()
        self.config, self.store, self.client, self.engine, self.notes = config, store, client, engine, notes
        self._query = ""
        self._dark = prefers_dark() if config["theme"] == "system" else False
        self._scheme.connect(self._set_scheme)
        self._server = {"ok": True, "message": "", "llm": True, "clean": ""}
        self._local: dict = {}
        self._lists: dict = {"stt": [], "llm": [], "stt_error": "", "llm_error": ""}
        self._jobs: dict[str, dict] = {}  # downloads in progress: {name: {"progress", "stage", "error"}}
        self._stop: set[str] = set()
        self._trial: dict = {}
        self._status.connect(self._set_status)
        self._found.connect(self._set_found)
        self._listed.connect(self._set_listed)
        self._progress.connect(self._set_progress)
        self._finished.connect(self._set_finished)
        self._tried.connect(self._set_tried)
        self._studied.connect(self._set_studied)
        self._retried.connect(self._set_retried)
        self._retrying: set[int] = set()
        engine.delivered.connect(self.dataChanged)
        notes.dataChanged.connect(self.dataChanged)
        self.poll = QTimer(self, interval=30000)
        self.poll.timeout.connect(self.checkServer)
        self._sweep = QTimer(self, interval=3600_000)
        self._sweep.timeout.connect(self.prune)
        self._sweep.start()
        self.prune()

    def _run(self, fn) -> None:
        threading.Thread(target=fn, daemon=True).start()

    # --- history ------------------------------------------------------------------------------------------
    def _greeting(self) -> str:
        h = datetime.now().hour
        name = self.config["name"] or first_name()
        return f"Good {'morning' if 4 < h < 12 else 'afternoon' if 11 < h < 18 else 'evening'}" + (f", {name}" if name else "")

    greeting = Property(str, _greeting, notify=dataChanged)
    history = Property(list, lambda s: s.store.history(s._query), notify=dataChanged)
    stats = Property(dict, lambda s: s.store.stats(), notify=dataChanged)
    words = Property(list, lambda s: s.store.words(), notify=dataChanged)
    snippets = Property(list, lambda s: s.store.snippets(), notify=dataChanged)
    recordings = Property(list, lambda s: s.store.notes(), notify=dataChanged)

    @Slot(str)
    def search(self, q: str) -> None:
        self._query = q
        self.dataChanged.emit()

    @Slot(str)
    def copy(self, value: str) -> None:
        QGuiApplication.clipboard().setText(value)
        self.toast.emit("Copied")

    @Slot(int)
    def deleteEntry(self, id_: int) -> None:
        self.store.delete_history(id_)
        self.prune()

    @Slot(int)
    def retryEntry(self, id_: int) -> None:
        """Transcribe a dictation that failed earlier, from the sound that was kept."""
        row, personal = self.store.entry(id_), self.store.personal()
        if not row or not row["audio"] or id_ in self._retrying:
            return
        self._retrying.add(id_)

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

    def _set_retried(self, id_: int, raw: str, out: str, error: str) -> None:
        self._retrying.discard(id_)
        row = self.store.entry(id_)
        if error or not row:
            return self.toast.emit(error)
        Path(row["audio"]).unlink(missing_ok=True)
        if out:
            self.store.recovered(id_, raw, out)
            self.copy(out)
        else:
            self.store.delete_history(id_)
            self.toast.emit("There was no speech in it")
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

    sessions = Property(list, lambda s: s.store.sessions(), notify=dataChanged)
    sounds = Property(list, lambda s: [{"value": k, "label": v} for k, v in sounds.CHOICES.items()], constant=True)

    @Slot(str)
    def hear(self, style: str) -> None:
        sounds.play("start", style)
        QTimer.singleShot(900, lambda: sounds.play("stop", style))

    @Slot(float)
    def copySession(self, id_: float) -> None:
        if s := next((s for s in self.store.sessions() if s["id"] == id_), None):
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
        gone = self.store.prune(int(self.config["keep_days"]), skip=self.notes.current if self.notes.active else 0)
        self.notes.forget_audio(gone)
        kept = self.store.kept_audio()  # sound whose history entry was deleted
        for f in (DATA_DIR / "untranscribed").glob("*.wav"):
            if str(f) not in kept:
                f.unlink(missing_ok=True)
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

    # --- recordings ---------------------------------------------------------------------------------------
    @Slot(int, result=list)
    def parts(self, note: int) -> list:
        shown = [{**s, "picture": QUrl.fromLocalFile(s["picture"]).toString()} for s in self.store.slides(note)]
        return sorted([*shown, *({**p, "picture": ""} for p in self.store.parts(note))], key=lambda p: p["start"])

    @Slot(int, result=dict)
    def sheet(self, note: int) -> dict:
        """The written notes as a page: summary, lists, and topics with their slides."""
        info = self.store.note(note)
        page = sheet.page(info["written"] if info else "", self.store.slides(note))
        for t in page["topics"]:
            t["slides"] = [{"at": s["at"], "picture": QUrl.fromLocalFile(s["picture"]).toString()} for s in t["slides"]]
        return page

    @Slot(str, str, result=str)
    def laidOut(self, markdown: str, line: str) -> str:
        """Written notes with room to breathe, for showing in the window. Qt's own Markdown has no space between blocks."""
        doc, plain, serif = QTextDocument(), QFont("Figtree"), QFont("EB Garamond", weight=QFont.Weight.Medium)
        plain.setPixelSize(16)
        serif.setPixelSize(24)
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
        """The system may have switched between light and dark."""
        def work():
            self._scheme.emit(prefers_dark())
        if self.config["theme"] == "system":
            work() if not LINUX else self._run(work)

    def _set_scheme(self, dark: bool) -> None:
        self._dark = dark
        self.themeChanged.emit()

    hotkeys = Property(list, lambda s: [{"value": k, "label": v} for k, v in HOTKEYS.items()], constant=True)
    version = Property(str, lambda s: __version__, constant=True)

    @Slot(result=list)
    def microphones(self) -> list:
        return microphones()

    @Slot(str, "QVariant")
    def set(self, key: str, value) -> None:
        if key == "autostart":
            start_at_login(bool(value))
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

    cleanupModels = Property(list, lambda s: [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "installed": locallm.installed(k)}
                                              for k, m in locallm.MODELS.items()] if locallm.available() else [], notify=modelsChanged)

    notesModels = Property(list, lambda s: [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "installed": locallm.installed(k)}
                                            for k, m in locallm.NOTES_MODELS.items()] if locallm.available() else [], notify=modelsChanged)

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

    @Slot(str)
    def cancelDownload(self, name: str) -> None:
        self._stop.add(name)

    @Slot(str)
    def removeModel(self, name: str) -> None:
        if name in locallm.MODELS or name in locallm.NOTES_MODELS:
            (self.client.local_llm if name in locallm.MODELS else self.client.local_big).stop()
            locallm.remove(name)
        else:
            localstt.remove(name)
        self.modelsChanged.emit()
        self.checkServer()
        self.notes.changed.emit()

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
        self._jobs = jobs
        self.modelsChanged.emit()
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
        self.qt.setApplicationDisplayName("Sotto")
        self.qt.setDesktopFileName("sotto")
        self.qt.setQuitOnLastWindowClosed(False)
        self.qt.setWindowIcon(QIcon(draw_icon(256)))
        for f in (UI / "fonts").glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))

        self.config = Config()
        if self.config["stt_local"] not in localstt.available() or not (self.config["setup_done"] or localstt.installed(self.config["stt_local"])):
            self.config.data["stt_local"] = localstt.recommended()
        self.store = Store()
        self.client = Client(self.config)
        self.engine = Engine(self.config, self.store, self.client)
        self.notes = Notes(self.config, self.store, self.client)
        self.engine.longRecording.connect(self.notes.toggle)
        self.notes.desktop = self.engine.desktop
        self.notes.failed.connect(self.engine.tell)
        self.notes.stopped.connect(lambda: self.engine.busy(True))
        self._slow = QTimer(interval=30_000, singleShot=True)  # the speech server is away or there's a lot to do: don't keep the pill waiting
        self._slow.timeout.connect(lambda: self.engine.busy(False))
        self.notes.stopped.connect(self._slow.start)
        self.notes.finished.connect(self._recorded)
        self.hub = Hub(self.config, self.store, self.client, self.engine, self.notes)
        self.hub.configChanged.connect(self.notes.changed)
        self.capture = Capture(self.notes, self.engine)
        self.hub.configChanged.connect(self.capture.apply_config)
        self.capture.needModel.connect(lambda: self.hub.downloadModel(locallm.NOTES))
        self.hub.modelsChanged.connect(self._write_waiting)
        self.capture.opened.connect(self._show_card)
        self.capture.closed.connect(lambda: self.card and self.card.hide())
        self.capture.picking_starts.connect(self._make_way)
        self.capture.picking_ended.connect(self._picked)
        self.capture.changed.connect(self._place_bar)
        self.capture.ours = self._ours
        self.card = self.bar = None  # loaded when they're first needed
        self.notes.written.connect(lambda note: self.engine.offer("Your notes are ready", "Open", lambda: self._open_recording(note)))

        self.qml = QQmlApplicationEngine()
        ctx = self.qml.rootContext()
        ctx.setContextProperty("engine", self.engine)
        ctx.setContextProperty("hub", self.hub)
        ctx.setContextProperty("notes", self.notes)
        ctx.setContextProperty("capture", self.capture)
        self.qml.addImportPath(str(UI))
        for name in ("Pill.qml", "Hub.qml"):
            self.qml.load(QUrl.fromLocalFile(str(UI / name)))
        if len(self.qml.rootObjects()) != 2:
            raise SystemExit("The interface failed to load")
        self.pill, self.window = self.qml.rootObjects()
        self.pill.regionChanged.connect(self._region)
        self.engine.raisePill.connect(self._place)
        self.qt.primaryScreenChanged.connect(self._place)
        for s in self.qt.screens():
            s.availableGeometryChanged.connect(self._place)
        self._place()
        self.pill.show()
        self.engine.desktop.overlay(int(self.pill.winId()))
        self._clickable = False
        self._region()
        if not LINUX:  # no click-through regions there: let the mouse in only while it is over the pill
            self._mouse = QTimer(interval=40)
            self._mouse.timeout.connect(self._follow_mouse)
            self._mouse.start()

        self._tray()
        self._asking: dict[int, QLocalSocket] = {}
        self._released = 0.0
        self.hub.answered.connect(self._answer)
        self._listen()
        self.hub.checkServer()
        self.hub.poll.start()
        if not hidden or not self.config["setup_done"]:
            self.show()
        # Let Python see Ctrl+C / SIGTERM while Qt's loop is running.
        signal.signal(signal.SIGINT, lambda *_: self.qt.quit())
        signal.signal(signal.SIGTERM, lambda *_: self.qt.quit())
        self._beat = QTimer(interval=400)
        self._beat.timeout.connect(lambda: None)
        self._beat.start()

    def _place(self, *_) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or self.qt.primaryScreen()
        a = screen.availableGeometry()
        w, h = self.pill.width(), self.pill.height()
        self.pill.setGeometry(QRect(a.x() + (a.width() - w) // 2, a.y() + a.height() - h, w, h))
        self.pill.raise_()

    def _follow_mouse(self) -> None:
        r, at = self.pill.property("hot"), QCursor.pos() - self.pill.position()
        inside = r.contains(at.x(), at.y())
        if inside != self._clickable:
            self._clickable = inside
            self.engine.desktop.click_through(int(self.pill.winId()), not inside)

    def _region(self) -> None:
        if not LINUX:
            return
        r = self.pill.property("hot")
        k = self.pill.devicePixelRatio()
        self.engine.desktop.click_region(int(self.pill.winId()), [tuple(round(v * k) for v in (r.x(), r.y(), r.width(), r.height()))])

    def _tray(self) -> None:
        icon = QIcon(draw_icon(64, "#000000", None) if MAC else draw_icon(64))
        icon.setIsMask(MAC)  # macOS recolours it to suit the menu bar
        self.tray = QSystemTrayIcon(icon, self.qt)
        self.menu = QMenu()
        for label, fn in (("Open Sotto", self.show), ("Start or stop dictating", self.engine.toggle),
                          ("Start or stop a long recording", self.notes.toggle), ("Take notes of a window", lambda: QTimer.singleShot(250, self.capture.choose)),
                          ("Paste my last dictation", lambda: QTimer.singleShot(300, self.engine.pasteLast)), (None, None), ("Quit", self.qt.quit)):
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

    def _listen(self) -> None:
        QLocalServer.removeServer(SOCKET)
        self.sock = QLocalServer()
        self.sock.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.sock.listen(SOCKET)
        self.sock.newConnection.connect(self._command)

    def _command(self) -> None:
        c = self.sock.nextPendingConnection()
        c.waitForReadyRead(300)
        cmd = bytes(c.readAll().data()).decode().strip()
        if cmd.startswith("json\t"):
            return self._request(c, cmd[5:])
        if cmd.startswith(("press", "release")):
            c.disconnectFromServer()
            return self._bound_key(*cmd.split(" "))
        if cmd.startswith("transcribe\t"):
            return self._transcribe(c, cmd.split("\t", 1)[1])
        fn = {"show": self.show, "toggle": self.engine.toggle, "cancel": self.engine.cancel, "record": self.notes.toggle, "paste": self.engine.pasteLast, "quit": self.qt.quit}.get(cmd)
        c.disconnectFromServer()
        if fn:
            fn()

    def _bound_key(self, what: str, at: str = "") -> None:
        """`sotto press` and `sotto release`, run by a desktop's key bindings. Each is a program of its own, so after a quick tap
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
        """`sotto transcribe file.wav`: the same models, dictionary and clean-up for other programs."""
        key, personal = id(c), self.store.personal()
        self._asking[key] = c
        c.disconnected.connect(lambda: self._asking.pop(key, None))

        def work():
            try:
                with wave.open(path) as f:
                    if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (16000, 1, 2):
                        raise ValueError
                    pcm = f.readframes(f.getnframes())
                self.client.check(warm=True)
                raw = self.client.transcribe(pcm)
                out = self.client.clean(raw, "prompts", self.config["styles"]["prompts"], personal)[0] if raw else ""
                answer = {"text": text.expand_snippets(out, snippets), "raw": raw}
            except ServerError as e:
                answer = {"error": str(e)}
            except (OSError, EOFError, ValueError, wave.Error):
                answer = {"error": "Needs a 16 kHz mono 16-bit WAV file"}
            self.hub.answered.emit(key, json.dumps(answer))
        snippets = self.store.snippets()
        threading.Thread(target=work, daemon=True).start()

    def _recorded(self, note: int, length: str) -> None:
        """A long recording has ended and is transcribed."""
        self._slow.stop()
        self.engine.busy(False)
        if not length:
            return self.engine.tell("There was nothing to hear" if note == self.capture.last else "Didn't catch that")
        if note == self.capture.last:
            return self.engine.tell(f"Saved, {length}. Writing your notes") if note in self.notes.writing else \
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
        if not self.card:
            self.qml.load(QUrl.fromLocalFile(str(UI / "CaptureCard.qml")))
            self.card = self.qml.rootObjects()[-1]
            self.card.heightChanged.connect(self._place_card)
        self._place_card()
        self.card.show()
        self.card.raise_()
        self.card.requestActivate()
        if hasattr(self.engine.desktop, "to_front"):
            self.engine.desktop.to_front(int(self.card.winId()))

    def _make_way(self) -> None:
        """Pick mode starts: our own window is most likely lying on top of the one that's wanted."""
        self._was_open = self.window.isVisible()
        self.window.hide()

    def _picked(self, something: bool) -> None:
        if self.bar:
            self.bar.hide()
        if self._was_open and not something:
            self.show()

    def _ours(self) -> list[QRect]:
        """Where the pill and the capture card cover the screen."""
        parts = [r.toAlignedRect() for r in (self.pill.property("hot"), self.pill.property("hotAbove")) if r and r.width() > 1]
        return [real(self.pill, p) for p in parts] + ([real(self.card)] if self.card and self.card.isVisible() else [])

    def _place_bar(self) -> None:
        """The three choices, at the bottom of the screen the pointer is on."""
        if not self.capture.picker.is_open:
            return self.bar.hide() if self.bar else None
        if not self.bar:
            self.qml.load(QUrl.fromLocalFile(str(UI / "PickBar.qml")))
            self.bar = self.qml.rootObjects()[-1]
        if not self.bar.isVisible():
            a = (QGuiApplication.screenAt(QCursor.pos()) or self.qt.primaryScreen()).availableGeometry()
            self.bar.setPosition(a.x() + (a.width() - self.bar.width()) // 2, a.y() + a.height() - self.bar.height() - 64)
            self.bar.show()
            self.engine.desktop.overlay(int(self.bar.winId()))
            if not LINUX:
                self.engine.desktop.click_through(int(self.bar.winId()), False)
            self.bar.raise_()

    def _place_card(self) -> None:
        pill = self.pill.geometry()
        self.card.setPosition(pill.x() + (pill.width() - self.card.width()) // 2, pill.y() + pill.height() - 62 - self.card.height())

    def _open_recording(self, note: int) -> None:
        self.show()
        self.hub.openRecording.emit(note)

    def _request(self, c: QLocalSocket, body: str) -> None:
        """What `sotto listen` and agents ask for. Only programs run by the same user can reach this socket."""
        key = id(c)
        self._asking[key] = c
        c.disconnected.connect(lambda: self._asking.pop(key, None))

        def reply(answer: dict) -> None:
            self.hub.answered.emit(key, json.dumps(answer, ensure_ascii=False) + "\n")
        try:
            q = json.loads(body)
            what, engine = q.get("do"), self.engine
            if what in ("listen", "ask_by_voice"):
                question = str(q.get("question", ""))[:300]
                if not engine.listen("prompts", str(q.get("folder", "")), reply, question):
                    reply({"error": "The microphone is already in use"})
            elif what == "record":
                notes, to = self.notes, str(q.get("to", ""))
                if q.get("stop"):
                    was = notes.active
                    notes.stop()
                    return reply({"text": "Stopped"} if was else {"error": "Nothing is being recorded"})
                if notes.active and (to or q.get("slides")):
                    to and notes.save_to(notes.current, to)
                elif notes.active:
                    return reply({"error": "Already recording. Add --to to give it a file, or --stop to end it"})
                else:
                    notes.start(to, str(q.get("kind", "")))
                if q.get("slides") and notes.active and not notes.watch_named(str(q["slides"])):
                    return reply({"error": f"Recording, but there's no window called \"{q['slides']}\" to read slides from"})
                info = self.store.note(notes.current) if notes.active else None
                reply({"text": f"Recording to {info['file']}" if info["file"] else "Recording"} if info else {"error": "Can't open the microphone"})
            elif what == "capture":
                reply(self._capture(q))
            elif what in ("stop", "cancel"):
                engine.stop() if what == "stop" else engine.cancel(silent=True)
                reply({"text": ""})
            elif what == "search_dictations":
                rows = self.store.history(str(q.get("query", "")), min(200, int(q.get("limit", 20))))
                reply({"dictations": [{"when": f"{h['day']}, {h['time']}", "app": h["app"], "text": h["text"]} for h in rows if h["text"]]})
            elif what in ("recap", "recall_session"):
                where = Path(str(q.get("folder", ""))).resolve()
                found = self.store.sessions(str(project._top(where) or where))
                back = max(1, int(q.get("back", 1)))
                reply({"text": self.store.recap(found[back - 1])} if len(found) >= back else {"error": "Nothing has been dictated in this project yet"})
            elif what == "list_recordings":
                reply({"recordings": [{"id": n["id"], "title": n["name"], "when": n["when"], "length": n["length"]} for n in self.store.notes()]})
            elif what == "read_recording":
                found = self.store.has_note(int(q["id"]))
                reply({"text": self.notes.as_text(int(q["id"]), markdown=True)} if found else {"error": "There is no recording with that id"})
            elif what == "add_words":
                words = [str(w).strip() for w in q.get("words", []) if 1 < len(str(w).strip()) <= 60][:100]
                for w in words:
                    self.store.add_word(w)
                self.hub.dataChanged.emit()
                reply({"text": f"Added {len(words)} words"})
            else:
                reply({"error": "Sotto doesn't know that request"})
        except (ValueError, KeyError, TypeError):
            reply({"error": "That request wasn't understood"})

    def _capture(self, q: dict) -> dict:
        """`sotto capture`: with a window named, it starts at once."""
        capture, name, kind = self.capture, str(q.get("window", "")).lower(), str(q.get("kind", ""))
        if q.get("stop") or capture.running and not name:
            was = capture.running
            self.notes.stop() if was else None
            return {"text": "Stopped"} if was else {"error": "Nothing is being captured"}
        if self.notes.active:
            return {"error": "Already recording. Stop it first"}
        if not capture.sees and name:
            return {"error": "On Wayland, Sotto can't see other windows. Leave the name out to take notes of the sound"}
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

    def run(self) -> int:
        code = self.qt.exec()
        self.capture.shutdown()
        self.notes.shutdown()
        self.engine.shutdown()
        self.client.local.stop()
        self.client.local_llm.stop()
        self.client.local_big.stop()
        self.tray.hide()
        # Tear the interface down before the objects it is bound to.
        del self.qml
        return code


def ask(cmd: str, seconds: int = 90) -> dict | None:
    """Send a command that has an answer. None when Sotto isn't running."""
    s = QLocalSocket()
    s.connectToServer(SOCKET)
    if not s.waitForConnected(300):
        return None
    s.write(cmd.encode())
    s.waitForBytesWritten(300)
    got = b""
    while s.waitForReadyRead(seconds * 1000):
        got += bytes(s.readAll().data())
        if got.endswith(b"}"):
            break
    try:
        return json.loads(got)
    except ValueError:
        return {"error": "Sotto didn't answer"}


def send(cmd: str) -> bool:
    s = QLocalSocket()
    s.connectToServer(SOCKET)
    if not s.waitForConnected(300):
        return False
    s.write(cmd.encode())
    s.waitForBytesWritten(300)
    s.waitForDisconnected(500)
    return True
