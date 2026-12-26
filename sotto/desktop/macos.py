"""macOS: a session event tap (needs Accessibility access) and synthetic Cmd+V."""
from __future__ import annotations

import ctypes
import functools
import math
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from contextlib import suppress

import AppKit
import ApplicationServices as AX
import CoreFoundation as CF
import objc
import Quartz as Q

from .. import __version__, project
from ..system import folder
from . import ASK_S, stroke

HOTKEYS = {"Alt_R": "Right Option", "Super_R": "Right Command", "Fn": "Fn", "Control_R": "Right Control", "Shift_R": "Right Shift",
           **{f"F{n}": f"F{n}" for n in range(1, 21)}}
_CODES = {"Alt_R": 61, "Super_R": 54, "Fn": 63, "Control_R": 62, "Shift_R": 60, "F1": 122, "F2": 120, "F3": 99, "F4": 118, "F5": 96,
          "F6": 97, "F7": 98, "F8": 100, "F9": 101, "F10": 109, "F11": 103, "F12": 111, "F13": 105, "F14": 107, "F15": 113,
          "F16": 106, "F17": 64, "F18": 79, "F19": 80, "F20": 90}
# Which bit of an event's flags says that this particular (right-hand) modifier is down.
_BITS = {"Alt_R": 0x40, "Super_R": 0x10, "Fn": 0x800000, "Control_R": 0x2000, "Shift_R": 0x4}
_MASKS = {"Alt_R": Q.kCGEventFlagMaskAlternate, "Super_R": Q.kCGEventFlagMaskCommand, "Fn": Q.kCGEventFlagMaskSecondaryFn,
          "Control_R": Q.kCGEventFlagMaskControl, "Shift_R": Q.kCGEventFlagMaskShift}
_ESC, _SPACE, _V = 53, 49, 9
_WITH = {"?": 44} | dict(zip("asdfhgzxcvbqweryt", (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17))) | dict(zip("ouipljknm", (31, 32, 34, 35, 37, 38, 40, 45, 46)))  # where they are on a US keyboard
_WITH_REPLY = {36: "enter", 76: "enter", **{code: str(n) for row in ((18, 19, 20, 21, 23, 22, 26, 28, 25), (83, 84, 85, 86, 87, 88, 89, 91, 92)) for n, code in enumerate(row, 1)}}
_COMMANDS = {55: 0x8, 54: 0x10}  # the left and the right one, and their bits
_TERMINALS = ("terminal", "iterm", "ghostty", "kitty", "alacritty", "wezterm", "warp", "tabby", "hyper")
_OURS = 0x50770
_US = {ch: (code, False) for ch, code in zip("asdfghjkl;'zxcvbnm,./qwertyuiop[]1234567890-=`\\ \n\t", (0, 1, 2, 3, 5, 4, 38, 40, 37, 41, 39, 6, 7, 8, 9, 11, 45, 46, 43, 47, 44, 12, 13, 14, 15, 17, 16, 32, 34, 31, 35, 33, 30,
                                                                                                       18, 19, 20, 21, 23, 22, 26, 28, 25, 29, 27, 24, 50, 42, 49, 36, 48))}
_US |= {up: (_US[low][0], True) for low, up in zip("asdfghjkl;'zxcvbnm,./qwertyuiop[]1234567890-=`\\", 'ASDFGHJKL:"ZXCVBNM<>?QWERTYUIOP{}!@#$%^&*()_+~|')}
_MODS = Q.kCGEventFlagMaskCommand | Q.kCGEventFlagMaskControl | Q.kCGEventFlagMaskAlternate | Q.kCGEventFlagMaskShift


def _load():
    c = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
    p, u16, u32 = ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint32
    for name, back, takes in (("TISCopyCurrentKeyboardLayoutInputSource", p, []), ("TISGetInputSourceProperty", p, [p, p]), ("CFDataGetBytePtr", p, [p]), ("CFRelease", None, [p]), ("LMGetKbdType", ctypes.c_uint8, []),
                              ("UCKeyTranslate", ctypes.c_int32, [p, u16, u16, u32, u32, u32, ctypes.POINTER(u32), ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(u16)])):
        f = getattr(c, name)
        f.restype, f.argtypes = back, takes
    return c, p.in_dll(c, "kTISPropertyUnicodeKeyLayoutData")


