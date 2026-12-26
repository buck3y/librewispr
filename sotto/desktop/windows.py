"""Windows: a low-level keyboard hook, SendInput for paste. Plain ctypes, no extra packages."""
from __future__ import annotations

import ctypes
import math
import threading
import time
from collections.abc import Callable
from ctypes import wintypes as w
from pathlib import PureWindowsPath

from ..debug import log
from . import ASK_S, stroke

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

HOTKEYS = {
    "Control_R": "Right Ctrl", "Alt_R": "Right Alt", "Shift_R": "Right Shift", "Caps_Lock": "Caps Lock", "Control_Super": "Ctrl + Win", "Menu": "Menu", "Pause": "Pause",
    "Insert": "Insert", "Scroll_Lock": "Scroll Lock", **{f"F{n}": f"F{n}" for n in range(1, 25)},
}
_CAPS, _PAIR = 0x14, ((0xA2, 0xA3), (0x5B, 0x5C))  # and the keys of Ctrl + Win, on either side
_VK = {"Control_R": 0xA3, "Alt_R": 0xA5, "Shift_R": 0xA1, "Caps_Lock": _CAPS, "Menu": 0x5D, "Pause": 0x13, "Insert": 0x2D, "Scroll_Lock": 0x91,
       **{f"F{n}": 0x6F + n for n in range(1, 25)}}
_KEPT = {vk for name, vk in _VK.items() if name not in ("Control_R", "Alt_R", "Shift_R")}  # these do something by themselves, so as the dictation key they don't reach the program in front
_ESC, _SPACE, _ALTS = 0x1B, 0x20, (0xA4, 0xA5)
_WITH_REPLY = {0x0D: "enter", **{first + n: str(n) for first in (0x30, 0x60) for n in range(1, 10)}}  # both rows of digits
_OURS = 0x50770  # marks our own synthetic keys, so they aren't taken for the user typing
_LRESULT = ctypes.c_ssize_t
_LOOK_S, _RENEW_S = 2, 15  # how often to look whether the hook has to be set again, and how long no key may have come through for that
_ULONG_PTR = ctypes.c_size_t


class _KBD(ctypes.Structure):
    _fields_ = [("vk", w.DWORD), ("scan", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", _ULONG_PTR)]


class _KeyInput(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", _ULONG_PTR)]


class _MouseInput(ctypes.Structure):  # only here to give the union its real size
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", _ULONG_PTR)]


class _Union(ctypes.Union):
    _fields_ = [("ki", _KeyInput), ("mi", _MouseInput)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _Union)]


_HOOKPROC = ctypes.WINFUNCTYPE(_LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, w.HINSTANCE, w.DWORD]
user32.SetWindowsHookExW.restype = w.HHOOK
user32.CallNextHookEx.argtypes = [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]
user32.CallNextHookEx.restype = _LRESULT
user32.UnhookWindowsHookEx.argtypes = [w.HHOOK]
user32.SetTimer.argtypes, user32.SetTimer.restype = [w.HWND, _ULONG_PTR, w.UINT, ctypes.c_void_p], _ULONG_PTR
user32.KillTimer.argtypes = [w.HWND, _ULONG_PTR]
user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.GetForegroundWindow.restype = w.HWND
user32.GetKeyboardLayout.restype = ctypes.c_void_p
user32.IsWindow.argtypes = user32.IsWindowVisible.argtypes = user32.IsIconic.argtypes = [ctypes.c_void_p]
user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.GetAsyncKeyState.restype = user32.GetKeyState.restype = user32.VkKeyScanExW.restype = ctypes.c_short
user32.GetKeyboardLayout.argtypes, user32.GetKeyboardLayout.restype = [w.DWORD], ctypes.c_void_p
user32.VkKeyScanExW.argtypes = [w.WCHAR, ctypes.c_void_p]
user32.MapVirtualKeyExW.argtypes, user32.MapVirtualKeyExW.restype = [w.UINT, w.UINT, ctypes.c_void_p], w.UINT
user32.GetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = _LRESULT
user32.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, _LRESULT]
user32.SetWindowLongPtrW.restype = _LRESULT
kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.GetModuleHandleW.restype = w.HMODULE
kernel32.OpenProcess.restype = w.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.CreateToolhelp32Snapshot.argtypes, kernel32.CreateToolhelp32Snapshot.restype = [w.DWORD, w.DWORD], w.HANDLE
kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [w.HANDLE, ctypes.c_void_p]


def permission() -> str:
    return ""


def ask_permission() -> None:
    pass


def send_keys(events: list[tuple[int, bool]], tag: int = _OURS) -> None:
    """[(virtual key, pressed)]"""
    arr = (INPUT * len(events))()
    for slot, (vk, down) in zip(arr, events):
        extended = 1 if vk in (0xA3, 0xA5, 0x2D, 0x5D) else 0
        slot.type = 1
        slot.u.ki = _KeyInput(vk, 0, extended | (0 if down else 2), 0, tag)
    user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))


