"""The Wayland pieces that can be checked without a Wayland desktop."""
import os
import struct
import sys
import time
from types import SimpleNamespace

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("Linux only", allow_module_level=True)

from sotto.desktop import evdev, wayland


def spin(cond, seconds=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.01)
    return cond()


def test_keys_read_from_the_kernel(tmp_path):
    pipe = str(tmp_path / "event0")
    os.mkfifo(pipe)
    keep = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)  # stands in for a keyboard
    got = []
    r = evdev.Reader("Control_R", lambda what, at: got.append(what), paths=lambda: [pipe])
    r.start()
    assert spin(lambda: r._fds)

    def key(code, value):
        os.write(keep, struct.pack("llHHi", 0, 0, 1, code, value) + struct.pack("llHHi", 0, 0, 0, 0, 0))
    for code, value in ((97, 1), (97, 2), (97, 2), (57, 1), (57, 0), (97, 0), (42, 1), (42, 0), (30, 1), (30, 0), (1, 1), (1, 0)):
        key(code, value)
    assert spin(lambda: len(got) >= 6)
    assert got == ["down", "space", "up", "shift", "other", "other"]  # a held key repeats, but is pressed once
    r.escape = True
    key(1, 1)
    assert spin(lambda: got[-1] == "escape")
    key(42, 1)
    assert spin(lambda: r.shift)
    r.stop()
    os.close(keep)


def test_a_keyboard_that_goes_away_holds_no_key(tmp_path, monkeypatch):
    there, got = [str(tmp_path / name) for name in ("board", "mouse")], []
    for pipe in there:
        os.mkfifo(pipe)
    r = evdev.Reader("Caps_Lock", lambda what, at: got.append(what), paths=lambda: there)  # chosen on X11. It can't be read here, so it's Right Ctrl
    monkeypatch.setitem(wayland._now, "keys", SimpleNamespace(reader=r))
    desktop = wayland.Desktop.__new__(wayland.Desktop)
    r._scan()
    where = {p: fd for fd, p in r._fds.items()}
    r._handle(97, True, where[there[0]])
    assert got == ["down"] and desktop.key_down("Caps_Lock") and desktop.modifiers_down()
    there.pop()  # a mouse with extra keys counts as a keyboard, and falls asleep
    r._scan()
    assert got == ["down"] and desktop.key_down("Caps_Lock")
    there.clear()
    r._scan()
    assert got == ["down", "up"] and not r._fds and not desktop.key_down("Caps_Lock") and not desktop.modifiers_down()


def test_the_menu_entry_names_this_copy(tmp_path, monkeypatch):
    from sotto import app
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    path = app.install_menu_entry()
    assert path == tmp_path / "applications/sotto.desktop" and "Exec=" in path.read_text() and "Name=LibreWispr" in path.read_text()


def test_gnome_repeats_are_one_press_and_their_end_is_the_release(monkeypatch):
    from sotto.desktop import wayland
    monkeypatch.setattr(evdev, "readable", lambda: False)
    got = []
    k = wayland.KeyWatcher("Control_R", lambda what, at: got.append(what))
    k._pressed("dictate", True)
    for _ in range(12):
        time.sleep(0.03)
        k._pressed("dictate", True)
    assert got == ["down"]
    assert spin(lambda: got == ["down", "up"], 1)
    k._pressed("dictate", False)  # a late release changes nothing
    k._pressed("dictate", True)
    k._pressed("dictate", False)
    assert got == ["down", "up", "down", "up"]


def test_shortcuts_are_written_the_way_people_do():
    from sotto.desktop.portal import readable
    assert readable("Press <Control><Alt>space") == "Ctrl + Alt + Space"
    assert readable("Ctrl+Alt+Space") == "Ctrl + Alt + Space" and readable("Meta+F9") == "Super + F9" and readable("F9") == "F9" and readable("") == ""


class FakePortal:
    """A desktop's shortcut service that answers from a script."""
    signals: list = []

    def __init__(self, bound):
        self.bound = bound

    def version(self, iface):
        return 2

    def session(self, iface):
        return "/session"

    def request(self, iface, method, signature, body, options=None):
        if isinstance(self.bound, Exception):
            raise self.bound
        return self.bound

    def signal(self, timeout):
        time.sleep(0.01)
        return self.signals.pop(0) if self.signals else None

    def close(self):
        pass


