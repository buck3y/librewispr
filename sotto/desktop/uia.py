"""Windows: what stands around the cursor. The classic text boxes tell it by messages, and newer ones by UI Automation, which is how screen readers ask. Through plain ctypes,
like the sound in playing/windows.py."""
from __future__ import annotations

import ctypes
import os
from contextlib import suppress
from ctypes import POINTER, byref, c_int, c_void_p, wintypes as w

from ..debug import log
from ..playing.windows import _GUID, _call, _ole, _release

_oleaut = ctypes.WinDLL("oleaut32")
_oleaut.SysStringLen.argtypes, _oleaut.SysFreeString.argtypes = [c_void_p], [c_void_p]
_user = ctypes.WinDLL("user32")
_user.GetForegroundWindow.restype = c_void_p
_user.GetClassNameW.argtypes, _user.GetWindowLongW.argtypes = [c_void_p, w.LPWSTR, c_int], [c_void_p, c_int]
_user.GetWindowThreadProcessId.argtypes = [c_void_p, POINTER(w.DWORD)]
_user.SendMessageTimeoutW.argtypes = [c_void_p, w.UINT, c_void_p, c_void_p, w.UINT, w.UINT, POINTER(ctypes.c_size_t)]
_CUIAutomation8, _IUIAutomation2 = _GUID("{E22AD333-B25F-460C-83D0-0581107395C9}"), _GUID("{34723AFF-0C9D-49D0-9896-7AB52DF8CD8A}")  # from Windows 8 on
_LONGEST_MS = 200  # a program that is busy may take this long for each answer. Without this, Windows waits for a minute
_ITextPattern = _GUID("{32EBA289-3583-42C9-9C59-3B6D9A1E9B6A}")
_TEXT, _PASSWORD = 10014, 30019  # UIA_TextPatternId, UIA_IsPasswordPropertyId
_START, _END, _CHARACTER = 0, 1, 0
_OUT = POINTER(c_void_p)


class _Variant(ctypes.Structure):
    _fields_ = [("vt", w.USHORT), ("r1", w.WORD), ("r2", w.WORD), ("r3", w.WORD), ("yes", ctypes.c_short), ("rest", ctypes.c_ubyte * 14)]


class _Thread(ctypes.Structure):  # GUITHREADINFO
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), *((n, c_void_p) for n in ("active", "focus", "capture", "menu", "moving", "caret")), ("where", w.RECT)]


def _classic(box: int, plain: bool) -> tuple[str, str, str] | None:
    """A text box of the kind that Windows has had from the beginning."""
    def ask(message: int, first=None, second=None) -> int:
        said = ctypes.c_size_t()
        if not _user.SendMessageTimeoutW(box, message, first, second, 2, 100, byref(said)):  # SMTO_ABORTIFHUNG
            raise OSError("no answer")
        return said.value
    if _user.GetWindowLongW(box, -16) & 0x20 or ask(0x00D2):  # ES_PASSWORD, EM_GETPASSWORDCHAR
        return None
    start, end, long = w.DWORD(), w.DWORD(), ask(0x000E)  # WM_GETTEXTLENGTH
    if long > 200_000:
        return None
    words = ctypes.create_unicode_buffer(long + 2)
    ask(0x000D, long + 2, ctypes.addressof(words))  # WM_GETTEXT
    ask(0x00B0, ctypes.addressof(start), ctypes.addressof(end))  # EM_GETSEL
    # They count as Windows does: a line break is two characters in a plain one and one in the others, and an emoji is two.
    whole = words.value.replace("\r\n", "\n") if not plain else words.value
    raw = whole.encode("utf-16-le", "surrogatepass")
    parts = raw[max(0, start.value - 200) * 2:start.value * 2], raw[end.value * 2:(end.value + 80) * 2], raw[start.value * 2:min(end.value, start.value + 200) * 2]
    return tuple(p.decode("utf-16-le", "replace").replace("\r\n", "\n").replace("\r", "\n") for p in parts)


def _text(part: c_void_p, most: int) -> str:
    words = c_void_p()
    _call(part, 12, most, byref(words), types=(c_int, _OUT))  # GetText
    try:
        return ctypes.wstring_at(words.value, _oleaut.SysStringLen(words)) if words.value else ""
    finally:
        _oleaut.SysFreeString(words)


