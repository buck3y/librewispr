"""The system's own notifications, for when an agent needs the user and there is no window to say so."""
from __future__ import annotations

import html
import queue
import subprocess
import threading

from PySide6.QtCore import QObject, Signal

from .system import LINUX, MAC


class Notifier(QObject):
    shown = Signal(object, bool)  # which one, and whether all of what it's about can be read on it

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._jobs: queue.Queue = queue.Queue()
        self._ids: dict[object, int] = {}  # ours -> the system's
        threading.Thread(target=self._work, name="sotto-notify", daemon=True).start()

    def show(self, key: object, title: str, body: str, whole: bool) -> None:
        self._jobs.put((self._show, key, title, body, whole))

    def close(self, key: object) -> None:
        self._jobs.put((self._close, key))

    def _work(self) -> None:
        while True:
            do, *args = self._jobs.get()
            try:
                do(*args)
            except Exception:  # no notifications here. The mark shows it as well
                self._bus = None

    # --- Linux: https://specifications.freedesktop.org/notification-spec ---------------------------------------
    _bus = None

    def _call(self, method: str, signature: str = "", body: tuple = ()) -> tuple:
        from jeepney import DBusAddress, MessageType, new_method_call
        from jeepney.io.blocking import open_dbus_connection
        self._bus = self._bus or open_dbus_connection()
        to = DBusAddress("/org/freedesktop/Notifications", bus_name="org.freedesktop.Notifications", interface="org.freedesktop.Notifications")
        got = self._bus.send_and_get_reply(new_method_call(to, method, signature, body), timeout=3)
        if got.header.message_type == MessageType.error:
            raise OSError(got.body)
        return got.body

    def _show(self, key: object, title: str, body: str, whole: bool) -> None:
        if LINUX:
            markup = "body-markup" in self._call("GetCapabilities")[0]  # there, "<b>" would vanish from a command
            hints = {"urgency": ("y", 1), "desktop-entry": ("s", "sotto")}
            self._ids[key] = self._call("Notify", "susssasa{sv}i", ("Sotto", self._ids.get(key, 0), "sotto", title, html.escape(body, quote=False) if markup else body, [], hints, 0))[0]
            self.shown.emit(key, whole)
        elif MAC:  # as arguments, so that nothing in them can turn into a script
            r = subprocess.run(["osascript", "-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run", "--", title, body], capture_output=True, timeout=5)
            if r.returncode == 0:
                self.shown.emit(key, whole)
        # Windows only shows notifications of programs with a shortcut in the start menu, so there it's the mark alone.

    def _close(self, key: object) -> None:
        if (theirs := self._ids.pop(key, 0)) and LINUX:
            self._call("CloseNotification", "u", (theirs,))
