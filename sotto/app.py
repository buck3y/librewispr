"""The desktop app: tray icon, floating pill, main window, and the `sotto <command>` socket."""
from __future__ import annotations

import getpass
import json
import os
import pwd
import signal
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Property, QObject, QPointF, QRectF, QRect, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QColor, QCursor, QFontDatabase, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import text
from .client import Client
from .config import CONFIG_DIR, DATA_DIR, Config
from .engine import Engine
from .store import Store
from .x11 import HOTKEYS

UI = Path(__file__).parent / "ui"
SOCKET = f"sotto-{getpass.getuser()}{os.environ.get('DISPLAY', '')}"  # one instance per display
AUTOSTART = CONFIG_DIR.parent / "autostart" / "sotto.desktop"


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
    _status = Signal(dict)
    _models = Signal(list)

    def __init__(self, config: Config, store: Store, client: Client, engine: Engine):
        super().__init__()
        self.config, self.store, self.client, self.engine = config, store, client, engine
        self._query = ""
        self._server = {"ok": True, "message": "", "llm": True}
        self._model_ids: list[str] = []
        self._status.connect(self._set_status)
        self._models.connect(self._set_models)
        engine.delivered.connect(self.dataChanged)
        self.poll = QTimer(self, interval=20000)
        self.poll.timeout.connect(self.checkServer)

    def _greeting(self) -> str:
        h = datetime.now().hour
        name = self.config["name"] or pwd.getpwnam(getpass.getuser()).pw_gecos.split(",")[0].split(" ")[0] or getpass.getuser()
        return f"Good {'morning' if 4 < h < 12 else 'afternoon' if 11 < h < 18 else 'evening'}, {name[:1].upper()}{name[1:]}"

    greeting = Property(str, _greeting, notify=dataChanged)
    history = Property(list, lambda s: s.store.history(s._query), notify=dataChanged)
    stats = Property(dict, lambda s: s.store.stats(), notify=dataChanged)
    words = Property(list, lambda s: s.store.words(), notify=dataChanged)
    snippets = Property(list, lambda s: s.store.snippets(), notify=dataChanged)
    settings = Property(dict, lambda s: {**s.config.data, "api_key": "", "has_key": bool(s.config["api_key"]),
                                         "autostart": AUTOSTART.exists()}, notify=configChanged)
    server = Property(dict, lambda s: s._server, notify=statusChanged)
    models = Property(list, lambda s: s._model_ids, notify=modelsChanged)
    hotkeys = Property(list, lambda s: [{"value": k, "label": v} for k, v in HOTKEYS.items()], constant=True)

    @Slot(result=list)
    def microphones(self) -> list:
        out = [{"value": "", "label": "System default"}]
        try:
            r = subprocess.run(["pactl", "-f", "json", "list", "sources"], capture_output=True, text=True, timeout=3)
            out += [{"value": s["name"], "label": s.get("description") or s["name"]}
                    for s in json.loads(r.stdout) if not s["name"].endswith(".monitor")]
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        return out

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
        self.dataChanged.emit()

    @Slot()
    def clearHistory(self) -> None:
        self.store.delete_history()
        self.dataChanged.emit()
        self.toast.emit("History deleted")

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

    @Slot(str, "QVariant")
    def set(self, key: str, value) -> None:
        if key == "autostart":
            if value:
                write_desktop_file(AUTOSTART, "run --hidden")
            else:
                AUTOSTART.unlink(missing_ok=True)
        else:
            self.config.set(key, value)
            self.engine.apply_config()
        self.configChanged.emit()
        if key in ("server_url", "api_key", "llm_model", "llm_guard"):
            self.checkServer()

    @Slot(str, str)
    def setStyle(self, category: str, style: str) -> None:
        self.config.set("styles", {**self.config["styles"], category: style})
        self.configChanged.emit()

    @Slot()
    def checkServer(self) -> None:
        threading.Thread(target=lambda: self._status.emit(self.client.check()), daemon=True).start()

    @Slot()
    def loadModels(self) -> None:
        def work():
            try:
                self._models.emit(self.client.models())
            except Exception:
                self._models.emit([])
        threading.Thread(target=work, daemon=True).start()

    def _set_status(self, s: dict) -> None:
        if s != self._server:
            self._server = s
            self.statusChanged.emit()

    def _set_models(self, m: list) -> None:
        self._model_ids = m
        self.modelsChanged.emit()


def write_desktop_file(path: Path, args: str) -> None:
    exe = Path(sys.prefix) / "bin" / "sotto"
    icon = DATA_DIR.parent / "icons/hicolor/256x256/apps/sotto.png"
    if not icon.exists() and QGuiApplication.instance():
        icon.parent.mkdir(parents=True, exist_ok=True)
        draw_icon(256).save(str(icon))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[Desktop Entry]\nType=Application\nName=Sotto\nComment=Talk instead of typing\nExec=\"{exe}\" {args}\n"
                    f"Icon={icon}\nCategories=Utility;AudioVideo;\nStartupWMClass=sotto\nTerminal=false\n")


class App:
    def __init__(self, argv: list[str], hidden: bool = False):
        QQuickStyle.setStyle("Basic")
        self.qt = QApplication(argv)
        self.qt.setApplicationName("sotto")
        self.qt.setApplicationDisplayName("Sotto")
        self.qt.setDesktopFileName("sotto")
        self.qt.setQuitOnLastWindowClosed(False)
        self.qt.setWindowIcon(QIcon(draw_icon(256)))
        for f in (UI / "fonts").glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))

        self.config = Config()
        self.store = Store()
        self.client = Client(self.config)
        self.engine = Engine(self.config, self.store, self.client)
        self.hub = Hub(self.config, self.store, self.client, self.engine)

        self.qml = QQmlApplicationEngine()
        ctx = self.qml.rootContext()
        ctx.setContextProperty("engine", self.engine)
        ctx.setContextProperty("hub", self.hub)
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
        self._region()

        self._tray()
        self._listen()
        self.hub.checkServer()
        self.hub.poll.start()
        if not hidden:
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

    def _region(self) -> None:
        r = self.pill.property("hot")
        k = self.pill.devicePixelRatio()
        self.engine.desktop.click_region(int(self.pill.winId()), [tuple(round(v * k) for v in (r.x(), r.y(), r.width(), r.height()))])

    def _tray(self) -> None:
        self.tray = QSystemTrayIcon(QIcon(draw_icon(64, "#FDFCF0", None)), self.qt)
        self.menu = QMenu()
        for label, fn in (("Open Sotto", self.show), ("Start or stop dictating", self.engine.toggle), (None, None), ("Quit", self.qt.quit)):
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
        fn = {"show": self.show, "toggle": self.engine.toggle, "cancel": self.engine.cancel, "quit": self.qt.quit}.get(cmd)
        c.disconnectFromServer()
        if fn:
            fn()

    def show(self) -> None:
        self.hub.dataChanged.emit()
        self.window.show()
        self.window.raise_()
        self.window.requestActivate()

    def run(self) -> int:
        code = self.qt.exec()
        self.engine.shutdown()
        self.tray.hide()
        # Tear the interface down before the objects it is bound to.
        del self.qml
        return code


def send(cmd: str) -> bool:
    s = QLocalSocket()
    s.connectToServer(SOCKET)
    if not s.waitForConnected(300):
        return False
    s.write(cmd.encode())
    s.waitForBytesWritten(300)
    s.waitForDisconnected(500)
    return True
