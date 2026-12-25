"""Linux on Wayland. Apps there can't watch the keyboard or press keys, so this uses what each desktop does allow.

The dictation key: directly from the kernel if the user has given access (evdev.py), otherwise the desktop's own Global Shortcuts
service, where the user picks the keys in a system dialog. On desktops with neither, key bindings can run `librewispr press` and `librewispr release`.

Pasting: a virtual keyboard if the system allows one, else `wtype` on the desktops that support it, else the Remote Desktop service.

LibreWispr's own windows run through XWayland, because Wayland has no way for an ordinary app to keep a small window on top. The desktop then
shares the X11 clipboard with Wayland apps, except on Sway, Hyprland and their relatives, where `wl-copy` is needed. KDE shares it in one
direction only: what Wayland apps copy has to be read another way (datacontrol.py).

Taking notes of a window hears here, but doesn't see. The way to see would be the ScreenCast service: the desktop shows its own list of windows
and hands over the chosen one as a video stream, and can remember that (restore_token, version 4). Two things speak against it for now. Reading
the stream takes a PipeWire client, which means a new library in every package. And the outline stays impossible: the position is only given for
whole screens, never for windows, and apps can't place a window anywhere, except with layer-shell on wlroots and KDE. Desktops show a sign of
their own in the panel while it runs, so that could stand in for the outline."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections.abc import Callable

from . import datacontrol, evdev, portal, x11

HOTKEYS = {k: v for k, v in x11.HOTKEYS.items() if k in evdev.KEYS}
_DESKTOP = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
WLROOTS = bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or os.environ.get("NIRI_SOCKET")
               or any(n in _DESKTOP for n in ("sway", "hyprland", "niri", "river", "wayfire", "labwc", "wlroots")))
_SHORTCUTS = [("dictate", "Hold to talk, double-tap for hands-free", "CTRL+ALT+space"),
              ("edit", "Hold to say what to do with the selected text", "CTRL+ALT+e"),
              ("record", "Start or stop a long recording", "CTRL+ALT+r"),
              ("ask", "Hold to ask about something you've said", "CTRL+ALT+a")]
_now: dict = {"keys": None, "desktop": None}  # the running watcher and desktop, for permission()


class KeyWatcher:
    REPLY = LAST = ""  # nothing can be kept from reaching other apps here, so cards have a button instead

    def __init__(self, hotkey: str, on_key: Callable[[str, float], None]):
        self.on_key = on_key
        self.reader = evdev.Reader(hotkey, on_key) if evdev.readable() else None
        self.shortcuts: portal.Shortcuts | None = None
        self.state = "ready" if self.reader else "asking"
        self._held: dict[str, float] = {}  # shortcuts that are down, and when last heard of
        self._repeats: set[str] = set()
        _now["keys"] = self

    def start(self) -> None:
        if self.reader:
            self.reader.start()
        else:
            self.ask()

    def ask(self) -> None:
        """Set up the desktop's shortcuts. The first time, that opens a system dialog."""
        if self.state == "unset":  # KDE doesn't open it twice, but its settings list the shortcuts
            try:
                subprocess.Popen(["systemsettings", "kcm_keys"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError:
                pass
            return
        if self.reader or self.state == "ready" or not portal.available():
            return
        self.state = "asking"
        self.shortcuts = portal.Shortcuts(_SHORTCUTS, self._pressed, self._settle)
        self.shortcuts.start()

    def _settle(self, state: str) -> None:
        self.state = state

    def _pressed(self, which: str, down: bool) -> None:
        now = time.monotonic()
        # GNOME says "pressed" again every 30 ms while a key is held, and says nothing when a modifier is let go first.
        # So ignore the repeats, but take them as a sign of life: when they stop, the key is up.
        if down and which in self._held:
            self._held[which] = now
            if which not in self._repeats:
                self._repeats.add(which)
                threading.Thread(target=self._listen_for_end, args=(which,), daemon=True).start()
            return
        if down:
            self._held[which] = now
        elif self._held.pop(which, None) is None:
            return  # already taken as released
        self._repeats.discard(which)
        if which == "record":
            if down:
                self.on_key("record", now)
        else:
            self.on_key(("down" if which == "dictate" else which) if down else "up", now)

    def _listen_for_end(self, which: str) -> None:
        while which in self._held and which in self._repeats:
            if time.monotonic() - self._held[which] > 0.25:
                return self._pressed(which, False)
            time.sleep(0.05)

    @property
    def label(self) -> str:
        """The keys the user chose in the system dialog, or "" when LibreWispr's own setting applies."""
        return self.shortcuts.keys.get("dictate", "") if self.shortcuts else ""

    def set_hotkey(self, name: str) -> None:
        if self.reader:
            self.reader.set_hotkey(name)

    @property
    def ask_label(self) -> str:
        """The shortcut for asking. With keys read straight from the kernel there is none, because the app in front would get the ? as well."""
        return self.shortcuts.keys.get("ask", "") if self.shortcuts else ""

    def set_ask(self, sign: str) -> None:
        pass  # the user chooses that shortcut in the system dialog

    def follow(self, on: bool) -> None:
        pass  # which letter a key stands for isn't known here

    def set_letters(self, letters: dict[str, str]) -> None:
        pass  # a key can't be kept from the app in front here, and there Ctrl + N may well do something. The pill, `librewispr capture` and `librewispr fix` do it

    def ignore_for(self, seconds: float) -> None:
        pass  # our own keyboard isn't among the ones being read

    def set_last(self, on: bool) -> None:
        pass  # `librewispr paste`, on a key chosen in the desktop's own settings

    def capture_escape(self, on: bool) -> None:
        if self.reader:
            self.reader.escape = on

    def stop(self) -> None:
        for t in (self.reader, self.shortcuts):
            if t:
                t.stop()


def _run(*cmd: str, stdin: str | None = None) -> str | None:
    try:
        r = subprocess.run(cmd, input=stdin, capture_output=stdin is None, text=True, timeout=2,
                           **({} if stdin is None else {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}))
        return (r.stdout or "") if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


class Desktop(x11.Desktop):
    sees_windows = False  # Wayland keeps them apart. Only the sound can be captured, and there's nowhere to draw an outline

    def composited(self) -> bool:
        return True
    # KDE starts XWayland with the first program that needs it, often LibreWispr, and doesn't tell it about panels that were there before.
    # A screen without any panel may be such a case, so this much at the bottom stays free: the height of KDE's usual one.
    hidden_panel = 54 if portal.KDE else 0

    swap = None  # nor say which window is in front, so nothing that was typed is ever changed afterwards

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._keyboard: evdev.Keyboard | None = None
        self._remote: portal.RemoteKeys | None = None
        self.can_type = False
        self._saved_token: Callable[[str], None] = lambda t: None
        _now["desktop"] = self

    def prepare(self, token: str, on_token: Callable[[str], None]) -> None:
        """Get ready to press keys. `token` is a permission the user gave earlier."""
        self._saved_token = on_token
        if evdev.writable():
            try:
                self._keyboard = evdev.Keyboard()
                self.can_type = True
                return
            except OSError:
                pass
        if WLROOTS and shutil.which("wtype"):
            self.can_type = True
            return
        self._remote = portal.RemoteKeys(token, on_token)
        if token:
            threading.Thread(target=self.ask, daemon=True).start()  # silent: the desktop recognises the token

    def ask(self) -> None:
        """Ask the desktop for permission to press keys, with a system dialog if it's the first time."""
        if self._remote and not self.can_type:
            with self._lock:
                self.can_type = self._remote.open()

    @property
    def may_ask(self) -> bool:
        return self._remote is not None and not self.can_type

    def ask_soon(self, allowed: Callable[[], None] = lambda: None) -> None:
        def work():
            self.ask()
            if self.can_type:
                allowed()
        threading.Thread(target=work, daemon=True).start()

    def _press(self, keys: list[str]) -> bool:
        if self._keyboard:
            return self._keyboard.press(keys)
        if not self._remote:
            names = {"insert": "Insert", "enter": "Return"}
            mods = [k for k in keys if k in ("shift", "ctrl")]
            return _run("wtype", *sum((["-M", m] for m in mods), []), "-k", names.get(keys[-1], keys[-1]), *sum((["-m", m] for m in mods), [])) is not None
        if not self.can_type:
            return False
        with self._lock:
            ok = self._remote.press(keys)
            self.can_type = ok
            return ok

    # --- the same questions as on X11, with what can be known here -----------------------------------------
    def focused(self) -> dict:
        seen = super().focused() if not self._native() else None
        return seen or {"class": "", "title": "", "terminal": False}

    def _native(self) -> bool:
        """Is a Wayland window in front? The X11 side then reports no active window."""
        try:
            p = self.root.get_full_property(self._active, 0)
            return not (p and p.value and p.value[0])
        except Exception:
            return True

    def modifiers_down(self) -> bool:
        r = _now["keys"].reader if _now["keys"] else None
        return bool(r and any(c in r.held for c in (29, 97, 42, 54, 56, 100, 125, 126)))

    def shift_down(self) -> bool:
        r = _now["keys"].reader if _now["keys"] else None
        return bool(r and r.shift)

    def key_down(self, name: str) -> bool:
        r = _now["keys"].reader if _now["keys"] else None
        return r.code in r.held if r else True  # the reader's own: it can't read every key that may have been chosen on X11. Without one, trust the shortcut service

    def paste(self, target: dict) -> bool:
        """Shift+Insert works everywhere: apps paste the clipboard with it, terminals the highlighted text, so both hold the words."""
        words = target.get("text", "")
        if WLROOTS and shutil.which("wl-copy"):
            before = _run("wl-paste", "--no-newline", "--type", "text/plain")
            _run("wl-copy", stdin=words)
            _run("wl-copy", "--primary", stdin=words)
            if not self._press(["shift", "insert"]):
                return False
            threading.Timer(1.0, lambda: _run("wl-copy", stdin=before) if before else _run("wl-copy", "--clear")).start()
            return True
        return self._press(["shift", "insert"])

    def copied(self, primary: bool = False) -> dict[str, bytes] | None:
        """What a Wayland app has copied or, with `primary`, highlighted. None where the X11 clipboard tells just as well, or it's our own."""
        if WLROOTS or (offer := datacontrol.look(primary)) is None:
            return None
        with offer:
            return None if datacontrol.OURS in offer.types else offer.read()

    def read_clipboard(self, found: dict[str, bytes], until: float) -> bool:
        """KDE shows X11 programs only part of it, so the desktop itself is asked first."""
        offer = None if WLROOTS else datacontrol.look()
        if offer is None:
            return x11.read_clipboard(found, until)
        with offer:
            if datacontrol.OURS in offer.types:
                return x11.read_clipboard(found, until)
            names = x11.worth_keeping(offer.types)
            for name in names:  # one after the other, the text first: a slow app may not get to the end
                if (left := until - time.monotonic()) > 0:
                    found.update(offer.read([name], left))
            return all(n in found for n in names)

    def copied_since(self) -> bool:
        """Has someone else copied something after we did? KDE doesn't tell X11 programs."""
        if WLROOTS or (offer := datacontrol.look()) is None:
            return False
        with offer:
            return bool(offer.types) and datacontrol.OURS not in offer.types

    def copy(self, target: dict) -> None:
        self._press(["ctrl", "c"])

    def type_out(self, words: str, stopped=lambda: False) -> bool:  # the X11 way would only reach XWayland's windows
        if WLROOTS and shutil.which("wtype"):
            for i in range(0, len(words), 60):  # in short stretches, so that it can be stopped
                if stopped():
                    break
                if _run("wtype", "-d", "12", "--", words[i:i + 60]) is None:
                    return False
            return True
        for i in range(0, len(words), 20):  # in short stretches: whoever wants to paste or stop meanwhile needs the lock too
            with self._lock:
                if not self._remote or not self._remote.type_out(words[i:i + 20], stopped):
                    return False
            if stopped():
                break
        return True

    def press_enter(self) -> None:
        self._press(["enter"])

    def owns_primary(self) -> bool:
        return True  # the desktop shares it, and there's no telling whose it is


def permission() -> str:
    keys, desktop = _now["keys"], _now["desktop"]
    if keys and keys.state == "missing":
        return ("This desktop has no service for app shortcuts. Add two key bindings in its settings: one that runs `librewispr press` when the key goes down, "
                "and one that runs `librewispr release` when it comes up. The install guide shows how.")
    if keys and keys.state == "refused":
        return "Choose the keys for dictation. Your desktop opens a window for it."
    if keys and keys.state == "unset":
        return "Dictation has no keys yet. Choose them in System Settings, under Keyboard, Shortcuts, LibreWispr."
    if desktop and not desktop.can_type and desktop._remote:
        return "Let LibreWispr type into your other apps. Your computer will ask once, and calls it remote control."
    return ""


def ask_permission() -> None:
    keys, desktop = _now["keys"], _now["desktop"]
    if keys and keys.state != "ready":
        keys.ask()
    elif desktop:
        desktop.ask_soon()
