"""X11: watch the hotkey globally, know which app has focus, and paste into it.

Keys are observed through XInput2 raw events, so nothing is grabbed and every key keeps working as
usual. Only the hotkey, Escape (while recording) and "some other key was pressed" are acted on; which
other key it was is never looked at, kept or logged.
"""
from __future__ import annotations

import os
import select
import struct
import threading
import time
from collections.abc import Callable

from Xlib import XK, X, display, error
from Xlib.ext import shape, xinput, xtest

HOTKEYS = {  # keysym name -> label
    "Control_R": "Right Ctrl", "Alt_R": "Right Alt", "Shift_R": "Right Shift", "Super_R": "Right Super",
    "Menu": "Menu", "Pause": "Pause", "Insert": "Insert", "Scroll_Lock": "Scroll Lock",
    **{f"F{n}": f"F{n}" for n in range(1, 21)},
}
XK.load_keysym_group("xf86")
XK_PRIMARY = 1  # the predefined atom
_RAW_PRESS, _RAW_RELEASE, _RAW_BUTTON = 13, 14, 15
_TERMINALS = ("ghostty", "terminal", "kitty", "alacritty", "konsole", "wezterm", "tilix", "terminator", "foot", "guake", "tabby", "hyper")
_DESKTOPS = ("nemo-desktop", "caja-desktop", "xfdesktop", "desktop_window")


def permission() -> str:
    return ""


def ask_permission() -> None:
    pass


def _ignore(*_):
    return 1


def keycode(d, name: str) -> int:
    code = d.keysym_to_keycode(XK.string_to_keysym(name))
    if not code and name == "Alt_R":
        code = d.keysym_to_keycode(XK.string_to_keysym("ISO_Level3_Shift"))
    return code


