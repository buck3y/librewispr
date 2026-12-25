"""Reading and pressing keys at the level of the Linux kernel, for Wayland.

Reading needs access to /dev/input, which most systems give only to members of the "input" group. Where the user has allowed it,
the dictation key works exactly as it does on X11, on any desktop. Which other keys are pressed is never looked at or kept."""
from __future__ import annotations

import fcntl
import glob
import os
import select
import struct
import threading
import time
from collections.abc import Callable

_EVENT = struct.Struct("llHHi")
_EV_SYN, _EV_KEY = 0, 1
KEYS = {"Control_R": 97, "Alt_R": 100, "Shift_R": 54, "Super_R": 126, "Menu": 127, "Pause": 119, "Insert": 110, "Scroll_Lock": 70,
        **{f"F{n}": 58 + n for n in range(1, 11)}, "F11": 87, "F12": 88, **{f"F{n}": 170 + n for n in range(13, 25)}}
_SPACE, _ESC, _SHIFTS = 57, 1, (42, 54)
_CODES = {"shift": 42, "ctrl": 29, "insert": 110, "v": 47, "c": 46, "enter": 28}
_NAME = "LibreWispr keyboard"


def _keyboards() -> list[str]:
    """Devices that have both letters and a space bar."""
    found = []
    for caps in glob.glob("/sys/class/input/event*/device/capabilities/key"):
        try:
            with open(caps) as f:
                bits = 0
                for word in f.read().split():
                    bits = bits << 64 | int(word, 16)
            with open(caps.replace("capabilities/key", "name")) as f:
                ours = f.read().strip() == _NAME
        except (OSError, ValueError):
            continue
        if bits >> 30 & 1 and bits >> _SPACE & 1 and not ours:
            found.append("/dev/input/" + caps.split("/")[4])
    return found


def readable() -> bool:
    boards = _keyboards()
    return bool(boards) and any(os.access(b, os.R_OK) for b in boards)


class Reader(threading.Thread):
    """Calls on_key(what, time) like the other KeyWatchers. Nothing can be swallowed here, so apps see every key as well."""

    def __init__(self, hotkey: str, on_key: Callable[[str, float], None], paths: Callable[[], list[str]] = _keyboards):
        super().__init__(name="sotto-keys", daemon=True)
        self.on_key, self._paths = on_key, paths
        self.escape = False
        self.held: dict[int, int] = {}  # {key: the keyboard it is held on}
        self._running = True
        self._fds: dict[int, str] = {}
        self.set_hotkey(hotkey)

    def set_hotkey(self, name: str) -> None:
        self.code = KEYS.get(name, KEYS["Control_R"])
        self._down = False

    def _scan(self) -> None:
        """Keyboards come and go."""
        now = set(self._paths())
        for fd in [f for f, p in self._fds.items() if p not in now]:
            self._gone(fd)
        for p in now - set(self._fds.values()):
            try:
                self._fds[os.open(p, os.O_RDONLY | os.O_NONBLOCK)] = p
            except OSError:
                pass

    def _gone(self, fd: int) -> None:
        """A keyboard that goes away takes its keys along: nothing may ever say that they came up."""
        os.close(fd)
        self._fds.pop(fd, None)
        for code in [c for c, where in self.held.items() if where == fd]:
            self._handle(code, False, fd)

    def run(self) -> None:
        looked = 0.0
        while self._running:
            if time.monotonic() - looked > 3:
                self._scan()
                looked = time.monotonic()
            ready = select.select(list(self._fds), [], [], 1.0)[0] if self._fds else time.sleep(1) or []
            for fd in ready:
                try:
                    data = os.read(fd, _EVENT.size * 64)
                except BlockingIOError:
                    continue
                except OSError:  # unplugged
                    self._gone(fd)
                    continue
                for _, _, kind, code, value in _EVENT.iter_unpack(data):
                    if kind == _EV_KEY and value != 2:  # 2 is a held key repeating
                        self._handle(code, value == 1, fd)
        for fd in self._fds:
            os.close(fd)

    def _handle(self, code: int, down: bool, fd: int) -> None:
        now = time.monotonic()
        if down:
            self.held[code] = fd
        else:
            self.held.pop(code, None)
        if code == self.code:
            if down != self._down:
                self._down = down
                self.on_key("down" if down else "up", now)
        elif down:
            self.on_key("escape" if code == _ESC and self.escape else "space" if code == _SPACE and self._down
                        else "shift" if code in _SHIFTS else "other", now)

    @property
    def shift(self) -> bool:
        return any(c in self.held for c in _SHIFTS)

    def stop(self) -> None:
        self._running = False


class Keyboard:
    """A virtual keyboard. Needs write access to /dev/uinput, which some systems give the logged-in user."""

    def __init__(self):
        self._fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        fcntl.ioctl(self._fd, 0x40045564, _EV_KEY)  # UI_SET_EVBIT
        for code in {*_CODES.values(), 30, 57}:  # with a letter and space, desktops accept it as a keyboard
            fcntl.ioctl(self._fd, 0x40045565, code)  # UI_SET_KEYBIT
        setup = struct.pack("HHHH80sI", 3, 0x1209, 0x5070, 1, _NAME.encode(), 0)
        fcntl.ioctl(self._fd, 0x405C5503, setup)  # UI_DEV_SETUP
        fcntl.ioctl(self._fd, 0x5501)  # UI_DEV_CREATE
        self._born = time.monotonic()

    def press(self, keys: list[str]) -> bool:
        time.sleep(max(0.0, 0.5 - (time.monotonic() - self._born)))  # desktops need a moment to notice a new keyboard
        try:
            for name, value in [(k, 1) for k in keys] + [(k, 0) for k in reversed(keys)]:
                os.write(self._fd, _EVENT.pack(0, 0, _EV_KEY, _CODES[name], value) + _EVENT.pack(0, 0, _EV_SYN, 0, 0))
                time.sleep(0.015)
            return True
        except OSError:
            return False

    def close(self) -> None:
        fcntl.ioctl(self._fd, 0x5502)  # UI_DEV_DESTROY
        os.close(self._fd)


def writable() -> bool:
    return os.access("/dev/uinput", os.W_OK)