def _is_down(*keys: int) -> bool:
    """Is one of these held? Not for a key that a hook keeps from Windows, nor for the one that a hook is being told about."""
    return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in keys)


_now: dict = {"keys": None}  # the running watcher, for Desktop.key_down()


class KeyWatcher(threading.Thread):
    REPLY, LAST = "Alt", "Alt + Shift + Z"
    key = ""

    def __init__(self, hotkey: str, on_key: Callable[[str, float], None]):
        super().__init__(name="sotto-keys", daemon=True)
        self.on_key = on_key
        self._escape = self._down = self._reply = self._last = False
        self._swallowed: set[int] = set()  # keys whose release must be swallowed too
        self._thread_id = 0
        self._hook = None
        self._repeated = 0.0  # when the dictation key last repeated itself, as a held key does until another one is pressed
        self._real = 0.0      # when Caps Lock was last heard of, if it went down together with Shift
        self._capitals = False  # what Shift + Caps Lock has chosen, while Caps Lock is the dictation key
        self._check = 0         # the timer after which that is compared with what Windows says
        self._seen = self._looked = 0.0  # when a key last came through, and the time of day at the last look
        self._ready = threading.Event()
        self._ask = 0
        self._since = math.inf  # when the dictation key went down, if no other key was pressed after it
        self._letters: dict[int, str] = {}
        self._follow = False
        self.watch_paste = False  # say when somebody pastes by hand: only while a new picture is on the clipboard
        self.on_edit: Callable[[str], None] = lambda key: None
        self.set_hotkey(hotkey)
        _now["keys"] = self

    def set_hotkey(self, name: str) -> None:
        self.pair = name == "Control_Super"
        self.code = 0 if self.pair else _VK.get(name, _VK["Control_R"])
        self._down, self._repeated = False, 0.0
        if self.code == _CAPS and self.key != name and user32.GetKeyState(_CAPS) & 1:
            send_keys([(_CAPS, True), (_CAPS, False)])  # from now on it's for talking, so capitals mustn't be on for no visible reason
        self._capitals = False
        self.key = name

    def held(self) -> bool:
        """Is the dictation key down? Windows can't say that of one that is kept from it, because it never hears about it. Should its release have got lost, the key has stopped
        repeating itself. Keys that programs press never do that, so it only counts for one that has."""
        return self._down and not (self._repeated and time.monotonic() - self._repeated > 2)

    def _dictation(self, vk: int, down: bool, now: float) -> bool:
        """The dictation key goes down or up, or one of the two. True to keep it from Windows, or Caps Lock would switch capitals on, and Menu open one."""
        kept = self.code in _KEPT
        if self.code == _CAPS:
            if down and not self._down and now - self._real > 1.5:  # it isn't repeating itself
                self._real = now if _is_down(0x10) else 0.0
                self._capitals ^= self._real > 0
            if self._real:  # with Shift, it does what it always did
                self._real = now if down else 0.0
                return False
            if not down:
                self._check = user32.SetTimer(None, self._check, 150, None)
        if self.pair:
            down = down and all(vk in part or _is_down(*part) for part in _PAIR)
        if down == self._down:  # holding a key repeats it
            self._repeated = now if down else 0.0
            return kept
        self._down, self._since, self._repeated = down, now, 0.0
        self._reply = down and _is_down(*(alt for alt in _ALTS if alt != self.code))
        if down and self.pair or self.code == _VK["Alt_R"]:
            send_keys([(0xE8, True), (0xE8, False)])  # a key without a meaning. After Win alone, the Start menu would open, and after Alt alone the menu of the program in front, which would then get our Ctrl+V. For Alt both times: Microsoft doesn't say whether it comes before or after the key that is being told
        self.on_key("reply" if self._reply else "down" if down else "up", now)
        return kept

    def set_ask(self, sign: str) -> None:
        self._ask = user32.VkKeyScanW(ord(sign)) & 0xFF if sign else 0  # wherever it is on this keyboard

    def set_letters(self, letters: dict[str, str]) -> None:
        """{letter: what it does together with the dictation key}, "notes" or "fix"."""
        self._letters = {ord(k.upper()): what for k, what in letters.items() if k}

    def follow(self, on: bool) -> None:
        """Say what is pressed, for as long as somebody may be putting our own last words right: see retouch.py."""
        self._follow = on

    def _stroke(self, k: _KBD) -> str | None:
        """What a key does to a text: one of retouch.EDITS, a letter, or "" for everything else. None for a key like Shift, which does nothing by itself."""
        if k.vk in (0x10, 0x11, 0x12, 0x14, 0x5B, 0x5C, *range(0xA0, 0xA6)):
            return None
        shift, control, alt, win = (bool(user32.GetAsyncKeyState(vk) & 0x8000) for vk in (0x10, 0x11, 0x12, 0x5B))
        if win:
            return ""
        what = {0x08: "back", 0x2E: "delete", 0x25: "left", 0x27: "right", 0x24: "home", 0x23: "end"}.get(k.vk)
        if what:
            return stroke(what, shift, control or alt)
        if control != alt:  # both together are AltGr
            return "word_back" if control and k.vk == 0x57 else ""
        keys, out = (ctypes.c_ubyte * 256)(), ctypes.create_unicode_buffer(8)
        for vk, on in ((0x10, shift), (0x11, control), (0x12, alt)):
            keys[vk] = 0x80 if on else 0
        keys[0x14] = user32.GetKeyState(0x14) & 1
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(ctypes.c_void_p(user32.GetForegroundWindow()), None))
        n = user32.ToUnicodeEx(k.vk, k.scan, keys, out, 8, 4, ctypes.c_void_p(layout))  # 4: it leaves a dead key that is waiting as it is
        return out.value[:1] if n == 1 and out.value[:1].isprintable() else ""

    def ignore_for(self, seconds: float) -> None:
        pass  # our own keys carry a tag instead

    def capture_escape(self, on: bool) -> None:
        self._escape = on

    def set_last(self, on: bool) -> None:
        self._last = on

    def stop(self) -> None:
        if self._ready.wait(1):
            user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # WM_QUIT

    def _handle(self, message: int, k: _KBD) -> bool:
        """True to swallow the key."""
        if k.extra == _OURS or k.scan == 0x21D:  # 0x21D: the phantom Ctrl that AltGr sends
            return False
        down = message in (0x0100, 0x0104)  # WM_KEYDOWN, WM_SYSKEYDOWN
        now = time.monotonic()
        if k.vk == self.code or self.pair and any(k.vk in part for part in _PAIR):
            return self._dictation(k.vk, down, now)
        self._repeated = 0.0 if down else self._repeated
        if not down:
            swallow = k.vk in self._swallowed
            self._swallowed.discard(k.vk)
            return swallow
        if k.vk in self._swallowed:
            return True
        ours = {**({self._ask: "ask"} if self._ask and now - self._since >= ASK_S else {}), **self._letters, _SPACE: "space"}
        if k.vk == _ESC and self._escape or k.vk in ours and self._down and not self._reply or k.vk in _WITH_REPLY and self._reply:
            self._swallowed.add(k.vk)
            what = "escape" if k.vk == _ESC else (_WITH_REPLY if self._reply else ours)[k.vk]
            self.on_key("choose" if what == "notes" and user32.GetAsyncKeyState(0x10) & 0x8000 else what, now)
            return True
        if k.vk == 0x5A and self._last and not self._down and [bool(user32.GetAsyncKeyState(vk) & 0x8000) for vk in (0x12, 0x10, 0x11, 0x5B, 0x5C)] == [True, True, False, False, False]:
            self._swallowed.add(k.vk)
            send_keys([(0xE8, True), (0xE8, False)])  # a key without a meaning: letting go of Alt alone opens a menu, and of Alt with Shift changes the language
            self.on_key("last", now)
            return True
        if k.vk in _ALTS and self._down:
            self._reply = True
            self.on_key("reply", now)
            return False
        if self.watch_paste and (k.vk == 0x56 and any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x11, 0x12)) or k.vk == 0x2D and user32.GetAsyncKeyState(0x10) & 0x8000):
            self.on_key("pasted", now)
        shift = k.vk in (0x10, 0xA0, 0xA1)
        if not shift:
            self._since = math.inf
        self.on_key("shift" if shift else "other", now)
        if self._follow and not self._down and (done := self._stroke(k)) is not None:
            self.on_edit(done)
        return False

    def _put_back(self) -> None:
        """Windows doesn't wait long for what we say about a key. While the computer is busy, it lets Caps Lock through, and capitals would be on for no visible reason."""
        user32.KillTimer(None, self._check)
        self._check = 0
        if self.code == _CAPS and not self._down and bool(user32.GetKeyState(_CAPS) & 1) != self._capitals:
            log("capitals: put back")
            send_keys([(_CAPS, True), (_CAPS, False)])

    def _renew(self) -> None:
        """Windows takes a keyboard hook away without a word when an answer took it too long, for example while the computer wakes up. From then on no key
        would do anything until LibreWispr is started again. So when none has come through for a while, or the computer has slept, set it again: first the
        new one, then the old one goes. In between, no key can come in, because this thread is the one that gets them."""
        now, today = time.monotonic(), time.time()
        slept, self._looked = today - self._looked > 5 * _LOOK_S, today
        if self._hook and not slept and now - self._seen < _RENEW_S:
            return
        self._seen = now
        if new := user32.SetWindowsHookExW(13, self._proc, kernel32.GetModuleHandleW(None), 0):  # WH_KEYBOARD_LL
            old, self._hook = self._hook, new
            self._swallowed.clear()  # nobody has been holding a key without repeating it for as long as that
            if old:
                user32.UnhookWindowsHookEx(old)

    def run(self) -> None:
        def proc(n, message, lparam):
            self._seen = time.monotonic()
            if n == 0 and self._handle(message, ctypes.cast(lparam, ctypes.POINTER(_KBD)).contents):
                return 1
            return user32.CallNextHookEx(None, n, message, lparam)
        self._proc = _HOOKPROC(proc)  # keep a reference for as long as the hook lives
        self._thread_id = kernel32.GetCurrentThreadId()
        self._renew()
        user32.SetTimer(None, 0, _LOOK_S * 1000, None)
        self._ready.set()
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0113:  # WM_TIMER
                self._put_back() if self._check and msg.wParam == self._check else self._renew()
        if self._hook:
            user32.UnhookWindowsHookEx(self._hook)