class KeyWatcher(threading.Thread):
    """Calls on_key("down" | "up" | "other" | "escape" | "click", time) from its own thread."""

    def __init__(self, hotkey: str, on_key: Callable[[str, float], None]):
        super().__init__(name="sotto-keys", daemon=True)
        self.on_key = on_key
        self.d = display.Display()
        self.root = self.d.screen().root
        # python-xlib asks for XInput 2.0, where another app's open menu (a keyboard grab) hides key
        # releases from us. From 2.1 on, raw events always arrive.
        xinput.XIQueryVersion(display=self.d.display, opcode=self.d.display.get_extension_major(xinput.extname),
                              major_version=2, minor_version=2)
        self.root.xinput_select_events([(xinput.AllMasterDevices, xinput.RawKeyPressMask | xinput.RawKeyReleaseMask
                                         | xinput.RawButtonPressMask)])
        self.d.sync()
        self._down = False
        self._muted_until = 0.0
        self._want_escape = False
        self._has_escape = False
        self._wake_r, self._wake_w = os.pipe()
        self._running = True
        self.letter = ""
        self.set_hotkey(hotkey)

    def set_hotkey(self, name: str) -> None:
        self.code = keycode(self.d, name)
        self._down = False

    def set_letter(self, letter: str) -> None:
        """The key that takes notes of a window, together with the dictation key."""
        self.letter = letter

    def ignore_for(self, seconds: float) -> None:
        """Our own synthetic paste must not look like the user typing."""
        self._muted_until = time.monotonic() + seconds

    def capture_escape(self, on: bool) -> None:
        """While recording, Escape cancels the dictation and must not also reach the focused app."""
        self._want_escape = on
        self._poke()

    def stop(self) -> None:
        self._running = False
        self._poke()

    def _poke(self) -> None:
        os.write(self._wake_w, b"x")

    def _sync_escape(self) -> None:
        if self._want_escape == self._has_escape:
            return
        self._grab([XK.XK_Escape], self._want_escape)
        self._has_escape = self._want_escape

    def _grab(self, keysyms: list[int], on: bool) -> None:
        """Keep keys from reaching other apps, or let them through again."""
        codes = [self.d.keysym_to_keycode(k) for k in keysyms]
        # One grab per modifier state: window managers own Alt+Escape, and AnyModifier fails if any
        # combination is taken. The held hotkey itself is usually a modifier.
        for code in codes:
            for held in (0, X.ControlMask, X.ShiftMask, X.Mod1Mask, X.Mod4Mask, X.Mod5Mask, *(m | X.ShiftMask for m in (X.ControlMask, X.Mod1Mask, X.Mod4Mask, X.Mod5Mask))):
                for lock in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                    if on:
                        self.root.grab_key(code, held | lock, False, X.GrabModeAsync, X.GrabModeAsync, onerror=_ignore)
                    else:
                        self.root.ungrab_key(code, held | lock, onerror=_ignore)
        self.d.sync()

    def run(self) -> None:
        esc, note, with_it, shifted = self.d.keysym_to_keycode(XK.XK_Escape), 0, {}, False
        shifts = {self.d.keysym_to_keycode(k) for k in (XK.XK_Shift_L, XK.XK_Shift_R)}
        while self._running:
            if not self.d.pending_events():
                ready, _, _ = select.select([self.d.fileno(), self._wake_r], [], [])
                if self._wake_r in ready:
                    os.read(self._wake_r, 64)
                    self._sync_escape()
                    continue
            if not self.d.pending_events():
                continue
            ev = self.d.next_event()
            kind = getattr(ev, "evtype", None)
            if kind == _RAW_BUTTON:
                self.on_key("click", time.monotonic())
                continue
            if kind not in (_RAW_PRESS, _RAW_RELEASE):
                continue
            code = struct.unpack("=HII", bytes(ev._data["data"])[:10])[2]
            now = time.monotonic()
            if code in shifts:
                shifted = kind == _RAW_PRESS
            if code == self.code:
                down = kind == _RAW_PRESS
                if down != self._down:  # raw events can repeat while held
                    self._down = down
                    if down:
                        note = XK.string_to_keysym(self.letter) if self.letter else 0
                        with_it = {self.d.keysym_to_keycode(k): what for k, what in ((XK.XK_space, "space"), (note, "notes")) if k}
                    self._grab([XK.XK_space, *([note] if note else [])], down)  # only while the hotkey is held
                    self.on_key("down" if down else "up", now)
            elif kind == _RAW_PRESS and now >= self._muted_until:
                what = with_it.get(code) if self._down else None
                self.on_key("escape" if code == esc and self._has_escape else "choose" if what == "notes" and shifted else what if what
                            else "shift" if code in shifts else "other", now)


class Moves:
    """Says when a window may have moved, without asking again and again. `fileno` becomes readable, then call read()."""

    def __init__(self, window: int):
        self.d = display.Display()
        for i in (window, self._outermost(window)):
            self.d.create_resource_object("window", i).change_attributes(event_mask=X.StructureNotifyMask | X.PropertyChangeMask, onerror=_ignore)
        self.d.screen().root.change_attributes(event_mask=X.PropertyChangeMask)  # another workspace, another window in front
        self.d.sync()

    def _outermost(self, window: int) -> int:
        """The frame a window manager puts around it: that is what really moves."""
        try:
            w, root = self.d.create_resource_object("window", window), self.d.screen().root
            while (up := w.query_tree().parent) and up != root:
                w = up
            return w.id
        except error.XError:
            return window

    def fileno(self) -> int:
        return self.d.fileno()

    def read(self) -> None:
        while self.d.pending_events():
            self.d.next_event()

    def close(self) -> None:
        self.d.close()