def _signs(*states: int) -> list[tuple[str, int]]:
    """What is on the keys of the keyboard layout in use, as (sign, key), or nothing if macOS doesn't say. `states`: 0 for the key alone, 1 with Command, 2 with Shift.
    Only for the main thread."""
    found = []
    try:
        carbon, layout_data = _load()
        source = carbon.TISCopyCurrentKeyboardLayoutInputSource()
        try:
            data = carbon.TISGetInputSourceProperty(source, layout_data)
            layout = carbon.CFDataGetBytePtr(data) if data else None
            for state in states if layout else ():
                for code in range(50):
                    dead, n, out = ctypes.c_uint32(), ctypes.c_ulong(), (ctypes.c_uint16 * 4)()
                    failed = carbon.UCKeyTranslate(layout, code, 3, state, carbon.LMGetKbdType(), 1, ctypes.byref(dead), 4, ctypes.byref(n), out)  # 3: as it's shown
                    if not failed and n.value == 1:
                        found.append((chr(out[0]).lower(), code))
        finally:
            carbon.CFRelease(source)
    except (OSError, AttributeError, ValueError, ctypes.ArgumentError):
        pass
    return found


def key_for(letter: str) -> int:
    """Which key gives this letter together with Command, on the keyboard layout in use. It's another one on Dvorak. Only for the main thread.

    Writing the letter into the event instead looks simpler, but then the menus of Apple's own programs don't take it for a shortcut."""
    usual, there = _US[letter][0], _signs(1)
    return usual if (letter, usual) in there else dict(reversed(there)).get(letter, usual)  # layouts without Latin letters: there, shortcuts are where they are on a US keyboard


# What "Press the globe key to" in the settings of macOS is set to. Fn is the same key, so whatever it says there would happen with each dictation as well.
_GLOBE = folder("DATA") / "globe"  # what it was before, once we have changed it
_DOES = {1: "no longer changes the input source", 2: "no longer opens the emoji window", 3: "no longer starts Apple's dictation"}


def globe(to: int | None = None) -> int:
    """The number that stands for it, or set it to that: 0 does nothing. Only for the main thread. Apple describes neither the setting nor these two functions,
    which its own settings use. Written straight into the settings, it would only count after logging in again."""
    domain, key = "com.apple.HIToolbox", "AppleFnUsageType"
    with suppress(OSError, AttributeError):
        carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        if to is None:
            carbon.TISGetFnUsageType.restype = ctypes.c_long
            return carbon.TISGetFnUsageType() & 0xFFFFFFFF
        carbon.TISUpdateFnUsageType.argtypes = [ctypes.c_long]
        carbon.TISUpdateFnUsageType(to)
    if to is not None:
        CF.CFPreferencesSetAppValue(key, to, domain)
        CF.CFPreferencesAppSynchronize(domain)
        return to
    was = CF.CFPreferencesCopyAppValue(key, domain)
    return 2 if was is None else int(was)  # what a Mac does that nobody has changed


@functools.cache
def version() -> tuple[int, ...]:
    """Which macOS this is. From Apple's own tool, because macOS tells programs that were built for an older one a wrong number."""
    try:
        said = subprocess.run(["/usr/bin/sw_vers", "-productVersion"], capture_output=True, text=True, timeout=5).stdout
        return tuple(int(n) for n in said.strip().split(".")[:2])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return (0,)


_ALLOWED = folder("DATA") / "allowed"  # the version of LibreWispr that had the permission last
_before = (folder("DATA") / "sotto.db").exists()  # somebody has used LibreWispr here before today
_state = {"works": False, "since the start": None}  # has the key watcher been given a key, and has LibreWispr been in the list all the time?


def permission() -> str:
    """What the user still has to allow, in the words that this macOS uses. An update can take the permission away: to macOS it's another program, because
    there is no paid certificate that says it's the same one. The entry in the list stays, looks as if it were on, and only taking it out helps."""
    now, listed = version(), bool(AX.AXIsProcessTrusted())
    strict = now >= (27, 3)  # from there on, being in the list isn't enough: somebody can allow it for some apps only, and then no key arrives
    _state["since the start"] = listed and _state["since the start"] is not False
    if listed and (not strict or _state["works"] or Q.CGPreflightPostEventAccess()):
        _remember()
        return ""
    page = "System & App Protection Override" if strict else "Device Control & Data Access" if now >= (27, 0) else "Accessibility"
    which = " Choose Override System Protections. With Choose Apps, the key does nothing. The red warning is the same for every app that needs this." if strict else ""
    again = "take LibreWispr out of the list with the minus button, and add it again with +." + (which or " Switching it off and on is not enough.")
    if listed and not _state["since the start"]:
        return "macOS allows it now. If your dictation key does nothing yet, quit LibreWispr and open it again."
    if listed:
        return f"macOS keeps your dictation key from LibreWispr, because it was allowed for some apps only. Under {page}, {again}"
    if (had := _last_allowed()) and had != __version__:
        return f"Since the update, macOS no longer lets LibreWispr notice your dictation key and type into your other apps. Under {page}, {again}"
    told = f"Let LibreWispr notice your dictation key and type into your other apps. macOS calls it {page}."
    if _before and not had:
        return f"{told} If it's in the list already, {again}"
    return told + (f" In that list, press + and choose LibreWispr.{which}" if strict else "")