def _program(hwnd) -> tuple[str, int]:
    """The program a window belongs to, and its process number."""
    pid, name, buf = w.DWORD(), "", ctypes.create_unicode_buffer(512)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if proc:
        size = w.DWORD(512)
        if kernel32.QueryFullProcessImageNameW(proc, 0, buf, ctypes.byref(size)):
            name = PureWindowsPath(buf.value).stem
        kernel32.CloseHandle(proc)
    return name, pid.value


class _Entry(ctypes.Structure):  # PROCESSENTRY32W
    _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", _ULONG_PTR), ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD), ("name", w.WCHAR * 260)]


def _processes() -> dict[int, tuple[int, str]]:
    """{number: (who started it, what it is called)}"""
    shot, entry, out = kernel32.CreateToolhelp32Snapshot(2, 0), _Entry(ctypes.sizeof(_Entry)), {}
    more = kernel32.Process32FirstW(shot, ctypes.byref(entry))
    while more:
        out[entry.pid] = entry.parent, PureWindowsPath(entry.name).stem.lower()
        more = kernel32.Process32NextW(shot, ctypes.byref(entry))
    kernel32.CloseHandle(shot)
    return out


_HOSTS = ("conhost", "openconsole")  # they show what runs in a console, and aren't it
_CONSOLES = ("windowsterminal", "conhost", "openconsole", "cmd", "powershell", "pwsh")  # they paste with Ctrl+V, unlike the other terminals
_WITH_TABS = ("windowsterminal", "alacritty", "wezterm-gui", "tabby", "hyper")


