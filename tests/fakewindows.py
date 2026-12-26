"""Just enough of Windows to load desktop/windows.py elsewhere: its keyboard, with hooks, held keys and Caps Lock, as Microsoft describes them.
A key goes through the hooks first, the newest one first. Only if none keeps it does it count as pressed, switch capitals and reach the app in front."""
import ctypes
import importlib.util
import sys
import types
from pathlib import Path

CAPS = 0x14


class Any:
    """A function of Windows that nobody here asks anything of."""
    argtypes = restype = None

    def __init__(self, do=lambda *a: 0):
        self.do = do

    def __call__(self, *a):
        return self.do(*a)


class Library:
    def __init__(self, **functions):
        for name, do in functions.items():
            setattr(self, name, Any(do))

    def __getattr__(self, name):
        setattr(self, name, Any())
        return getattr(self, name)


class Keyboard:
    def __init__(self):
        self.hooks, self.held, self.capitals, self.reached = [], set(), False, []  # reached: what the app in front got
        self.set, self.queue = 0, []
        self.busy = False  # then Windows doesn't wait for what a hook says, and the key goes through

    def hook(self, _kind, proc, *_):
        self.set += 1
        self.hooks.insert(0, (self.set, proc))
        return self.set

    def unhook(self, handle):
        self.hooks = [h for h in self.hooks if h[0] != handle]
        return 1

    def key(self, vk, down, extra=0):
        self._one(vk, down, extra)
        while self.queue:  # what a hook has pressed meanwhile comes after the key that it was called for
            self._one(*self.queue.pop(0))

    def _one(self, vk, down, extra):
        for _, proc in list(self.hooks):
            k = self.module._KBD(vk, 0, 0, 0, extra)
            if proc(0, 0x0100 if down else 0x0101, ctypes.addressof(k)) and not self.busy:
                return
        if down and vk == CAPS and CAPS not in self.held:
            self.capitals = not self.capitals
        (self.held.add if down else self.held.discard)(vk)
        self.reached.append((vk, down))

    def state(self, vk):
        both = {0x10: (0xA0, 0xA1), 0x11: (0xA2, 0xA3), 0x12: (0xA4, 0xA5)}.get(vk, ())
        return -0x8000 if self.held & {vk, *both} else 0

    def send(self, n, events, _size):
        self.queue += [(events[i].u.ki.vk, not events[i].u.ki.flags & 2, events[i].u.ki.extra) for i in range(n)]
        return n


def load(monkeypatch):
    """desktop/windows.py and the keyboard it is connected to."""
    board = Keyboard()
    user = Library(SetWindowsHookExW=board.hook, UnhookWindowsHookEx=board.unhook, GetAsyncKeyState=board.state, SendInput=board.send, CallNextHookEx=lambda *a: 0,
                   GetKeyState=lambda vk: board.state(vk) | (board.capitals if vk == CAPS else 0), VkKeyScanW=lambda c: c, MapVirtualKeyW=lambda *a: 0)
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **_: user if name == "user32" else Library(), raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    spec = importlib.util.spec_from_file_location("sotto.desktop.windows", Path(__file__).parents[1] / "sotto/desktop/windows.py")
    module = importlib.util.module_from_spec(spec)
    assert isinstance(module, types.ModuleType)
    monkeypatch.setitem(sys.modules, "sotto.desktop.windows", module)
    spec.loader.exec_module(module)
    board.module = module
    return module, board