def _last_allowed() -> str:
    try:
        return _ALLOWED.read_text().strip()
    except (OSError, UnicodeDecodeError):
        return ""


def _remember() -> None:
    if _last_allowed() != __version__:
        with suppress(OSError):
            _ALLOWED.parent.mkdir(parents=True, exist_ok=True)
            _ALLOWED.write_text(__version__)


def ask_permission() -> None:
    AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True})
    subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"])


class _Address(ctypes.Structure):  # AudioObjectPropertyAddress
    _fields_ = [("what", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


def microphones() -> list[bytes]:
    """The numbers of all sound devices and of the default microphone, as macOS keeps them. Asked every few seconds: other numbers mean that something has changed."""
    sound, out = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio"), []
    for what in (b"dev#", b"dIn "):  # kAudioHardwarePropertyDevices, kAudioHardwarePropertyDefaultInputDevice
        where, size = _Address(int.from_bytes(what, "big"), int.from_bytes(b"glob", "big"), 0), ctypes.c_uint32()
        system = ctypes.c_uint32(1)  # kAudioObjectSystemObject
        if sound.AudioObjectGetPropertyDataSize(system, ctypes.byref(where), 0, None, ctypes.byref(size)):
            continue
        data = ctypes.create_string_buffer(size.value)
        if not sound.AudioObjectGetPropertyData(system, ctypes.byref(where), 0, None, ctypes.byref(size), data):
            out.append(data.raw[:size.value])
    return out


def microphone_goes_by(name: str) -> str:
    """How a microphone is connected, in the four letters that macOS has for it: "bltn" is in the computer, "usb " and "blue" speak for themselves. Without a name, the default one."""
    import objc
    sound = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")

    def ask(device: int, what: bytes, answer):
        where, size = _Address(int.from_bytes(what, "big"), int.from_bytes(b"glob", "big"), 0), ctypes.c_uint32(ctypes.sizeof(answer))
        return not sound.AudioObjectGetPropertyData(ctypes.c_uint32(device), ctypes.byref(where), 0, None, ctypes.byref(size), ctypes.byref(answer))
    for data in reversed(microphones()):  # the default one comes last, and is alone
        for device in (int.from_bytes(data[i:i + 4], sys.byteorder) for i in range(0, len(data), 4)):
            called, by = ctypes.c_void_p(), ctypes.c_uint32()
            if name and not (ask(device, b"lnam", called) and called.value and str(objc.objc_object(c_void_p=called.value)) == name):
                continue
            return by.value.to_bytes(4, "big").decode("latin-1") if ask(device, b"tran", by) else ""
        if not name:
            break
    return ""


def _speakers() -> tuple[ctypes.CDLL, dict[str, int], int]:
    """All sound devices by the name that macOS always knows them by, and the number of the speakers in use."""
    import objc
    sound = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    there, number, size = {}, ctypes.c_uint32(), ctypes.c_uint32(4)
    where = _Address(int.from_bytes(b"dOut", "big"), int.from_bytes(b"glob", "big"), 0)  # kAudioHardwarePropertyDefaultOutputDevice
    sound.AudioObjectGetPropertyData(ctypes.c_uint32(1), ctypes.byref(where), 0, None, ctypes.byref(size), ctypes.byref(number))
    data = next(iter(microphones()), b"")
    for device in (int.from_bytes(data[i:i + 4], sys.byteorder) for i in range(0, len(data), 4)):
        name, size, where = ctypes.c_void_p(), ctypes.c_uint32(8), _Address(int.from_bytes(b"uid ", "big"), int.from_bytes(b"glob", "big"), 0)  # kAudioDevicePropertyDeviceUID
        if not sound.AudioObjectGetPropertyData(ctypes.c_uint32(device), ctypes.byref(where), 0, None, ctypes.byref(size), ctypes.byref(name)) and name.value:
            there[str(objc.objc_object(c_void_p=name.value))] = device
    return sound, there, number.value


_MUTE = _Address(int.from_bytes(b"mute", "big"), int.from_bytes(b"outp", "big"), 0)  # kAudioDevicePropertyMute, for what goes out


def speakers() -> str:
    """The speakers in use, or "" if they are muted already or can't be, such as some that are connected by HDMI."""
    sound, there, number = _speakers()
    muted, size, can = ctypes.c_uint32(), ctypes.c_uint32(4), ctypes.c_ubyte()
    device = ctypes.c_uint32(number)
    if (sound.AudioObjectIsPropertySettable(device, ctypes.byref(_MUTE), ctypes.byref(can)) or not can.value
            or sound.AudioObjectGetPropertyData(device, ctypes.byref(_MUTE), 0, None, ctypes.byref(size), ctypes.byref(muted)) or muted.value):
        return ""
    return next((name for name, n in there.items() if n == number), "")


def mute(speakers: str, on: bool) -> None:
    sound, there, _ = _speakers()
    if speakers not in there or sound.AudioObjectSetPropertyData(ctypes.c_uint32(there[speakers]), ctypes.byref(_MUTE), 0, None, ctypes.c_uint32(4), ctypes.byref(ctypes.c_uint32(on))):
        raise OSError("these speakers aren't there")


class KeyWatcher(threading.Thread):
    REPLY, LAST = "Command", "Control + Command + V"

    def __init__(self, hotkey: str, on_key: Callable[[str, float], None]):
        super().__init__(name="sotto-keys", daemon=True)
        self.on_key = on_key
        self._escape = self._down = self._reply = self._last = False
        self._swallowed: set[int] = set()
        self._running = True
        self._loop = self._tap = None
        self._ask: int | None = None
        self._sign, self._does = "", {}  # what set_ask() and set_letters() were told
        self._since = math.inf  # when the dictation key went down, if no other key was pressed after it
        self._letters: dict[int, str] = {}
        self._follow = False
        self._v = key_for("v")
        self.watch_paste = False  # say when somebody pastes by hand: only while a new picture is on the clipboard
        self.on_edit: Callable[[str], None] = lambda key: None
        self.set_hotkey(hotkey)

    def set_hotkey(self, name: str) -> None:
        self.name = name if name in _CODES else "Alt_R"
        self.code = _CODES[self.name]
        self._down = False

    def quiet_globe(self) -> tuple | None:
        """Fn is the dictation key from now on, so nothing else may happen when it's pressed: (what has changed, the way back). Done once. Whoever changes it
        back in the settings of macOS keeps it that way. When another dictation key is chosen, it is again as it was."""
        try:
            before = int(_GLOBE.read_text()) if _GLOBE.exists() else None
            if self.name != "Fn":
                if before is not None:
                    _GLOBE.unlink()
                    if globe() == 0:
                        globe(before)
                return None
            if before is not None or (now := globe()) == 0:
                return None
            _GLOBE.parent.mkdir(parents=True, exist_ok=True)
            _GLOBE.write_text(str(now))  # first, so that the way back isn't lost whatever happens
            globe(0)
        except (OSError, ValueError):
            return None
        return f"The globe key {_DOES.get(now, 'does nothing else any more')}", lambda: globe(now)

    def set_ask(self, sign: str) -> None:
        self._sign = sign
        self._look()

    def set_letters(self, letters: dict[str, str]) -> None:
        """{letter: what it does together with the dictation key}, "notes" or "fix"."""
        self._does = letters
        self._look()

    def _look(self) -> None:
        """Where these are on the keyboard layout in use: ? is another key in nearly every country. Looked up with each dictation, because somebody may have switched to another layout."""
        there = _WITH | dict(reversed(_signs(0, 2)))  # the key alone counts before the one with Shift
        self._ask, self._letters = there.get(self._sign), {there[k]: what for k, what in self._does.items() if k in there}

    def follow(self, on: bool) -> None:
        """Say what is pressed, for as long as somebody may be putting our own last words right: see retouch.py."""
        self._follow = on

    @staticmethod
    def _stroke(code: int, event) -> str:
        """What a key does to a text: one of retouch.EDITS, a letter, or "" for everything else."""
        flags = Q.CGEventGetFlags(event)
        option, shift = bool(flags & Q.kCGEventFlagMaskAlternate), bool(flags & Q.kCGEventFlagMaskShift)
        if flags & Q.kCGEventFlagMaskCommand and code in (123, 124):
            return stroke("home" if code == 123 else "end", shift, False)
        if flags & (Q.kCGEventFlagMaskCommand | Q.kCGEventFlagMaskControl):
            return "word_back" if code == 13 and flags & Q.kCGEventFlagMaskControl else ""  # Ctrl+W, in terminals
        what = {51: "back", 117: "delete", 123: "left", 124: "right", 115: "home", 119: "end"}.get(code)
        if what:
            return stroke(what, shift, option)
        _, letters = Q.CGEventKeyboardGetUnicodeString(event, 4, None, None)
        return letters if letters and len(letters) == 1 and letters.isprintable() else ""

    def ignore_for(self, seconds: float) -> None:
        pass  # our own keys carry a tag instead

    def capture_escape(self, on: bool) -> None:
        self._escape = on
        if on:  # a dictation has begun, and this comes from the main thread
            self._look()

    def set_last(self, on: bool) -> None:
        self._last = on

    def stop(self) -> None:
        self._running = False
        if self._loop:
            Q.CFRunLoopStop(self._loop)

    def _set_down(self, down: bool, flags: int) -> None:
        if down != self._down:
            self._down, self._since = down, time.monotonic()
            self._reply = down and any(flags & bit for code, bit in _COMMANDS.items() if code != self.code)
            self.on_key("reply" if self._reply else "down" if down else "up", time.monotonic())

    def _handle(self, kind: int, event) -> bool:
        """True to swallow the event."""
        if kind in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
            Q.CGEventTapEnable(self._tap, True)
            return False
        if Q.CGEventGetIntegerValueField(event, Q.kCGEventSourceUserData) == _OURS:
            return False
        _state["works"] = True
        if kind == Q.kCGEventLeftMouseDown:
            self.on_key("click", time.monotonic())
            return False
        code = Q.CGEventGetIntegerValueField(event, Q.kCGKeyboardEventKeycode)
        if kind == Q.kCGEventFlagsChanged:
            if code == self.code and self.name in _BITS:
                self._set_down(bool(Q.CGEventGetFlags(event) & _BITS[self.name]), Q.CGEventGetFlags(event))
            elif self._down and Q.CGEventGetFlags(event) & _COMMANDS.get(code, 0):
                self._reply = True
                self.on_key("reply", time.monotonic())
            elif Q.CGEventGetFlags(event) & _MODS and code != self.code:
                shift = code in (56, 60)
                self._since = self._since if shift else math.inf
                self.on_key("shift" if shift else "other", time.monotonic())
            return False
        down = kind == Q.kCGEventKeyDown
        if code == self.code:
            self._set_down(down, Q.CGEventGetFlags(event))
            return False
        if not down:
            swallow = code in self._swallowed
            self._swallowed.discard(code)
            return swallow
        if code in self._swallowed:
            return True
        ours = {**({self._ask: "ask"} if time.monotonic() - self._since >= ASK_S else {}), **self._letters, _SPACE: "space"}
        if code == _ESC and self._escape or code in ours and self._down and not self._reply or code in _WITH_REPLY and self._reply:
            self._swallowed.add(code)
            what = "escape" if code == _ESC else (_WITH_REPLY if self._reply else ours)[code]
            self.on_key("choose" if what == "notes" and Q.CGEventGetFlags(event) & Q.kCGEventFlagMaskShift else what, time.monotonic())
            return True
        if code == _V and self._last and Q.CGEventGetFlags(event) & _MODS == Q.kCGEventFlagMaskCommand | Q.kCGEventFlagMaskControl:
            self._swallowed.add(code)
            self.on_key("last", time.monotonic())
            return True
        self._since = math.inf
        if self.watch_paste and code == self._v and Q.CGEventGetFlags(event) & (Q.kCGEventFlagMaskCommand | Q.kCGEventFlagMaskControl):
            self.on_key("pasted", time.monotonic())
        self.on_key("other", time.monotonic())
        if self._follow and not self._down:
            self.on_edit(self._stroke(code, event))
        return False

    def run(self) -> None:
        def callback(_proxy, kind, event, _ref):
            return None if self._handle(kind, event) else event
        mask = 0
        for kind in (Q.kCGEventKeyDown, Q.kCGEventKeyUp, Q.kCGEventFlagsChanged, Q.kCGEventLeftMouseDown):
            mask |= Q.CGEventMaskBit(kind)
        while self._running:
            with objc.autorelease_pool():
                self._tap = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap, Q.kCGEventTapOptionDefault, mask, callback, None)
                if self._tap is None:  # not allowed yet: keep trying, so granting access works without a restart
                    time.sleep(1.5)
                    continue
                source = Q.CFMachPortCreateRunLoopSource(None, self._tap, 0)
                self._loop = Q.CFRunLoopGetCurrent()
                Q.CFRunLoopAddSource(self._loop, source, Q.kCFRunLoopCommonModes)
                Q.CGEventTapEnable(self._tap, True)
                Q.CFRunLoopRun()
                return


TRANSIENT = "org.nspasteboard.TransientType"  # nspasteboard.org: it's only there for a moment. Maccy, Alfred, Raycast and others don't keep what is marked like this


def _protocol(name: str) -> list:
    with suppress(Exception):
        return [objc.protocolNamed(name)]
    return []


class _Words(AppKit.NSObject, protocols=_protocol("NSPasteboardItemDataProvider")):
    """Hands our words over when an app comes for them, so that we know when that was. macOS takes no object for this that doesn't say in its class that it can."""

    def pasteboard_item_provideDataForType_(self, _board, item, kind):
        item.setString_forType_(self.words.fetched(), kind)


class Desktop:
    sees_windows = True  # can other windows be looked at here?

    def focused(self) -> dict | None:
        app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None:
            return None
        name, title = str(app.localizedName() or ""), ""
        element = AX.AXUIElementCreateApplication(app.processIdentifier())
        AX.AXUIElementSetMessagingTimeout(element, 0.15)
        err, window = AX.AXUIElementCopyAttributeValue(element, "AXFocusedWindow", None)
        if not err and window is not None:
            err, value = AX.AXUIElementCopyAttributeValue(window, "AXTitle", None)
            title = str(value or "") if not err else ""
        return {"class": name, "title": title, "terminal": False, "parts": any(n in name.lower() for n in _TERMINALS), "window": int(app.processIdentifier()), "pid": int(app.processIdentifier())}

    def around(self) -> tuple[str, str, str] | None:
        """What stands before and after the cursor, and what is marked. None in a password field, and where the program doesn't tell. Chrome, Slack and others only do so after they
        were asked to serve a screen reader, which makes them slower, so they aren't asked."""
        app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        if app is None or app.processIdentifier() == os.getpid():
            return None
        element = AX.AXUIElementCreateApplication(app.processIdentifier())
        AX.AXUIElementSetMessagingTimeout(element, 0.15)

        def ask(what: str):
            err, value = AX.AXUIElementCopyAttributeValue(box, what, None)
            return None if err else value
        box = element
        if (box := ask("AXFocusedUIElement")) is None or "AXSecureTextField" in (ask("AXRole"), ask("AXSubrole")):
            return None
        AX.AXUIElementSetMessagingTimeout(box, 0.15)
        if (chosen := ask("AXSelectedTextRange")) is None or (total := ask("AXNumberOfCharacters")) is None:
            return None
        ok, (at, long) = AX.AXValueGetValue(chosen, AX.kAXValueCFRangeType, None)
        if not ok:
            return None

        def part(begin: int, end: int) -> str:
            if end <= begin:
                return ""
            err, words = AX.AXUIElementCopyParameterizedAttributeValue(box, "AXStringForRange", AX.AXValueCreate(AX.kAXValueCFRangeType, (begin, end - begin)), None)
            if err or words is None:
                raise OSError("no text")
            return str(words)
        try:
            before, marked, after = part(max(0, at - 200), at), part(at, min(at + long, at + 200)), part(at + long, min(int(total), at + long + 80))
        except OSError:
            return None
        return ("", "", "") if not at and str(ask("AXPlaceholderValue") or "\0").startswith(after or "\1") else (before, after, marked)

    def windows(self) -> list[dict]:
        """[{"id", "app", "title", "pid"}] of the windows someone could be showing slides in, the one in front first. Titles need the Screen Recording permission."""
        out = []
        for w in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, Q.kCGNullWindowID) or []:
            box, app = w.get("kCGWindowBounds", {}), str(w.get("kCGWindowOwnerName", ""))
            if w.get("kCGWindowLayer", 1) == 0 and app not in ("", "LibreWispr") and box.get("Width", 0) >= 300 and box.get("Height", 0) >= 200:
                out.append({"id": int(w["kCGWindowNumber"]), "app": app, "title": str(w.get("kCGWindowName", "") or app), "pid": int(w.get("kCGWindowOwnerPID", 0))})
        return out

    def front(self) -> int:
        """The window in front, as in windows()."""
        app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
        return next((w["id"] for w in self.windows() if app and w["pid"] == app.processIdentifier()), 0)

    glance = 200  # ms between looks at where a window is

    def place(self, window: int) -> dict | None:
        """Where a window is on the screen, in points: {"rect", "shown"}. None once it's closed. Needs no permission."""
        found = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionIncludingWindow, window)
        if not found:
            return None
        box = found[0].get("kCGWindowBounds", {})
        return {"rect": tuple(round(box.get(k, 0)) for k in ("X", "Y", "Width", "Height")), "shown": bool(found[0].get("kCGWindowIsOnscreen", False))}

    def composited(self) -> bool:
        return True

    def back_to(self, pid: int) -> None:
        """Give the keyboard back to another app. macOS leaves it with LibreWispr after one of its windows had it."""
        if app := AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid):
            app.activateWithOptions_(0)

    def picture(self, window: int):
        """What a window shows, even behind others. None if it can't be read. macOS asks for the Screen Recording permission the first time."""
        return self._shoot("-l", str(window))

    def area(self, x: int, y: int, width: int, height: int):
        """What a part of the screen shows, in points."""
        return self._shoot("-R", f"{x},{y},{width},{height}")

    @staticmethod
    def _shoot(*what: str):
        import tempfile

        from PySide6.QtGui import QImage
        with tempfile.TemporaryDirectory(prefix="sotto-") as d:  # Apple's own tool: the function for this is gone from current versions
            try:
                subprocess.run(["/usr/sbin/screencapture", "-x", "-o", "-t", "png", *what, f"{d}/w.png"], timeout=5, capture_output=True)
            except (OSError, subprocess.TimeoutExpired):
                return None
            image = QImage(f"{d}/w.png")
        return None if image.isNull() else image

    def modifiers_down(self) -> bool:
        # Both have to agree. The session's own state also counts keys that programs pressed, and can keep them after they were let go.
        return bool(Q.CGEventSourceFlagsState(Q.kCGEventSourceStateCombinedSessionState)
                    & Q.CGEventSourceFlagsState(Q.kCGEventSourceStateHIDSystemState) & _MODS)

    def key_down(self, name: str) -> bool:
        if name in _MASKS:  # left or right isn't reported here, only that one of them is down
            return bool(Q.CGEventSourceFlagsState(Q.kCGEventSourceStateCombinedSessionState) & _MASKS[name])
        return bool(Q.CGEventSourceKeyState(Q.kCGEventSourceStateCombinedSessionState, _CODES.get(name, 61)))

    def clipboard_serial(self) -> int:
        """Goes up whenever anyone copies something."""
        return int(AppKit.NSPasteboard.generalPasteboard().changeCount())

    def put(self, words) -> bool:
        """Our own words, for as long as it takes to paste them, with the mark that keeps them out of clipboard histories. Qt can't set one here.
        False if that didn't work: then they go there without it, because arriving matters more."""
        with suppress(Exception):
            board, item, self._words = AppKit.NSPasteboard.generalPasteboard(), AppKit.NSPasteboardItem.alloc().init(), _Words.alloc().init()
            self._words.words = words
            if not item.setDataProvider_forTypes_(self._words, [AppKit.NSPasteboardTypeString]):
                return False
            item.setData_forType_(AppKit.NSData.data(), TRANSIENT)
            board.clearContents()
            return bool(board.writeObjects_([item]))
        return False

    def kept(self, seconds: float) -> list[list[tuple]]:
        """What the user has copied, in every form there is. Qt only knows the usual ones. It would leave out, for one, the mark that says that it's a password."""
        end, out = time.monotonic() + seconds, []
        with suppress(Exception):
            for item in AppKit.NSPasteboard.generalPasteboard().pasteboardItems() or []:
                forms = [(kind, data) for kind in item.types() if time.monotonic() < end and (data := item.dataForType_(kind)) is not None]
                out += [forms] if forms else []
        return out

    def put_back(self, kept: list[list[tuple]]) -> bool:
        """The same again, form by form, and without any mark of ours."""
        with suppress(Exception):
            items = []
            for forms in kept:
                items.append(item := AppKit.NSPasteboardItem.alloc().init())
                for kind, data in forms:
                    item.setData_forType_(data, kind)
            board = AppKit.NSPasteboard.generalPasteboard()
            board.clearContents()
            return bool(board.writeObjects_(items))
        return False

    def clicked(self) -> bool:
        return False  # the event tap reports clicks

    def paste(self, target: dict) -> None:
        self._press(key_for("v"))

    @staticmethod
    def in_front(target: dict) -> list[dict[int, str]]:
        """What runs in the foreground of a terminal's window: see project.in_front."""
        if not any(n in target["class"].lower() for n in _TERMINALS):
            return []
        return project.in_front(target["pid"], "iTermServer" if "iterm" in target["class"].lower() else "")

    def paste_picture(self, target: dict, space: bool = False) -> None:
        """The keys that coding agents have for a picture: Command+V belongs to the terminal."""
        source, v = Q.CGEventSourceCreate(Q.kCGEventSourceStatePrivate), key_for("v")
        for key, down in (*(((_SPACE, True), (_SPACE, False)) if space else ()), (59, True), (v, True), (v, False), (59, False)):
            e = Q.CGEventCreateKeyboardEvent(source, key, down)
            Q.CGEventSetFlags(e, Q.kCGEventFlagMaskControl if key == v or key == 59 and down else 0)
            if key == 59:
                Q.CGEventSetType(e, Q.kCGEventFlagsChanged)
            Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceUserData, _OURS)
            Q.CGEventPost(Q.kCGSessionEventTap, e)

    def copy(self, target: dict) -> None:
        self._press(key_for("c"))

    @staticmethod
    def type_out(words: str, stopped=lambda: False) -> bool:
        """Press a key for every character, for windows that refuse a paste, such as remote desktops and virtual machines."""
        source = Q.CGEventSourceCreate(Q.kCGEventSourceStatePrivate)
        for ch in words.replace("\r\n", "\n"):
            if stopped():
                break
            code, shifted = _US.get(ch, (0, False))  # where it is on a US keyboard, for programs that only look at the key
            for down in (True, False):
                e = Q.CGEventCreateKeyboardEvent(source, code, down)
                Q.CGEventSetFlags(e, Q.kCGEventFlagMaskShift if shifted else 0)
                if ch not in "\n\t":
                    Q.CGEventKeyboardSetUnicodeString(e, len(ch.encode("utf-16-le")) // 2, ch)
                Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceUserData, _OURS)
                Q.CGEventPost(Q.kCGSessionEventTap, e)
                time.sleep(0.008)
        return True

    def press_enter(self) -> None:
        self._press(36, command=False)

    def shift_down(self) -> bool:
        return bool(Q.CGEventSourceFlagsState(Q.kCGEventSourceStateCombinedSessionState) & Q.kCGEventFlagMaskShift)

    def _press(self, code: int, command: bool = True) -> None:
        source = Q.CGEventSourceCreate(Q.kCGEventSourceStatePrivate)
        # Command is let go at the end like a real key. Otherwise macOS goes on reporting it as held.
        for key, down in ((code, True), (code, False), *([(55, False)] if command else [])):
            e = Q.CGEventCreateKeyboardEvent(source, key, down)
            Q.CGEventSetFlags(e, Q.kCGEventFlagMaskCommand if command and key == code else 0)
            if key != code:
                Q.CGEventSetType(e, Q.kCGEventFlagsChanged)
            Q.CGEventSetIntegerValueField(e, Q.kCGEventSourceUserData, _OURS)
            Q.CGEventPost(Q.kCGSessionEventTap, e)

    def _window(self, window_id: int):
        view = objc.objc_object(c_void_p=window_id)
        return view.window()

    def overlay(self, window_id: int) -> None:
        win = self._window(window_id)
        win.setLevel_(AppKit.NSStatusWindowLevel)
        win.setHidesOnDeactivate_(False)
        win.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
                                   | AppKit.NSWindowCollectionBehaviorStationary)
        win.setIgnoresMouseEvents_(True)

    def click_through(self, window_id: int, on: bool) -> None:
        self._window(window_id).setIgnoresMouseEvents_(on)