def in_front(target: dict) -> list[dict[int, str]]:
    """What runs in a console window: the programs, by number, for each tab. Nothing says which tab is in front."""
    all_, pid, name = _processes(), target.get("pid", 0), target["class"].lower()
    kids: dict[int, list[int]] = {}
    for p, (parent, _) in all_.items():
        kids.setdefault(parent, []).append(p)

    def under(root: int) -> dict[int, str]:
        found, todo = {}, [root]
        while todo:
            here = todo.pop()
            if here not in found and here in all_:
                found[here] = all_[here][1]
                todo += kids.get(here, [])
        return found
    if name in _WITH_TABS:
        tabs = [under(p) for p in kids.get(pid, []) if all_[p][1] not in _HOSTS]
        # What was started elsewhere, such as from the Start menu, can be shown there too, and nothing says so. Then only the window's title can tell.
        elsewhere = {p: n for p, (_, n) in all_.items() if n == "claude" and not any(p in t for t in tabs)}
        return [*tabs, elsewhere, {}] if elsewhere else tabs
    if user32.GetClassNameW(target["window"], buf := ctypes.create_unicode_buffer(64), 64) and buf.value == "ConsoleWindowClass":  # it says that it belongs to the program in it
        return [under(all_[pid][0] if name in _HOSTS and pid in all_ else pid)]
    return []