def around() -> tuple[str, str, str] | None:
    """Once in a hundred times, a program that is just changing its text doesn't answer in time. Then it's asked once more."""
    with suppress(TimeoutError):
        return _around()
    with suppress(TimeoutError):
        return _around()
    return None


def _around() -> tuple[str, str, str] | None:
    """Before the cursor, after it, and what is marked. None in a password field, and where the program doesn't tell. Browsers, and what is built like them, only do so as if for a
    screen reader, which makes them slower, so they aren't asked. Not to be called in the thread of a window: Windows says that two programs could then wait for each other."""
    window, name, pid = _user.GetForegroundWindow(), ctypes.create_unicode_buffer(64), w.DWORD()
    _user.GetClassNameW(window, name, 64)
    _user.GetWindowThreadProcessId(window, byref(pid))
    if not window or name.value.startswith(("Chrome_", "Mozilla")) or pid.value == os.getpid():
        return None
    thread = _Thread(size=ctypes.sizeof(_Thread))
    if _user.GetGUIThreadInfo(_user.GetWindowThreadProcessId(window, None), byref(thread)) and thread.focus:
        _user.GetClassNameW(thread.focus, name, 64)
        if name.value == "Edit" or name.value.lower().startswith("richedit"):
            return _classic(thread.focus, name.value == "Edit")
    begun, had, step = _ole.CoInitializeEx(None, 0) >= 0, [], "begin"

    def got() -> c_void_p:
        had.append(c_void_p())
        return had[-1]
    try:
        uia, box, pattern, chosen, here, before, after = (got() for _ in range(7))
        create, many, hidden, moved = _ole.CoCreateInstance, c_int(), _Variant(), c_int()
        create.restype, step = ctypes.HRESULT, "ask Windows"
        create(byref(_CUIAutomation8), None, 1, byref(_IUIAutomation2), byref(uia))
        for limit in (61, 63):  # ConnectionTimeout and TransactionTimeout
            _call(uia, limit, _LONGEST_MS, types=(w.DWORD,))
        step = "find the text box"
        _call(uia, 8, byref(box), types=(_OUT,))  # GetFocusedElement
        _call(box, 10, _PASSWORD, byref(hidden), types=(c_int, POINTER(_Variant)))  # GetCurrentPropertyValue
        if hidden.vt != 11 or hidden.yes:  # not known, or a password
            return None
        step = "ask for its text"
        _call(box, 14, _TEXT, byref(_ITextPattern), byref(pattern), types=(c_int, POINTER(_GUID), _OUT))  # GetCurrentPatternAs
        if not pattern:
            log("around the cursor: this one shows no text")
            return None
        step = "find the cursor"
        _call(pattern, 5, byref(chosen), types=(_OUT,))  # GetSelection
        if not chosen:
            return None
        _call(chosen, 3, byref(many), types=(POINTER(c_int),))  # Length
        if many.value != 1:
            return None
        _call(chosen, 4, 0, byref(here), types=(c_int, _OUT))  # GetElement
        step = "read"
        for part in (before, after):
            _call(here, 3, byref(part), types=(_OUT,))  # Clone
        _call(before, 15, _END, here, _START, types=(c_int, c_void_p, c_int))  # MoveEndpointByRange
        _call(before, 14, _START, _CHARACTER, -200, byref(moved), types=(c_int, c_int, c_int, POINTER(c_int)))  # MoveEndpointByUnit
        _call(after, 15, _START, here, _END, types=(c_int, c_void_p, c_int))
        _call(after, 14, _END, _CHARACTER, 80, byref(moved), types=(c_int, c_int, c_int, POINTER(c_int)))
        return tuple(_text(part, 200).replace("\r\n", "\n").replace("\r", "\n") for part in (before, after, here))
    except OSError as e:
        log(f"around the cursor: can't {step}, {(e.winerror or 0) & 0xFFFFFFFF:08x}")
        if (e.winerror or 0) & 0xFFFFFFFF == 0x80131505:  # UIA_E_TIMEOUT
            raise TimeoutError from e
        return None
    finally:
        for what in reversed(had):
            _release(what)
        if begun:
            _ole.CoUninitialize()
