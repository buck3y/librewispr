"""X11: watch the hotkey globally, know which app has focus, and paste into it.

Keys are observed through XInput2 raw events, so nothing is grabbed and every key keeps working as
usual. Only the hotkey, Escape (while recording) and "some other key was pressed" are acted on; which
other key it was is never looked at, kept or logged. There are two exceptions: right after a dictation, while its own words are being put right
(retouch.py), and Ctrl+V while a new picture is on the clipboard (picture.py).
"""
from __future__ import annotations

import os
import select
import struct
import threading
import time
from collections.abc import Callable
from contextlib import suppress

from Xlib import XK, X, display, error
from Xlib.ext import record, shape, xinput, xtest
from Xlib.protocol import event, rq

from .. import project
from . import ASK_S, stroke

HOTKEYS = {  # keysym name -> label
    "Control_R": "Right Ctrl", "Alt_R": "Right Alt", "Shift_R": "Right Shift", "Super_R": "Right Super", "Caps_Lock": "Caps Lock", "Control_Super": "Ctrl + Super",
    "Menu": "Menu", "Pause": "Pause", "Insert": "Insert", "Scroll_Lock": "Scroll Lock",
    **{f"F{n}": f"F{n}" for n in range(1, 21)},
}
XK.load_keysym_group("xf86")
XK.load_keysym_group("xkb")  # AltGr is in there
XK_PRIMARY = 1  # the predefined atom
_RAW_PRESS, _RAW_RELEASE, _RAW_BUTTON = 13, 14, 15
_TERMINALS = ("ghostty", "terminal", "kitty", "alacritty", "konsole", "wezterm", "tilix", "terminator", "foot", "guake", "tabby", "hyper")
# These paste with Shift+Insert: a terminal in VS Code leaves Ctrl+V to the program in it, and in Emacs and Vim that means something else.
_INSERT = ("xterm", "code", "code-oss", "code - insiders", "vscodium", "codium", "cursor", "windsurf", "devin", "emacs", "gvim")
_DESKTOPS = ("nemo-desktop", "caja-desktop", "xfdesktop", "desktop_window")


def permission() -> str:
    return ""


def ask_permission() -> None:
    pass


def _ignore(*_):
    return 1


def keycode(d, name: str) -> int:
    sym = XK.string_to_keysym(name)
    code = d.keysym_to_keycode(sym)
    if not code and name == "Alt_R":
        code = d.keysym_to_keycode(XK.string_to_keysym("ISO_Level3_Shift"))
    if name == "Caps_Lock" and code and d.keycode_to_keysym(code, 0) != sym:
        return 0  # on this keyboard it changes the language, say, and capitals only come with Shift. Each dictation would change it as well
    return code


def pair(d) -> tuple[set[int], set[int]]:
    """The keys of Ctrl + Super, on either side."""
    return tuple({d.keysym_to_keycode(XK.string_to_keysym(f"{name}_{side}")) for side in "LR"} - {0} for name in ("Control", "Super"))


class _UseXkb(rq.ReplyRequest):
    """The X server's keyboard extension wants to be greeted first. python-xlib doesn't know it."""
    _request = rq.Struct(rq.Card8("opcode"), rq.Opcode(0), rq.RequestLength(), rq.Card16("major"), rq.Card16("minor"))
    _reply = rq.Struct(rq.ReplyCode(), rq.Bool("supported"), rq.Card16("sequence_number"), rq.ReplyLength(), rq.Card16("major"), rq.Card16("minor"), rq.Pad(20))


class _LockModifiers(rq.Request):
    """XkbLatchLockState: whether capitals are on, whatever they were before."""
    _request = rq.Struct(rq.Card8("opcode"), rq.Opcode(5), rq.RequestLength(), rq.Card16("device"), rq.Card8("which"), rq.Card8("on"), rq.Bool("lock_group"), rq.Card8("group"),
                         rq.Card8("latches"), rq.Card8("latched"), rq.Pad(1), rq.Bool("latch_group"), rq.Int16("group_latch"))


_sent: list[tuple[int, int, float]] = []  # what we have pressed ourselves and the watcher hasn't heard of yet: Ctrl + V has a Ctrl too, which isn't the user's


def press(d, kind: int, code: int) -> None:
    """Press a key, or let it go."""
    _sent.append((kind, code, time.monotonic()))
    xtest.fake_input(d, kind, code)


def _pressed_by_us(kind: int, code: int) -> bool:
    """Is this one of those? Each is told once."""
    while _sent and time.monotonic() - _sent[0][2] > 1:
        _sent.pop(0)
    mine = next((s for s in _sent if s[:2] == (kind, code)), None)
    if mine:
        _sent.remove(mine)
    return bool(mine)


_EDITS = {XK.XK_BackSpace: "back", XK.XK_Delete: "delete", XK.XK_Left: "left", XK.XK_Right: "right", XK.XK_Home: "home", XK.XK_End: "end"}
_WHEEL = (4, 5, 6, 7)  # X11 calls each step of it a button. Reading back moves no cursor