class Desktop:
    """Focus queries and synthetic paste. Use from one thread."""

    sees_windows = True  # can other windows be looked at here?

    def __init__(self):
        self.d = display.Display()
        self.root = self.d.screen().root
        self._active = self.d.intern_atom("_NET_ACTIVE_WINDOW")
        self._name = self.d.intern_atom("_NET_WM_NAME")
        self._camera = None

    def focused(self) -> dict | None:
        """{"class", "title", "terminal"} of the focused window, or None when there is nothing to type into."""
        try:
            p = self.root.get_full_property(self._active, X.AnyPropertyType)
            if p is not None:
                w = self.d.create_resource_object("window", p.value[0]) if p.value and p.value[0] else None
            else:  # no EWMH window manager
                w = self.d.get_input_focus().focus
            if w is None or isinstance(w, int) or w == self.root:
                return None
            window = w.id
            cls = w.get_wm_class()
            while cls is None:
                w = w.query_tree().parent
                if not w or w == self.root:
                    return {"class": "", "title": "", "terminal": False}
                cls = w.get_wm_class()
            if any(c.lower() in _DESKTOPS for c in cls):
                return None
            t = w.get_full_property(self._name, X.AnyPropertyType)
            title = t.value.decode("utf-8", "replace") if t and isinstance(t.value, bytes) else (w.get_wm_name() or "")
            joined = " ".join(cls).lower()
            owner = w.get_full_property(self.d.intern_atom("_NET_WM_PID"), X.AnyPropertyType)
            return {"class": cls[1], "title": str(title), "terminal": any(n in joined for n in _TERMINALS), "xterm": "xterm" in joined,
                    "pid": int(owner.value[0]) if owner and owner.value else 0, "window": window}
        except (error.XError, AttributeError):
            return {"class": "", "title": "", "terminal": False}

    def windows(self) -> list[dict]:
        """[{"id", "app", "title", "pid"}] of the windows someone could be showing slides in, the one used last first."""
        out = []
        try:
            ids = next(filter(None, (self.root.get_full_property(self.d.intern_atom(n), X.AnyPropertyType) for n in ("_NET_CLIENT_LIST_STACKING", "_NET_CLIENT_LIST"))), None)
            pid = self.d.intern_atom("_NET_WM_PID")
            for i in reversed(ids.value) if ids else []:
                w = self.d.create_resource_object("window", i)
                try:
                    cls, t = w.get_wm_class(), w.get_full_property(self._name, X.AnyPropertyType)
                    size, owner = w.get_geometry(), w.get_full_property(pid, X.AnyPropertyType)
                except error.XError:
                    continue
                if not cls or any(c.lower() in (*_DESKTOPS, "sotto") for c in cls) or size.width < 300 or size.height < 200:
                    continue
                title = t.value.decode("utf-8", "replace") if t and isinstance(t.value, bytes) else (w.get_wm_name() or "")
                out.append({"id": int(i), "app": cls[1], "title": str(title), "pid": int(owner.value[0]) if owner and owner.value else 0})
        except error.XError:
            pass
        return out

    def front(self) -> int:
        """The window in front, as in windows()."""
        return int((self.focused() or {}).get("window", 0))

    moves = Moves  # tells when a window has moved
    glance = 1000  # ms between looks at where a window is. Here the system says when it moves, so this is only to be sure

    def place(self, window: int) -> dict | None:
        """Where a window is on the screen, with its title bar, in the screen's own pixels: {"rect", "shown"}. None once it's closed."""
        w = self.d.create_resource_object("window", window)

        def numbers(who, name: str) -> list[int]:
            p = who.get_full_property(self.d.intern_atom(name), X.AnyPropertyType)
            return [int(v) for v in p.value] if p else []
        try:
            size, at = w.get_geometry(), self.root.translate_coords(w, 0, 0)
            left, right, top, bottom = (numbers(w, "_NET_FRAME_EXTENTS") + [0] * 4)[:4]
            a, b, c, d = (numbers(w, "_GTK_FRAME_EXTENTS") + [0] * 4)[:4]  # the shadow some apps draw themselves
            state, desk, now = numbers(w, "_NET_WM_STATE"), numbers(w, "_NET_WM_DESKTOP"), numbers(self.root, "_NET_CURRENT_DESKTOP")
            shown = w.get_attributes().map_state == X.IsViewable and self.d.intern_atom("_NET_WM_STATE_HIDDEN") not in state and (not desk or not now or desk[0] in (now[0], 0xFFFFFFFF))
        except (error.XError, AttributeError):
            return None
        return {"rect": (at.x - left + a, at.y - top + c, size.width + left + right - a - b, size.height + top + bottom - c - d), "shown": shown}

    def composited(self) -> bool:
        """Are windows drawn apart from each other? If not, what lies on top of a window is in its picture."""
        return bool(self.d.get_selection_owner(self.d.intern_atom("_NET_WM_CM_S0")))

    def picture(self, window: int):
        """What a window shows, even behind others where the desktop is composited. None if it can't be read, such as when it is minimised."""
        try:
            w = self.d.create_resource_object("window", window)
            if w.get_attributes().map_state != X.IsViewable:
                return None
            size = w.get_geometry()
        except error.XError:
            return None
        try:
            if not self._camera:
                from .xcb import Camera
                self._camera = Camera()
            if shot := self._camera.take(window, size.width, size.height):
                return shot
        except (OSError, AttributeError):
            pass
        from PySide6.QtGui import QGuiApplication
        shot = QGuiApplication.primaryScreen().grabWindow(window)
        return None if shot.isNull() else shot.toImage()

    def area(self, x: int, y: int, width: int, height: int):
        """What a part of the screen shows, in the screen's own pixels."""
        from .xcb import Camera
        self._camera = self._camera or Camera()
        return self._camera.take(self.root.id, width, height, x, y)

    def modifiers_down(self) -> bool:
        return bool(self.root.query_pointer().mask & (X.ShiftMask | X.ControlMask | X.Mod1Mask | X.Mod4Mask))

    def key_down(self, name: str) -> bool:
        code = keycode(self.d, name)
        return bool(self.d.query_keymap()[code // 8] & (1 << (code % 8)))

    def clipboard_serial(self) -> int:
        return 0  # X11 has no counter; Qt knows who owns the clipboard

    def clicked(self) -> bool:
        return False  # KeyWatcher reports clicks

    def overlay(self, window_id: int) -> None:
        pass  # the pill already bypasses the window manager

    def paste(self, target: dict) -> None:
        """Ctrl+V, or Ctrl+Shift+V in terminals. The text must already be on the clipboard."""
        self._chord(["Shift_L", "Insert"] if target.get("xterm") else ["Control_L", *(["Shift_L"] if target.get("terminal") else []), "v"])

    def copy(self, target: dict) -> None:
        self._chord(["Control_L", *(["Shift_L"] if target.get("terminal") else []), "c"])

    def press_enter(self) -> None:
        self._chord(["Return"])

    def shift_down(self) -> bool:
        return bool(self.root.query_pointer().mask & X.ShiftMask)

    def owns_primary(self) -> bool:
        """Does the highlighted text belong to the app that has focus, rather than one used earlier?"""
        owner = self.d.get_selection_owner(XK_PRIMARY)
        focus = self.d.get_input_focus().focus
        mask = ~self.d.display.info.resource_id_mask
        return bool(owner) and not isinstance(focus, int) and owner.id & mask == focus.id & mask

    def _chord(self, names: list[str]) -> None:
        codes = [self.d.keysym_to_keycode(XK.string_to_keysym(n)) for n in names]
        for c in codes:
            xtest.fake_input(self.d, X.KeyPress, c)
        for c in reversed(codes):
            xtest.fake_input(self.d, X.KeyRelease, c)
        self.d.sync()

    def click_region(self, window_id: int, rects: list[tuple[int, int, int, int]]) -> None:
        """Only these parts of a window take the mouse; everywhere else, clicks fall through."""
        w = self.d.create_resource_object("window", window_id)
        w.shape_rectangles(shape.SO.Set, shape.SK.Input, X.Unsorted, 0, 0,
                           [{"x": x, "y": y, "width": max(1, a), "height": max(1, b)} for x, y, a, b in rects])
        self.d.sync()
