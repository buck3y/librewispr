"""The two desktop services Wayland offers instead of letting apps see keys: Global Shortcuts and Remote Desktop.

Both belong to xdg-desktop-portal and work on GNOME 48+, KDE Plasma 6 and others. The desktop asks the user once for each."""
from __future__ import annotations

import os
import re
import secrets
import threading
import time
from collections.abc import Callable

from jeepney import DBusAddress, HeaderFields, MatchRule, MessageType, new_method_call
from jeepney.io.blocking import open_dbus_connection

_BUS, _PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
SHORTCUTS, REMOTE = "org.freedesktop.portal.GlobalShortcuts", "org.freedesktop.portal.RemoteDesktop"
APP_ID = "sotto"  # must match an installed sotto.desktop, or some desktops refuse
ASK_S = 3600      # how long the user may take over a dialog
KDE = "kde" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
AGAIN_S = (2, 3, 5, 10, 20)


class PortalError(Exception):
    """refused is True when the user said no."""

    def __init__(self, message: str, refused: bool = False):
        super().__init__(message)
        self.refused = refused


class Portal:
    """One connection to the session bus. Use from one thread."""

    def __init__(self):
        self.bus = open_dbus_connection("SESSION")
        self._me = self.bus.unique_name[1:].replace(".", "_")
        self._waiting: list = []  # signals that arrived while waiting for something else
        for iface in ("org.freedesktop.portal.Request", SHORTCUTS):
            self._match(MatchRule(type="signal", sender=_BUS, interface=iface))
        try:  # apps outside a sandbox introduce themselves, so the dialogs can show a name
            self.call("org.freedesktop.host.portal.Registry", "Register", "sa{sv}", (APP_ID, {}))
        except PortalError:
            pass

    def _match(self, rule: MatchRule) -> None:
        dbus = DBusAddress("/org/freedesktop/DBus", "org.freedesktop.DBus", "org.freedesktop.DBus")
        self.bus.send_and_get_reply(new_method_call(dbus, "AddMatch", "s", (rule.serialise(),)), timeout=5)

    def call(self, iface: str, method: str, signature: str = "", body: tuple = (), path: str = _PATH, timeout: float = 5) -> tuple:
        msg = new_method_call(DBusAddress(path, _BUS, iface), method, signature or None, body)
        serial = next(self.bus.outgoing_serial)
        self.bus.send(msg, serial=serial)
        end = time.monotonic() + timeout
        while True:
            try:
                got = self.bus.receive(timeout=max(0.01, end - time.monotonic()))
            except TimeoutError:
                raise PortalError(f"{method} took too long") from None
            fields = got.header.fields
            if got.header.message_type == MessageType.signal:
                self._waiting.append(got)
            elif fields.get(HeaderFields.reply_serial) == serial:
                if got.header.message_type == MessageType.error:
                    raise PortalError(f"{method}: {fields.get(HeaderFields.error_name)}")
                return got.body

    def version(self, iface: str) -> int:
        try:
            return int(self.call("org.freedesktop.DBus.Properties", "Get", "ss", (iface, "version"))[0][1])
        except PortalError:
            return 0

    def signal(self, timeout: float | None):
        """The next signal, or None after `timeout`."""
        if self._waiting:
            return self._waiting.pop(0)
        try:
            got = self.bus.receive(timeout=timeout)
        except TimeoutError:
            return None
        return got if got.header.message_type == MessageType.signal else None

    def request(self, iface: str, method: str, signature: str, body: Callable[[dict], tuple], options: dict | None = None, within: float = ASK_S) -> dict:
        """A portal request: call the method, then wait for its Response signal while the user answers a dialog."""
        token = "sotto" + secrets.token_hex(6)
        path = f"/org/freedesktop/portal/desktop/request/{self._me}/{token}"
        self.call(iface, method, signature, body({**(options or {}), "handle_token": ("s", token)}))
        end = time.monotonic() + within
        kept = []
        try:
            while time.monotonic() < end:
                got = self.signal(end - time.monotonic())
                if got is None:
                    continue
                f = got.header.fields
                if f.get(HeaderFields.member) == "Response" and f.get(HeaderFields.path) == path:
                    code, results = got.body
                    if code:
                        raise PortalError(f"{method} was refused", refused=code == 1)
                    return {k: v[1] for k, v in results.items()}
                kept.append(got)
        finally:
            self._waiting = kept + self._waiting
        raise PortalError(f"{method}: no answer")

    def session(self, iface: str) -> str:
        made = self.request(iface, "CreateSession", "a{sv}", lambda o: (o,), {"session_handle_token": ("s", "sotto" + secrets.token_hex(6))}, within=30)  # nobody is asked anything yet
        return made["session_handle"]

    def close(self) -> None:
        self.bus.close()


def readable(keys: str) -> str:
    """How a desktop describes a shortcut, the way people write it: "Press <Control><Alt>space" -> "Ctrl + Alt + Space"."""
    keys = re.sub(r"^press\s+", "", keys.strip(), flags=re.I)
    parts = [p for p in re.split(r"[<>+\s]+", keys) if p]
    names = {"control": "Ctrl", "primary": "Ctrl", "ctrl": "Ctrl", "meta": "Super", "logo": "Super"}
    return " + ".join(names.get(p.lower(), p[:1].upper() + p[1:]) for p in parts)