class KeyWatcher(threading.Thread):
    """Calls on_key("down" | "up" | "other" | "escape" | "click", time) from its own thread."""
    REPLY, LAST = "Alt", "Alt + Shift + Z"
    key, pair = "", ()        # the setting, and the keys of Ctrl + Super if that's it
    _xkb = 0                  # the number of the keyboard extension
    _kept: list[int] = []     # the other keys that are ours for as long as the dictation key is down
    _extra: list[int] = []    # and with which keys of Ctrl + Super they were asked for: the setting may change before they are given back
    _capitals = False         # what Shift + Caps Lock has chosen, while Caps Lock is the dictation key
    _caps_held = _real = False  # Caps Lock is down, and it went down with Shift

    def __init__(self, hotkey: str, on_key: Callable[[str, float], None]):
        super().__init__(name="sotto-keys", daemon=True)
        self.on_key = on_key
        self.d = display.Display()
        self.root = self.d.screen().root
        self._own = display.Display()  # holds the keyboard for the reply key: whoever holds it isn't told about raw events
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
        self._want_last = self._has_last = False
        self._holding = False  # the reply key is down, and the keyboard is ours
        self._ask = ""  # and that key is only ours once the dictation key has been held for a moment
        self._mods: set[int] = set()  # Ctrl, Shift and Super, as they were when each key was pressed: asked for afterwards, they may have been let go
        self._wake_r, self._wake_w = os.pipe()
        self._running = True
        self.letters: dict[str, str] = {}
        self._follow = False
        self._repeats: Repeats | None = None
        self._pressed_last = 0, ""  # the key, and what it does to a text
        self.on_edit: Callable[[str], None] = lambda key: None
        self.watch_paste = False  # say when somebody pastes by hand: only while a new picture is on the clipboard
        self.touched = 0.0  # when a key or button was last pressed by hand, rather than by a program such as this one
        self._pretend = self._pretenders()
        self.set_hotkey(hotkey)

    def set_hotkey(self, name: str) -> None:
        self.pair = pair(self.d) if name == "Control_Super" else ()
        self.code = 0 if self.pair else keycode(self.d, name)
        parts = [min(p, default=0) for p in self.pair] or [self.code]
        self._mask = sum({1 << n for n, codes in enumerate(self.d.get_modifier_mapping()) for part in parts if part and part in codes})  # how other keys see it while it's held
        if name == "Caps_Lock" and self.key != name:
            self._capitals = False  # from now on Caps Lock is for talking, so they mustn't be on for no visible reason
            self._xkb = self._xkb or self._greet()
            self._lock()
        self.key = name

    def _greet(self) -> int:
        found = self.d.query_extension("XKEYBOARD")
        if not found or not found.present:
            return 0
        _UseXkb(display=self.d.display, opcode=found.major_opcode, major=1, minor=0)
        return found.major_opcode

    def _lock(self) -> None:
        """X11 switches capitals on by itself when Caps Lock is pressed, and nothing can keep it from that. So say what they are to be, right after. Pressing the
        key once more by program would change them back too, but if anything came in between, they would stay on."""
        if self._xkb:
            _LockModifiers(display=self.d.display, opcode=self._xkb, device=0x100, which=X.LockMask, on=X.LockMask if self._capitals else 0,
                           lock_group=0, group=0, latches=0, latched=0, latch_group=0, group_latch=0)
            self.d.flush()

    def _for_capitals(self, pressed: bool, shifts: set[int]) -> bool:
        """Caps Lock went down or up, and it's the dictation key. True if that's about capitals: together with Shift."""
        if pressed and not self._caps_held and self._held(shifts):
            self._real, self._capitals = True, not self._capitals
        self._caps_held = pressed
        self._lock()
        real, self._real = self._real, self._real and pressed
        return real

    def _dictates(self, code: int, pressed: bool) -> bool | None:
        """Is the dictation key held now? None if another key was pressed."""
        if not self.pair:
            return pressed if code == self.code else None
        if not any(code in part for part in self.pair):
            return None
        return pressed and all(code in part or self._held(part) for part in self.pair)

    def _pretenders(self) -> set[int]:
        """The devices that programs press keys and buttons with."""
        try:
            return {i.deviceid for i in self.d.xinput_query_device(xinput.AllDevices).devices if "XTEST" in str(i.name)}
        except (error.XError, AttributeError):
            return set()

    def set_ask(self, sign: str) -> None:
        self._ask = "question" if sign == "?" else sign

    def set_letters(self, letters: dict[str, str]) -> None:
        """{letter: what it does together with the dictation key}, "notes" or "fix"."""
        self.letters = letters

    def follow(self, on: bool) -> None:
        """Say what is pressed, for as long as somebody may be putting our own last words right: see retouch.py."""
        self._follow = on
        if on and not self._repeats:
            self._repeats = Repeats(self._again)
        if self._repeats:
            self._repeats.listen(on)

    def _again(self, code: int) -> None:
        """A key that is held down does the same once more."""
        if self._follow and not self._down and code == self._pressed_last[0]:
            self.on_edit(self._pressed_last[1])

    def _stroke(self, code: int, shift: bool, control: bool) -> str | None:
        """What a key does to a text: one of retouch.EDITS, a letter, or "" for everything else. None for a key like Shift, which does nothing by itself.
        `shift` and `control`: as they were when it was pressed."""
        state = self.root.query_pointer().mask
        caps, third = bool(state & X.LockMask), bool(state & X.Mod5Mask)
        plain = self.d.keycode_to_keysym(code, 0)
        if 0xFFE1 <= plain <= 0xFFEE or plain in (0xFE03, 0xFF7E, 0xFF7F):  # Shift and its kind
            return None
        by_word = control or bool(state & X.Mod1Mask)
        if state & X.Mod4Mask:
            return ""
        if plain in _EDITS:
            return stroke(_EDITS[plain], shift, by_word)
        if by_word:
            return "word_back" if control and plain == XK.XK_w else ""
        sym = self.d.keycode_to_keysym(code, (4 if third else 0) + shift) or plain
        letter = chr(sym) if 0x20 <= sym <= 0xFF else chr(sym - 0x01000000) if 0x01000100 <= sym <= 0x0110FFFF else ""
        return letter.upper() if caps and not shift and letter.isalpha() else letter

    def ignore_for(self, seconds: float) -> None:
        """Our own synthetic paste must not look like the user typing."""
        self._muted_until = time.monotonic() + seconds

    def capture_escape(self, on: bool) -> None:
        """While recording, Escape cancels the dictation and must not also reach the focused app."""
        self._want_escape = on
        self._poke()

    def set_last(self, on: bool) -> None:
        self._want_last = on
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
        # combination is taken. The held hotkey itself is usually a modifier, and that one comes first:
        # someone may press both keys at almost the same moment.
        states = [0, X.ControlMask, X.ShiftMask, X.Mod1Mask, X.Mod4Mask, X.Mod5Mask, *(m | X.ShiftMask for m in (X.ControlMask, X.Mod1Mask, X.Mod4Mask, X.Mod5Mask))]
        if on:
            self._extra = [self._mask, self._mask | X.ShiftMask] if self.pair else []
        states += self._extra
        for held in sorted(states, key=lambda s: s != self._mask):
            for code in codes:
                for lock in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                    if on:
                        self.root.grab_key(code, held | lock, False, X.GrabModeAsync, X.GrabModeAsync, onerror=_ignore)
                    else:
                        self.root.ungrab_key(code, held | lock, onerror=_ignore)
            self.d.flush()
        self.d.sync()

    def _hold(self, on: bool) -> bool:
        """Keep the whole keyboard while the reply key is held. Desktops give Ctrl+Alt+Escape a meaning of their own, such as closing a window, and the
        Enter that allows something must not reach the focused app. It fails when a menu or a lock screen has the keyboard: then there is no reply key."""
        if on and not self._holding:
            self._holding = self._own.screen().root.grab_keyboard(False, X.GrabModeAsync, X.GrabModeAsync, X.CurrentTime) == X.GrabSuccess
        elif not on and self._holding:
            self._holding = False
            self._own.ungrab_keyboard(X.CurrentTime)
            self._own.sync()
            while self._own.pending_events():
                self._own.next_event()
        return self._holding

    def _sync_last(self) -> None:
        if self._want_last != self._has_last:
            self._has_last, code = self._want_last, self.d.keysym_to_keycode(XK.XK_z)
            for lock in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
                if self._has_last:
                    self.root.grab_key(code, X.Mod1Mask | X.ShiftMask | lock, False, X.GrabModeAsync, X.GrabModeAsync, onerror=_ignore)
                else:
                    self.root.ungrab_key(code, X.Mod1Mask | X.ShiftMask | lock, onerror=_ignore)
            self.d.sync()

    def _pressed(self, codes: set[int]) -> bool:
        keys = self.d.query_keymap()
        return any(keys[c // 8] & (1 << (c % 8)) for c in codes)

    def _keep(self, keysyms: list[int]) -> None:
        self._kept = [*self._kept, *keysyms]
        self._grab(keysyms, True)

    def _let_go(self, now: float) -> None:
        """The dictation key is up. First the other keys go back to the apps, and only then does it count as up: Space or a letter must never stay ours."""
        self._hold(False)
        self._grab(self._kept, False)
        self._kept, self._down = [], False
        self.on_key("up", now)

    def _held(self, codes: set[int]) -> bool:
        """Was one of these down when the key was pressed that this is about? Should its release ever have got lost, it doesn't count: then it's up, and nothing more about it is on its way."""
        if not self._mods & codes:
            return False
        if not self._pressed(codes) and not self.d.pending_events():
            self._mods -= codes
            return False
        return True

    def run(self) -> None:
        esc, ask, with_it, shifted = self.d.keysym_to_keycode(XK.XK_Escape), 0, {}, False
        enters = {self.d.keysym_to_keycode(k) for k in (XK.XK_Return, XK.XK_KP_Enter)}
        digits = {self.d.keysym_to_keycode(key + n): str(n) for key in (XK.XK_0, XK.XK_KP_0) for n in range(1, 10)}
        alts = {keycode(self.d, "Alt_R"), self.d.keysym_to_keycode(XK.XK_Alt_L)} - {0}
        shifts = {self.d.keysym_to_keycode(k) for k in (XK.XK_Shift_L, XK.XK_Shift_R)}
        controls, supers = pair(self.d)
        z, z_down = self.d.keysym_to_keycode(XK.XK_z), False
        v, insert = self.d.keysym_to_keycode(XK.XK_v), self.d.keysym_to_keycode(XK.XK_Insert)
        due = None  # when the key for asking becomes ours. Another key before that, and it stays the app's
        while self._running:
            if not self.d.pending_events():
                if due and time.monotonic() >= due:
                    due = None
                    self._keep([ask])
                    with_it[self.d.keysym_to_keycode(ask)] = "ask"
                    continue
                lost = self._down and not all(self._pressed(part) for part in self.pair or ({self.code},))  # its release was never told, or another key was chosen meanwhile
                if self.d.pending_events():  # these came while that was asked, and select() doesn't know of them
                    continue
                if lost:
                    self._let_go(time.monotonic())
                    due = None
                    continue
                ready, _, _ = select.select([self.d.fileno(), self._wake_r], [], [], max(0, due - time.monotonic()) if due else 0.3 if self._down else None)
                if self._wake_r in ready:
                    os.read(self._wake_r, 64)
                    self._sync_escape()
                    self._sync_last()
                    continue
            if not self.d.pending_events():
                continue
            ev = self.d.next_event()
            kind = getattr(ev, "evtype", None)
            by_hand = False
            if kind in (_RAW_BUTTON, _RAW_PRESS, _RAW_RELEASE):
                by_hand = bool(self._pretend) and struct.unpack("=HIIH", bytes(ev._data["data"])[:12])[3] not in self._pretend
                self.touched = time.monotonic() if by_hand and kind != _RAW_RELEASE else self.touched
            if kind == _RAW_BUTTON:
                if struct.unpack("=HII", bytes(ev._data["data"])[:10])[2] not in _WHEEL:
                    self.on_key("click", time.monotonic())
                continue
            if ev.type == X.KeyRelease and not self._pressed({ev.detail}):  # while a key that is kept from other apps is down, there are no raw events, not even for the dictation key: this is all that tells when one comes up. Holding it down says so again and again
                kind, code = _RAW_RELEASE, ev.detail
            elif kind not in (_RAW_PRESS, _RAW_RELEASE):
                continue
            else:
                code = struct.unpack("=HII", bytes(ev._data["data"])[:10])[2]
            now = time.monotonic()
            ours = not by_hand and _pressed_by_us(X.KeyPress if kind == _RAW_PRESS else X.KeyRelease, code)
            if code in shifts:
                shifted = kind == _RAW_PRESS
            if code == z:
                again, z_down = z_down, kind == _RAW_PRESS
                if z_down and self._has_last and self._pressed(alts) and self._pressed(shifts) and not self._pressed(controls):
                    if not again:
                        self.on_key("last", now)
                    continue
            if not ours and (code in controls or code in shifts or code in supers):
                (self._mods.add if kind == _RAW_PRESS else self._mods.discard)(code)
            if self.watch_paste and kind == _RAW_PRESS and code in (v, insert) and (by_hand or now >= self._muted_until) and self._mods & (controls if code == v else shifts):
                self.on_key("pasted", now)
            if code == self.code and self.key == "Caps_Lock" and self._for_capitals(kind == _RAW_PRESS, shifts):
                continue
            down = None if ours else self._dictates(code, kind == _RAW_PRESS)
            if down is not None:
                if down == self._down:  # raw events can repeat while held
                    continue
                due = None
                if not down:
                    self._let_go(now)
                    continue
                self._down = True
                if self._pressed(alts - {self.code}):
                    if self._hold(True):
                        self.on_key("reply", now)
                    continue
                letters = {k: what for letter, what in self.letters.items() if letter and self.d.keysym_to_keycode(k := XK.string_to_keysym(letter))}
                ask = XK.string_to_keysym(self._ask) if self._ask else 0  # wherever ? is on this keyboard
                ask = ask if ask and self.d.keysym_to_keycode(ask) and ask not in letters else 0
                with_it = {self.d.keysym_to_keycode(k): what for k, what in {XK.XK_space: "space", **letters}.items()}
                due = now + ASK_S if ask else None
                self._keep([XK.XK_space, *letters])  # only while the hotkey is held
                self.on_key("down", now)
            elif kind == _RAW_PRESS and self._down and code in alts:
                self.on_key("reply" if self._hold(True) else "other", now)
            elif kind == _RAW_PRESS and self._holding and (code in enters or code in digits):
                self.on_key(digits.get(code, "enter"), now)
            elif kind == _RAW_PRESS and code == esc and self._has_escape:  # never one of our own keys
                self.on_key("escape", now)
            elif kind == _RAW_PRESS and (by_hand or now >= self._muted_until):
                what = with_it.get(code) if self._down and not self._holding else None
                due = due if code in shifts else None
                self.on_key("choose" if what == "notes" and shifted else what if what
                            else "shift" if code in shifts else "other", now)
                if self._follow and not what and not self._down and (done := self._stroke(code, bool(self._mods & shifts), bool(self._mods & controls))) is not None:
                    self._pressed_last = code, done
                    self.on_edit(done)


class Repeats(threading.Thread):
    """Somebody holds Backspace down, and raw events only tell that it was pressed. How often it counted is known to the RECORD extension, which is asked only while keys are followed."""

    def __init__(self, again: Callable[[int], None]):
        super().__init__(name="sotto-repeats", daemon=True)
        self.again, self.down, self.wanted = again, set(), threading.Event()
        self.d = self.context = None
        with suppress(error.DisplayError, error.XError, error.ConnectionClosedError, AttributeError, OSError):  # a server without it: then only the first press counts
            self.d, self.stopper = display.Display(), display.Display()
            nothing = {k: (0, 0) for k in ("core_requests", "core_replies", "delivered_events", "errors")}
            self.context = self.d.record_create_context(0, [record.AllClients], [{**nothing, "ext_requests": (0, 0, 0, 0), "ext_replies": (0, 0, 0, 0),
                                                                                   "device_events": (X.KeyPress, X.KeyRelease), "client_started": False, "client_died": False}])
            self.start()

    def listen(self, on: bool) -> None:
        if on == self.wanted.is_set() or self.context is None:
            return
        if on:
            return self.wanted.set()
        self.wanted.clear()
        with suppress(error.XError, error.ConnectionClosedError, OSError):
            self.stopper.record_disable_context(self.context)
            self.stopper.flush()

    def run(self) -> None:
        with suppress(error.XError, error.ConnectionClosedError, OSError):
            while self.wanted.wait():
                self.down.clear()
                self.d.record_enable_context(self.context, self._heard)  # comes back when it's disabled

    def _heard(self, reply) -> None:
        data = b"" if reply.category != record.FromServer or reply.client_swapped else reply.data
        while len(data):
            ev, data = rq.EventField(None).parse_binary_value(data, self.d.display, None, None)
            self.told(ev.type, ev.detail)

    def told(self, kind: int, code: int) -> None:
        if kind == X.KeyRelease:
            self.down.discard(code)
        elif code in self.down:
            self.again(code)
        else:
            self.down.add(code)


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


_PICTURES = ("audio/x-riff", "application/ico", "text/ico")  # what GTK also calls a WebP and an icon


def worth_keeping(names: list[str]) -> list[str]:
    """What apps say they can give, most important first, without the many other forms of the same text or picture."""
    text = next((n for n in ("UTF8_STRING", "text/plain;charset=utf-8", "text/plain", "STRING") if n in names), None)
    picture = next((n for n in ("image/png", *names) if n in names and n.startswith("image/") and "svg" not in n), None)
    rest = [n for n in names if ("/" in n or n == "x-kde-passwordManagerHint") and not n.startswith("text/plain") and (not n.startswith("image/") or "svg" in n)
            and n not in _PICTURES]
    return [n for n in (text, *sorted(rest, key=lambda n: n not in ("x-kde-passwordManagerHint", "text/uri-list", "text/html")), picture) if n]


def read_clipboard(found: dict[str, bytes], until: float, which: str = "CLIPBOARD") -> bool:
    """Fill `found` with what the user has copied, until that moment. True if that was all of it. With "PRIMARY", the text that is highlighted.

    The app it was copied in hands it over piece by piece, when asked. Some take seconds over a large picture, and one that hangs never
    answers, so this has a connection of its own and is run in a thread."""
    d = display.Display()
    try:
        w = d.screen().root.create_window(-9, -9, 1, 1, 0, X.CopyFromParent, event_mask=X.PropertyChangeMask)
        board, slot, bit_by_bit = (d.intern_atom(n) for n in (which, "SOTTO", "INCR"))

        def wait(kind: int):
            while True:
                while d.pending_events():
                    ev = d.next_event()
                    if ev.type == kind and (kind == X.SelectionNotify or ev.state == X.PropertyNewValue):
                        return ev
                left = until - time.monotonic()
                if left <= 0 or not select.select([d.fileno()], [], [], left)[0]:
                    raise TimeoutError

        def take():
            p = w.get_full_property(slot, X.AnyPropertyType, 1 << 18)
            w.delete_property(slot)
            d.flush()
            return p

        def ask(name: str):
            w.convert_selection(board, d.intern_atom(name), slot, X.CurrentTime)
            d.flush()
            p = take() if wait(X.SelectionNotify).property else None
            if p is None or p.property_type != bit_by_bit:
                return p.value if p else b""
            parts = []
            while wait(X.PropertyNotify) and (p := take()) is not None and len(p.value):
                parts.append(bytes(p.value))
            return b"".join(parts)

        for name in worth_keeping([d.get_atom_name(a) for a in ask("TARGETS")]) if which == "CLIPBOARD" else ["UTF8_STRING"]:
            value = ask(name)
            if isinstance(value, bytes) and value:
                found[name] = value
        return True
    except (TimeoutError, error.XError, error.ConnectionClosedError, OSError):
        return False
    finally:
        d.close()


def _caught_up(d, longest: float = 3.0) -> None:
    """Wait until the window in front has dealt with every key so far. Window managers ask apps the same to find out whether they hang, and the answer comes in its turn."""
    root, ping = d.screen().root, d.intern_atom("_NET_WM_PING")
    try:
        p = root.get_full_property(d.intern_atom("_NET_ACTIVE_WINDOW"), X.AnyPropertyType)
        w = d.create_resource_object("window", p.value[0])
        if ping not in w.get_wm_protocols():
            return time.sleep(1)
        root.change_attributes(event_mask=X.SubstructureNotifyMask | X.StructureNotifyMask)  # Qt answers with the second, GTK with the first
        stamp = int(time.monotonic() * 1000) & 0x7FFFFFFF
        w.send_event(event.ClientMessage(window=w, client_type=d.intern_atom("WM_PROTOCOLS"), data=(32, [ping, stamp, w.id, 0, 0])))
        d.flush()
        end = time.monotonic() + longest
        while time.monotonic() < end:
            if not d.pending_events():
                select.select([d.fileno()], [], [], 0.05)
                continue
            e = d.next_event()
            if e.type & 0x7F == X.ClientMessage and list(e.data[1][:2]) == [ping, stamp]:
                break
        root.change_attributes(event_mask=0)
    except (error.XError, AttributeError, IndexError, TypeError):
        time.sleep(1)
    return None


def type_out(words: str, stopped=lambda: False) -> bool:
    """Press a key for every character, for windows that refuse a paste: remote desktops and the consoles of virtual machines.

    Such a window passes on which key was pressed, so the real one is used wherever the keyboard has it. For anything else, keys that have
    no meaning get one for a while. Takes about a second for 60 characters, on a connection of its own."""
    d = display.Display()
    lent: dict[int, int] = {}  # what such a key means now -> the key
    changed: set[int] = set()
    try:
        first = d.display.info.min_keycode
        table = d.get_keyboard_mapping(first, d.display.info.max_keycode - first + 1)
        width, state = len(table[0]), d.screen().root.query_pointer().mask
        layout = 2 * (state >> 13 & 1)  # the second of two keyboard layouts may be the one in use
        where: dict[int, tuple[int, int]] = {}
        for extra in (False, True):  # keys that every keyboard has come first. The brackets of a number pad, say, mean nothing to a remote computer
            for level in (0, 1, 4, 5):  # plain, Shift, AltGr, both: how a core mapping lists a layout
                for i, syms in enumerate(table):
                    if level + layout < width and syms[level + layout] and (first + i >= 94) == extra:
                        where.setdefault(syms[level + layout], (first + i, level))
        shift, alt = d.keysym_to_keycode(XK.XK_Shift_L), d.keysym_to_keycode(XK.string_to_keysym("ISO_Level3_Shift"))
        spare = [first + i for i, syms in reversed(list(enumerate(table))) if not any(syms)][:24]
        caps = state & X.LockMask

        def stroke(code: int, *held: int) -> None:
            for c, kind in [*((h, X.KeyPress) for h in held), (code, X.KeyPress), (code, X.KeyRelease), *((h, X.KeyRelease) for h in reversed(held))]:
                press(d, kind, c)
            d.sync()
            time.sleep(0.014)

        def lend(syms: list[int]) -> None:
            """As many as there are keys, at once: a slow app looks up what a key means only when it gets to it, and by then it mustn't mean something else."""
            if lent:
                _caught_up(d)
            codes = dict(zip(dict.fromkeys(syms), spare))
            changed.update(codes.values())
            for sym, code in codes.items():
                d.change_keyboard_mapping(code, [[sym] * width])
            d.sync()
            lent.clear()
            lent.update(codes)
            time.sleep(0.12)  # apps have to hear about it first
        words = words.replace("\r\n", "\n")
        syms = [{"\n": XK.XK_Return, "\t": XK.XK_Tab}.get(ch, ord(ch) if ord(ch) < 256 else 0x1000000 | ord(ch)) for ch in words]
        there = {sym for sym, (_, level) in where.items() if level < 4 or alt}
        for i, sym in enumerate(syms):
            if stopped():
                break
            code, level = where.get(sym, (0, 0))
            if sym in there:
                shifted = bool(level % 4) != bool(caps and words[i].isalpha())
                stroke(code, *([alt] if level >= 4 else []), *([shift] if shifted else []))
            elif spare:
                if sym not in lent:
                    lend([s for s in syms[i:] if s not in there])
                stroke(lent[sym])
            else:
                return False
        return True
    except error.XError:
        return False
    finally:
        if changed:
            _caught_up(d)
            for code in changed:
                d.change_keyboard_mapping(code, [[0] * width])
            d.sync()
        d.close()


def _at_once(left: str) -> int:
    """How many presses of Shift+Left surely go over as many characters, before looking again. For emoji and the like, apps differ, so there it's one."""
    n = 0
    while n < min(40, len(left)) and (left[-1 - n].isalnum() and ord(left[-1 - n]) < 0x3000 or left[-1 - n] in " .,;:!?'\"()-/&%€$£@#+=*_–—…’‘“”"):
        n += 1
    return max(1, n)


def swap(words: str, target: dict, stopped, done) -> None:
    """Highlight exactly these words, which end at the cursor, and paste over them. done(when), or done(0) if anything was other than expected.

    What is highlighted can be read here without copying: X11 has a selection of its own for it. So the first key, one Shift+Left, already shows
    whether this is a text box, and whether our own last character is what stands before the cursor. If not, that one key is taken back, and
    nothing else happens. The rest goes in steps. Each has to have arrived, and to be what was typed, before the next, and right before each one
    the window has to be in front. For a thread.

    Never grab the X server here, to make sure that nothing comes between looking and pressing: if the main thread is waiting for the server at that
    moment, it keeps Python's lock, this thread can't let go of the server any more, and the whole screen stands still.

    Whoever types at that very moment types over what is highlighted, so it has to be over quickly, and `stopped` says when a key was pressed by
    hand. Holding the real keyboards still for as long would be possible (XIGrabDevice), but it brought the X server down in a test."""
    d = display.Display()
    root, active = d.screen().root, d.intern_atom("_NET_ACTIVE_WINDOW")
    codes = {n: d.keysym_to_keycode(XK.string_to_keysym(n)) for n in ("Left", "Right", "Shift_L", "Control_L", "v")}
    slot, utf8 = d.intern_atom("SOTTO"), d.intern_atom("UTF8_STRING")
    w = root.create_window(-9, -9, 1, 1, 0, X.CopyFromParent)
    focus = 0

    def in_front() -> bool:
        """Is it still the same window, and in it the same place, that keys go to?"""
        nonlocal focus
        p, now = root.get_full_property(active, X.AnyPropertyType), d.get_input_focus().focus
        if not (p and p.value and p.value[0] == target["window"]) or isinstance(now, int):
            return False
        if not focus:
            up = now
            while up and up != root and up.id != target["window"]:
                up = up.query_tree().parent
            focus = now.id if up and up != root else 0
        return now.id == focus

    def tap(name: str, times: int, *with_it: str) -> bool:
        if stopped() or not in_front():
            return False
        for h in with_it:
            press(d, X.KeyPress, codes[h])
        for _ in range(times):
            press(d, X.KeyPress, codes[name])
            press(d, X.KeyRelease, codes[name])
        for h in reversed(with_it):
            press(d, X.KeyRelease, codes[h])
        d.sync()
        return True

    def highlighted() -> str:
        w.convert_selection(XK_PRIMARY, utf8, slot, X.CurrentTime)
        d.flush()
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            while d.pending_events():
                ev = d.next_event()
                if ev.type == X.SelectionNotify:
                    p = w.get_full_property(slot, X.AnyPropertyType, 1 << 18) if ev.property else None
                    return p.value.decode("utf-8", "replace") if p and isinstance(p.value, bytes) else ""
            select.select([d.fileno()], [], [], max(0.0, end - time.monotonic()))
        return ""

    def tell(when: float) -> None:
        nonlocal done
        done, tell_it = None, done
        if tell_it:
            tell_it(when)

    try:
        end = time.monotonic() + 1.5
        while any(d.query_keymap()):  # with a key down, ours would mean something else
            if time.monotonic() > end:
                return
            time.sleep(0.01)
        w.set_selection_owner(XK_PRIMARY, X.CurrentTime)  # so that it's plain to see when the app takes it
        got, steps = "", 0
        while got != words:
            n = _at_once(words[:len(words) - len(got)]) if got else 1
            if not tap("Left", n, "Shift_L"):
                break
            steps += 1
            before, whole, end = got, words[len(words) - len(got) - n:], time.monotonic() + (0.5 if not got else 0.8)
            while time.monotonic() < end:
                got = highlighted().replace("\u00a0", " ") if d.get_selection_owner(XK_PRIMARY) != w else ""
                if not words.endswith(got) or got and (got != before if n == 1 else got == whole):
                    break  # it isn't what was typed, or it has all arrived
                time.sleep(0.0005)
            else:
                break
            if not words.endswith(got):
                break
        now = time.monotonic()
        if got == words and tap("v", 1, "Control_L"):
            tell(now)
            return
        # Take it back: one key too many by one the other way. After that, an arrow without Shift goes to where the cursor was. If another window
        # has come to the front, as soon as this one is back, or the next letter somebody types there would replace what is highlighted.
        end, back = time.monotonic() + 60, ["Shift_L"] if steps == 1 else []
        while steps and not tap("Right", 1, *back) and not stopped() and time.monotonic() < end:
            tell(0.0)
            time.sleep(0.02)
    except (error.XError, error.ConnectionClosedError, OSError, TypeError, ValueError):
        pass
    finally:
        with suppress(error.XError, error.ConnectionClosedError, OSError, ValueError):
            w.destroy()
            d.close()
        tell(0.0)


class Desktop:
    """Focus queries and synthetic paste. Use from one thread."""

    swap = staticmethod(swap)

    sees_windows = True  # can other windows be looked at here?

    @staticmethod
    def type_out(words: str, stopped=lambda: False) -> bool:
        return type_out(words, stopped)

    def __init__(self):
        self.d = display.Display()
        self.root = self.d.screen().root
        self._active = self.d.intern_atom("_NET_ACTIVE_WINDOW")
        self._name = self.d.intern_atom("_NET_WM_NAME")
        self._camera = None
        self._cut = False  # the pill's window is reduced to what can be seen of it
        self._asker, self._asked = None, 0
        self._waiting: dict[int, float] = {}  # questions that are open, and when the answers came
        self._answering: set[str] = set()     # the programs that answer
        self._silent: set[str] = set()        # and those that didn't, the last time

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
            return {"class": cls[1], "title": str(title), "terminal": any(n in joined for n in _TERMINALS), "xterm": "xterm" in joined, "insert": "xterm" in joined or any(c.lower() in _INSERT for c in cls),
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
        """Where a window is on the screen, with its title bar, in the screen's own pixels: {"rect", "shown", "elsewhere"}. None once it's closed.
        `elsewhere`: on another workspace, but not put away."""
        w = self.d.create_resource_object("window", window)

        def numbers(who, name: str) -> list[int]:
            p = who.get_full_property(self.d.intern_atom(name), X.AnyPropertyType)
            return [int(v) for v in p.value] if p else []
        try:
            size, at = w.get_geometry(), self.root.translate_coords(w, 0, 0)
            left, right, top, bottom = (numbers(w, "_NET_FRAME_EXTENTS") + [0] * 4)[:4]
            a, b, c, d = (numbers(w, "_GTK_FRAME_EXTENTS") + [0] * 4)[:4]  # the shadow some apps draw themselves
            state, desk, now = numbers(w, "_NET_WM_STATE"), numbers(w, "_NET_WM_DESKTOP"), numbers(self.root, "_NET_CURRENT_DESKTOP")
            open_ = w.get_attributes().map_state == X.IsViewable and self.d.intern_atom("_NET_WM_STATE_HIDDEN") not in state
            here = not desk or not now or desk[0] in (now[0], 0xFFFFFFFF)
        except (error.XError, AttributeError):
            return None
        return {"rect": (at.x - left + a, at.y - top + c, size.width + left + right - a - b, size.height + top + bottom - c - d), "shown": open_ and here, "elsewhere": open_ and not here}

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

    def ping(self, target: dict):
        """Ask the program in front whether it's awake, the way window managers do. It answers in turn, so by then it has seen everything that came before,
        such as a new clipboard. Returns what tells when the answer came, 0.0 until then. None if this window can't be asked.
        Some say that they answer, and don't: see answers()."""
        try:
            d = self._asker = self._asker or display.Display()  # a connection of its own: these answers must not get lost among others
            w, root, kind, ping = d.create_resource_object("window", target["window"]), d.screen().root, d.intern_atom("WM_PROTOCOLS"), d.intern_atom("_NET_WM_PING")
            knows = w.get_full_property(kind, X.AnyPropertyType)
            if not knows or ping not in knows.value:
                return None
            self._asked = self._asked % 0xFFFF + 1
            number = 0x4C570000 + self._asked  # the window manager asks the same question, with the time in this place
            root.change_attributes(event_mask=X.SubstructureNotifyMask | X.StructureNotifyMask)  # Qt answers with the second, GTK with the first
            w.send_event(event.ClientMessage(window=w, client_type=kind, data=(32, [ping, number, w.id, 0, 0])), onerror=error.CatchError(error.BadWindow))
            d.flush()
        except (error.XError, error.ConnectionClosedError, KeyError, TypeError):
            return None
        self._waiting[number] = 0.0

        def answered(last: bool = False) -> float:
            """`last`: nobody asks again."""
            try:
                while d.pending_events():
                    e = d.next_event()
                    if e.type == X.ClientMessage and e.client_type == kind and e.data[1][1] in self._waiting:
                        self._waiting[e.data[1][1]] = time.monotonic()
                came = self._waiting.get(number, 0.0)
                if came:
                    self._answering.add(target["class"])
                    self._silent.discard(target["class"])
                elif last:
                    self._silent.add(target["class"])
                if came or last:
                    self._waiting.pop(number, None)
                    if not self._waiting:  # nothing more to listen to
                        root.change_attributes(event_mask=X.NoEventMask)
                        d.flush()
                    answered.came = came or answered.came
            except (error.XError, error.ConnectionClosedError):
                self._asker = None
                answered.came = answered.came or time.monotonic()
            return answered.came
        answered.came = 0.0
        return answered

    def answers(self, target: dict) -> bool:
        """Has this program ever answered? Then it's busy if it doesn't."""
        return target["class"] in self._answering

    def silent(self, target: dict) -> bool:
        """It has never answered, so there's no use in waiting for that."""
        return target["class"] in self._silent and not self.answers(target)

    def modifiers_down(self) -> bool:
        return bool(self.root.query_pointer().mask & (X.ShiftMask | X.ControlMask | X.Mod1Mask | X.Mod4Mask))

    def key_down(self, name: str) -> bool:
        keys = self.d.query_keymap()
        return all(any(keys[c // 8] & (1 << (c % 8)) for c in part) for part in (pair(self.d) if name == "Control_Super" else ({keycode(self.d, name)},)))

    read_clipboard = staticmethod(read_clipboard)

    def clipboard_serial(self) -> int:
        return 0  # X11 has no counter; Qt knows who owns the clipboard

    def clicked(self) -> bool:
        return False  # KeyWatcher reports clicks

    def overlay(self, window_id: int) -> None:
        pass  # the pill already bypasses the window manager

    def paste(self, target: dict) -> None:
        """Ctrl+V, or Ctrl+Shift+V in terminals. The text must already be on the clipboard."""
        self._chord(["Shift_L", "Insert"] if target.get("insert") else ["Control_L", *(["Shift_L"] if target.get("terminal") else []), "v"])

    @staticmethod
    def in_front(target: dict) -> list[dict[int, str]]:
        """What runs in the foreground of a terminal's window: see project.in_front."""
        return project.in_front(target["pid"]) if target.get("terminal") and target.get("pid") else []

    def paste_picture(self, target: dict, space: bool = False) -> None:
        """The keys that coding agents have for a picture. What they do in other programs is something else: see picture.py."""
        if space:
            self._chord(["space"])
        self._chord(["Control_L", "v"])

    def copy(self, target: dict) -> None:
        self._chord(["Control_L", *(["Shift_L"] if target.get("terminal") else []), "c"])

    def press_enter(self) -> None:
        self._chord(["Return"])

    def to_front(self, window_id: int) -> None:
        """Give a window the keyboard. Asked for the way a taskbar does it, because window managers refuse it to a program nobody has used just now."""
        w = self.d.create_resource_object("window", window_id)
        self.root.send_event(event.ClientMessage(window=w, client_type=self._active, data=(32, [2, X.CurrentTime, 0, 0, 0])),
                             event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        self.d.sync()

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
            press(self.d, X.KeyPress, c)
        for c in reversed(codes):
            press(self.d, X.KeyRelease, c)
        self.d.sync()

    def click_region(self, window_id: int, rects: list[tuple[int, int, int, int]]) -> None:
        """Only these parts of a window take the mouse; everywhere else, clicks fall through. Without a compositor, the rest of it would be a
        black box on top of other apps, so there it's cut off."""
        w = self.d.create_resource_object("window", window_id)
        parts = [{"x": x, "y": y, "width": max(1, a), "height": max(1, b)} for x, y, a, b in rects]
        cut = not self.composited()
        for kind in (shape.SK.Input, *([shape.SK.Bounding] if cut else [])):
            w.shape_rectangles(shape.SO.Set, kind, X.Unsorted, 0, 0, parts)
        if self._cut and not cut:  # a compositor has been started since
            w.shape_mask(shape.SO.Set, shape.SK.Bounding, 0, 0, X.NONE)
        self._cut = cut
        self.d.sync()
