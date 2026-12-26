"""Windows: what stands around the cursor, by UI Automation, which is how screen readers ask. Through plain ctypes, like the sound in playing/windows.py."""
from __future__ import annotations

import ctypes
import os
from ctypes import POINTER, byref, c_int, c_void_p, wintypes as w

from ..debug import log
from ..playing.windows import _GUID, _call, _ole, _release

_oleaut = ctypes.WinDLL("oleaut32")
_oleaut.SysStringLen.argtypes, _oleaut.SysFreeString.argtypes = [c_void_p], [c_void_p]
_user = ctypes.WinDLL("user32")
_CUIAutomation, _IUIAutomation = _GUID("{FF48DBA4-60EF-4201-AA87-54103EEF594E}"), _GUID("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")
_ITextPattern = _GUID("{32EBA289-3583-42C9-9C59-3B6D9A1E9B6A}")
_TEXT, _PASSWORD = 10014, 30019  # UIA_TextPatternId, UIA_IsPasswordPropertyId
_START, _END, _CHARACTER = 0, 1, 0
_OUT = POINTER(c_void_p)


class _Variant(ctypes.Structure):
    _fields_ = [("vt", w.USHORT), ("r1", w.WORD), ("r2", w.WORD), ("r3", w.WORD), ("yes", ctypes.c_short), ("rest", ctypes.c_ubyte * 14)]


def _text(part: c_void_p, most: int) -> str:
    words = c_void_p()
    _call(part, 12, most, byref(words), types=(c_int, _OUT))  # GetText
    try:
        return ctypes.wstring_at(words.value, _oleaut.SysStringLen(words)) if words.value else ""
    finally:
        _oleaut.SysFreeString(words)


def around() -> tuple[str, str, str] | None:
    """Before the cursor, after it, and what is marked. None in a password field, and where the program doesn't tell. Browsers, and what is built like them, only do so as if for a
    screen reader, which makes them slower, so they aren't asked."""
    window, name, pid = _user.GetForegroundWindow(), ctypes.create_unicode_buffer(64), w.DWORD()
    _user.GetClassNameW(window, name, 64)
    _user.GetWindowThreadProcessId(window, byref(pid))
    if not window or name.value.startswith(("Chrome_", "Mozilla")) or pid.value == os.getpid():
        return None
    begun, had, step = _ole.CoInitializeEx(None, 0) >= 0, [], "begin"

    def got() -> c_void_p:
        had.append(c_void_p())
        return had[-1]
    try:
        uia, box, pattern, chosen, here, before, after = (got() for _ in range(7))
        create, many, hidden, moved = _ole.CoCreateInstance, c_int(), _Variant(), c_int()
        create.restype, step = ctypes.HRESULT, "ask Windows"
        create(byref(_CUIAutomation), None, 1, byref(_IUIAutomation), byref(uia))
        step = "find the text box"
        _call(uia, 8, byref(box), types=(_OUT,))  # GetFocusedElement
        _call(box, 10, _PASSWORD, byref(hidden), types=(c_int, POINTER(_Variant)))  # GetCurrentPropertyValue
        if hidden.vt != 11 or hidden.yes:  # not known, or a password
            return None
        step = "ask for its text"
        _call(box, 14, _TEXT, byref(_ITextPattern), byref(pattern), types=(c_int, POINTER(_GUID), _OUT))  # GetCurrentPatternAs
        if not pattern:
            kind, able = _Variant(), _Variant()
            _call(box, 10, 30003, byref(kind), types=(c_int, POINTER(_Variant)))  # UIA_ControlTypePropertyId
            _call(box, 10, 30040, byref(able), types=(c_int, POINTER(_Variant)))  # UIA_IsTextPatternAvailablePropertyId
            log(f"around the cursor: no text in one of kind {kind.yes & 0xFFFF}, {able.yes}")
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
        return None
    finally:
        for what in reversed(had):
            _release(what)
        if begun:
            _ole.CoUninitialize()