def shortcuts(monkeypatch, bound, kde=True):
    from sotto.desktop import portal
    monkeypatch.setattr(portal, "Portal", lambda: FakePortal(bound))
    monkeypatch.setattr(portal, "KDE", kde)
    states = []
    s = portal.Shortcuts([("dictate", "Hold to talk", "F9"), ("edit", "Edit", "F10")], lambda *a: None, states.append)
    s.start()
    assert spin(lambda: states)
    return s, states


def bound(**keys):
    return {"shortcuts": [(i, {"trigger_description": ("s", k)}) for i, k in keys.items()]}


def test_shortcuts_without_keys_on_kde(monkeypatch):
    """KDE asks once. If its window was closed, it later says yes to shortcuts that have no keys, and no key press would ever come."""
    from types import SimpleNamespace

    from jeepney import HeaderFields

    from sotto.desktop import portal
    s, states = shortcuts(monkeypatch, bound(dictate="", edit="Ctrl+Alt+E"))
    assert states == ["unset"]
    changed = {HeaderFields.interface: portal.SHORTCUTS, HeaderFields.member: "ShortcutsChanged"}
    FakePortal.signals = [SimpleNamespace(header=SimpleNamespace(fields=changed), body=("/session", bound(dictate="F9")["shortcuts"]))]
    assert spin(lambda: states == ["unset", "ready"]) and s.keys == {"dictate": "F9"}  # the user has chosen one in the settings
    s.stop()
    s, states = shortcuts(monkeypatch, portal.PortalError("BindShortcuts was refused", refused=True))
    assert states == ["unset"] and s.is_alive()
    s.stop()


def test_shortcuts_on_other_desktops(monkeypatch):
    from sotto.desktop import portal
    s, states = shortcuts(monkeypatch, bound(dictate=""), kde=False)  # Hyprland leaves the keys to its own configuration
    assert states == ["ready"]
    s.stop()
    _, states = shortcuts(monkeypatch, portal.PortalError("BindShortcuts was refused", refused=True), kde=False)
    assert states == ["refused"]


def test_kde_settings_open_for_shortcuts_without_keys(monkeypatch):
    from sotto.desktop import wayland
    monkeypatch.setattr(evdev, "readable", lambda: False)
    opened = []
    monkeypatch.setattr(wayland.subprocess, "Popen", lambda cmd, **_: opened.append(cmd))
    k = wayland.KeyWatcher("Control_R", lambda what, at: None)
    k.state = "unset"
    assert "System Settings" in wayland.permission()
    wayland.ask_permission()
    assert opened == [["systemsettings", "kcm_keys"]]


def test_what_was_copied_in_a_wayland_app_can_be_put_back():
    from sotto.engine import from_formats
    kept = from_formats({"text/plain;charset=utf-8": "Grüße".encode(), "UTF8_STRING": "Grüße".encode(), "text/plain": b"Gr??e", "text/html": b"<b>Hi</b>"})
    assert kept.text() == "Grüße" and bytes(kept.data("text/html")) == b"<b>Hi</b>" and "UTF8_STRING" not in kept.formats()
    assert from_formats({}).formats() == []


def test_the_pill_stays_off_a_panel_that_kde_does_not_mention(monkeypatch):
    from types import SimpleNamespace as Some

    from PySide6.QtCore import QRect

    from sotto import app
    whole, places = QRect(0, 0, 1280, 768), []

    def place(free, hidden):
        screen = Some(geometry=lambda: QRect(whole), availableGeometry=lambda: QRect(free))
        monkeypatch.setattr(app, "QGuiApplication", Some(screenAt=lambda at: screen))
        monkeypatch.setattr(app, "QCursor", Some(pos=lambda: None))
        pill = Some(width=lambda: 460, height=lambda: 150, setGeometry=places.append, raise_=lambda: None)
        card = Some(setProperty=lambda *_: None, raise_=lambda: None)
        app.App._place(Some(pill=pill, card=card, answer_card=card, _stack=lambda: None, engine=Some(desktop=Some(hidden_panel=hidden))))
        return places[-1].bottom() + 1
    assert place(whole, 54) == 768 - 54  # KDE, and it says there's nothing there
    assert place(QRect(0, 0, 1280, 722), 54) == 722  # KDE told us
    assert place(whole, 0) == 768  # other desktops