class Desktop:
    sees_windows = True  # can other windows be looked at here?

    def focused(self) -> dict | None:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        buf = ctypes.create_unicode_buffer(512)
        user32.GetClassNameW(hwnd, buf, 512)
        if buf.value in ("Progman", "WorkerW", "Shell_TrayWnd"):  # the desktop and the taskbar
            return None
        console = buf.value == "ConsoleWindowClass"  # such a window belongs to the program in it, which can be any
        user32.GetWindowTextW(hwnd, buf, 512)
        title, (name, pid) = buf.value, _program(hwnd)
        low = name.lower()
        return {"class": name, "title": title, "terminal": low in ("alacritty", "wezterm-gui", "ghostty", "kitty", "hyper", "tabby"), "parts": console or low in _CONSOLES or low == "mintty",
                "mintty": low == "mintty", "window": int(hwnd), "pid": pid}

    def around(self) -> tuple[str, str, str] | None:
        from .uia import around
        return around()

    def windows(self) -> list[dict]:
        """[{"id", "app", "title", "pid"}] of the windows someone could be showing slides in, the one in front first."""
        out = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def each(hwnd, _):
            box, title = w.RECT(), ctypes.create_unicode_buffer(300)
            user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(box))
            user32.GetWindowTextW(ctypes.c_void_p(hwnd), title, 300)
            tool = user32.GetWindowLongW(ctypes.c_void_p(hwnd), -20) & 0x80
            if user32.IsWindowVisible(ctypes.c_void_p(hwnd)) and title.value and not tool and title.value not in ("LibreWispr", "Program Manager") \
                    and box.right - box.left >= 300 and box.bottom - box.top >= 200:
                app, pid = _program(hwnd)
                out.append({"id": int(hwnd), "app": app or title.value.rsplit(" - ", 1)[-1], "title": title.value, "pid": pid})
            return True
        user32.EnumWindows(each, None)
        return out

    def front(self) -> int:
        """The window in front, as in windows()."""
        return int(user32.GetForegroundWindow() or 0)

    glance = 50  # ms between looks at where a window is. One costs a few millionths of a second

    def place(self, window: int) -> dict | None:
        """Where a window is on the screen, in the screen's own pixels: {"rect", "shown"}. None once it's closed."""
        hwnd, box, cloaked = ctypes.c_void_p(window), w.RECT(), w.DWORD()
        if not user32.IsWindow(hwnd):
            return None
        dwm = ctypes.windll.dwmapi
        # What can be seen of it. GetWindowRect includes a border that hasn't been visible since Windows 10.
        if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(box), ctypes.sizeof(box)):
            user32.GetWindowRect(hwnd, ctypes.byref(box))
        dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)  # on another virtual desktop
        return {"rect": (box.left, box.top, box.right - box.left, box.bottom - box.top),
                "shown": bool(user32.IsWindowVisible(hwnd)) and not user32.IsIconic(hwnd) and not cloaked.value}

    def composited(self) -> bool:
        return True

    def to_front(self, window_id: int) -> None:
        """Windows only lets a program take the keyboard if it was the last to get a key press. So it presses one that means nothing."""
        send_keys([(0xE8, True), (0xE8, False)])
        user32.SetForegroundWindow(ctypes.c_void_p(window_id))

    def picture(self, window: int):
        """What a window shows, even behind others. None if it can't be read, such as when it is minimised."""
        hwnd, box = ctypes.c_void_p(window), w.RECT()
        if not user32.IsWindow(hwnd) or user32.IsIconic(hwnd) or not user32.GetClientRect(hwnd, ctypes.byref(box)) or not box.right or not box.bottom:
            return None
        return self._draw(box.right, box.bottom, lambda dc, screen: user32.PrintWindow(hwnd, dc, 3))  # the inside only, and also what the graphics card drew

    def area(self, x: int, y: int, width: int, height: int):
        """What a part of the screen shows, in the screen's own pixels."""
        return self._draw(width, height, lambda dc, screen: ctypes.windll.gdi32.BitBlt(dc, 0, 0, width, height, screen, x, y, 0x00CC0020))

    @staticmethod
    def _draw(wide: int, high: int, draw):
        from PySide6.QtGui import QImage
        gdi = ctypes.windll.gdi32
        for f in (user32.GetDC, gdi.CreateCompatibleDC, gdi.CreateDIBSection, gdi.SelectObject):
            f.restype = ctypes.c_void_p
        screen = ctypes.c_void_p(user32.GetDC(None))
        dc = ctypes.c_void_p(gdi.CreateCompatibleDC(screen))
        head = (ctypes.c_uint32 * 10)(40, wide, ctypes.c_uint32(-high).value, 1 | 32 << 16, 0, 0, 0, 0, 0, 0)  # BITMAPINFOHEADER: 32 bits, first line on top
        bits = ctypes.c_void_p()
        bitmap = ctypes.c_void_p(gdi.CreateDIBSection(dc, head, 0, ctypes.byref(bits), None, 0))
        try:
            old = ctypes.c_void_p(gdi.SelectObject(dc, bitmap))
            ok = bitmap and draw(dc, screen)
            gdi.GdiFlush()
            image = QImage(ctypes.string_at(bits, wide * high * 4), wide, high, wide * 4, QImage.Format.Format_RGB32).copy() if ok else None
            gdi.SelectObject(dc, old)
            return image
        finally:
            gdi.DeleteObject(bitmap)
            gdi.DeleteDC(dc)
            user32.ReleaseDC(None, screen)

    def modifiers_down(self) -> bool:
        return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C))

    def key_down(self, name: str) -> bool:
        if _VK.get(name) in _KEPT:
            return bool(_now["keys"] and _now["keys"].held())
        return all(_is_down(*part) for part in _PAIR) if name == "Control_Super" else _is_down(_VK.get(name, 0xA3))

    def clipboard_serial(self) -> int:
        """Goes up whenever anyone copies something."""
        return int(user32.GetClipboardSequenceNumber())

    def clicked(self) -> bool:
        """Has the mouse been clicked since this was last asked?"""
        return bool(user32.GetAsyncKeyState(0x01) & 1)

    def paste(self, target: dict) -> None:
        self._chord([0x10, 0x2D] if target.get("mintty") else [0x11, 0x10, 0x56] if target.get("terminal") else [0x11, 0x56])

    in_front = staticmethod(in_front)

    def paste_picture(self, target: dict, space: bool = False) -> None:
        """The keys that coding agents have for a picture here: Ctrl+V belongs to the console."""
        if space:
            self._chord([0x20])
        self._chord([0x12, 0x56])

    def copy(self, target: dict) -> None:
        # Plain Ctrl+C would interrupt the program running in a terminal.
        shell = target.get("terminal") or target.get("parts")
        self._chord([0x11, 0x2D] if target.get("mintty") else [0x11, 0x10, 0x43] if shell else [0x11, 0x43])

    @staticmethod
    def type_out(words: str, stopped=lambda: False) -> bool:
        """Press a key for every character, for windows that refuse a paste. Remote desktops and virtual machines pass on which key it was
        (its scan code), so the real one is used wherever the keyboard has it."""
        shift, control, alt = 0x10, 0x11, 0x12
        layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None))  # that window's, not ours
        for ch in words.replace("\r\n", "\n"):
            if stopped():
                break
            if user32.GetKeyState(0x14) & 1 and ch.isalpha():  # Caps Lock is on
                found = user32.VkKeyScanExW(ch.swapcase() if len(ch.swapcase()) == 1 else ch, layout)
            else:
                found = user32.VkKeyScanExW("\r" if ch == "\n" else ch, layout) if ord(ch) < 0x10000 else -1
            events = []
            if found != -1 and not user32.MapVirtualKeyExW(found & 0xFF, 2, layout) & 0x80000000:  # that bit: a dead key, which would join the next letter
                key, held = found & 0xFF, [k for bit, k in ((1, shift), (2, control), (4, alt)) if found >> 8 & bit]
                for vk, up in [*((k, 0) for k in held), (key, 0), (key, 2), *((k, 2) for k in reversed(held))]:
                    events.append(_KeyInput(vk, user32.MapVirtualKeyW(vk, 0), up, 0, _OURS))
            else:  # not on this keyboard: the character itself
                units = ch.encode("utf-16-le")
                events = [_KeyInput(0, int.from_bytes(units[i:i + 2], "little"), 4 | up, 0, _OURS) for up in (0, 2) for i in range(0, len(units), 2)]
            arr = (INPUT * len(events))()
            for slot, e in zip(arr, events):
                slot.type, slot.u.ki = 1, e
            if user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) != len(events):
                return False  # the window in front belongs to an administrator
            time.sleep(0.014)
        return True

    def press_enter(self) -> None:
        self._chord([0x0D])

    def shift_down(self) -> bool:
        return bool(user32.GetAsyncKeyState(0x10) & 0x8000)

    def _chord(self, keys: list[int]) -> None:
        send_keys([(k, True) for k in keys] + [(k, False) for k in reversed(keys)])

    def overlay(self, window_id: int) -> None:
        self.click_through(window_id, True)

    def click_through(self, window_id: int, on: bool) -> None:
        ex = user32.GetWindowLongPtrW(window_id, -20)  # GWL_EXSTYLE
        flags = 0x08000000 | 0x00000080 | 0x00080000  # NOACTIVATE | TOOLWINDOW | LAYERED
        user32.SetWindowLongPtrW(window_id, -20, (ex | flags | 0x20) if on else (ex | flags) & ~0x20)  # TRANSPARENT