class Shortcuts(threading.Thread):
    """Global shortcuts with press and release. wanted: [(id, description, suggested keys)]"""

    def __init__(self, wanted: list[tuple[str, str, str]], on_key: Callable[[str, bool], None], on_state: Callable[[str], None]):
        super().__init__(name="sotto-shortcuts", daemon=True)
        self.wanted, self.on_key, self.on_state = wanted, on_key, on_state
        self.keys: dict[str, str] = {}  # what the desktop says is assigned, for showing to the user
        self._running = True

    def run(self) -> None:
        try:
            p = Portal()
            for wait in (*AGAIN_S, 0):  # started at login, LibreWispr can be ahead of the desktop's services
                if p.version(SHORTCUTS):
                    break
                self.on_state("missing" if not wait else "asking")
                if not wait or not self._running:
                    return p.close()
                time.sleep(wait)
            session = p.session(SHORTCUTS)
            try:
                bound = p.request(SHORTCUTS, "BindShortcuts", "oa(sa{sv})sa{sv}", lambda o: (
                    session, [(i, {"description": ("s", what), "preferred_trigger": ("s", keys)}) for i, what, keys in self.wanted], "", o))
            except PortalError as e:
                if not (KDE and e.refused):
                    raise
                bound = {}  # the shortcuts exist all the same, without keys: carry on, and notice when they get some
            self._note(bound.get("shortcuts", []))
        except (PortalError, OSError, KeyError) as e:
            return self.on_state("refused" if getattr(e, "refused", False) else "missing")
        self._judge()
        while self._running:
            try:
                got = p.signal(1.0)
            except (OSError, EOFError):  # the session ended
                return self.on_state("missing")
            if got is None or got.header.fields.get(HeaderFields.interface) != SHORTCUTS or got.body[0] != session:
                continue
            what = got.header.fields.get(HeaderFields.member)
            if what in ("Activated", "Deactivated"):
                self.on_key(got.body[1], what == "Activated")
            elif what == "ShortcutsChanged":
                self._note(got.body[1])
                self._judge()
        p.close()

    def _judge(self) -> None:
        """KDE asks only once. From then on it says yes, also if its window was closed or the keys were taken away, and then nothing ever comes."""
        if KDE:
            return self.on_state("ready" if self.keys.get(self.wanted[0][0]) else "unset")
        self.on_state("ready" if self.keys else "refused")

    def _note(self, shortcuts: list) -> None:
        self.keys = {i: readable(str(d.get("trigger_description", ("s", ""))[1])) for i, d in shortcuts}

    def stop(self) -> None:
        self._running = False


# X keysyms, which the portal understands whatever the keyboard layout
_SYMS = {"shift": 0xFFE1, "ctrl": 0xFFE3, "insert": 0xFF63, "v": 0x76, "c": 0x63, "enter": 0xFF0D}
_GAP_S = 0.015  # GNOME drops keys that come closer together than this


class RemoteKeys:
    """Presses keys through the Remote Desktop portal. The user allows it once; `token` remembers that."""

    def __init__(self, token: str, on_token: Callable[[str], None]):
        self.token, self.on_token = token, on_token
        self._portal: Portal | None = None
        self._session = ""

    def open(self) -> bool:
        """Ask for permission if there isn't any yet. May wait for the user."""
        if self._session:
            return True
        try:
            p = Portal()
            if not p.version(REMOTE):
                return False
            session = p.session(REMOTE)
            remember = {"persist_mode": ("u", 2), **({"restore_token": ("s", self.token)} if self.token else {})}
            p.request(REMOTE, "SelectDevices", "oa{sv}", lambda o: (session, o), {"types": ("u", 1), **remember})
            got = p.request(REMOTE, "Start", "osa{sv}", lambda o: (session, "", o))
        except (PortalError, OSError, KeyError):
            return False
        if new := got.get("restore_token"):  # each token works once
            self.token = new
            self.on_token(new)
        self._portal, self._session = p, session
        return True

    def type_out(self, words: str, stopped=lambda: False) -> bool:
        """A key for every character."""
        if not self._session and not self.open():
            return False
        try:
            for ch in words:
                if stopped():
                    break
                sym = {"\n": 0xFF0D, "\t": 0xFF09}.get(ch, ord(ch) if ord(ch) < 256 else 0x1000000 | ord(ch))
                for state in (1, 0):
                    self._portal.call(REMOTE, "NotifyKeyboardKeysym", "oa{sv}iu", (self._session, {}, sym, state), timeout=2)
                    time.sleep(_GAP_S)
            return True
        except (PortalError, OSError):
            self._portal, self._session = None, ""
            return False

    def press(self, keys: list[str]) -> bool:
        if not self._session and not self.open():
            return False
        try:
            for name, state in [(k, 1) for k in keys] + [(k, 0) for k in reversed(keys)]:
                self._portal.call(REMOTE, "NotifyKeyboardKeysym", "oa{sv}iu", (self._session, {}, _SYMS[name], state), timeout=2)
                time.sleep(_GAP_S)
            return True
        except (PortalError, OSError):  # the desktop ended the session: ask again next time
            self._portal, self._session = None, ""
            return False


def available() -> bool:
    return bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS"))
