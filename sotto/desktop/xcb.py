"""The picture of one X11 window, from that window itself. Qt copies the screen at that place instead, with whatever lies on top of it.

Plain calls into libxcb, which Qt needs anyway: python-xlib would take a tenth of a second for a large window."""
from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_int, c_uint8, c_uint16, c_uint32, c_void_p

from PySide6.QtGui import QImage


class _Cookie(ctypes.Structure):
    _fields_ = [("sequence", ctypes.c_uint)]


class _Reply(ctypes.Structure):
    _fields_ = [("kind", c_uint8), ("depth", c_uint8), ("sequence", c_uint16), ("length", c_uint32), ("visual", c_uint32), ("pad", c_uint8 * 20)]


class Camera:
    def __init__(self):
        self._x, self._c = ctypes.CDLL("libxcb.so.1"), ctypes.CDLL(None)
        x = self._x
        x.xcb_connect.restype, x.xcb_connect.argtypes = c_void_p, [c_void_p, c_void_p]
        x.xcb_connection_has_error.argtypes = [c_void_p]
        x.xcb_get_image.restype, x.xcb_get_image.argtypes = _Cookie, [c_void_p, c_uint8, c_uint32, ctypes.c_int16, ctypes.c_int16, c_uint16, c_uint16, c_uint32]
        x.xcb_get_image_reply.restype, x.xcb_get_image_reply.argtypes = POINTER(_Reply), [c_void_p, _Cookie, POINTER(c_void_p)]
        x.xcb_get_image_data.restype, x.xcb_get_image_data.argtypes = c_void_p, [POINTER(_Reply)]
        x.xcb_get_image_data_length.restype, x.xcb_get_image_data_length.argtypes = c_int, [POINTER(_Reply)]
        self._c.free.argtypes = [c_void_p]
        self._to = c_void_p(x.xcb_connect(None, None))
        if x.xcb_connection_has_error(self._to):
            raise OSError("no X server")

    def take(self, window: int, width: int, height: int, x: int = 0, y: int = 0) -> QImage | None:
        trouble = c_void_p()
        got = self._x.xcb_get_image_reply(self._to, self._x.xcb_get_image(self._to, 2, window, x, y, width, height, 0xFFFFFFFF), byref(trouble))  # 2: a pixel after the other
        if not got:
            self._c.free(trouble)
            return None
        try:
            kind = {24: QImage.Format.Format_RGB32, 32: QImage.Format.Format_RGB32, 30: QImage.Format.Format_RGB30}.get(got[0].depth)
            size = self._x.xcb_get_image_data_length(got)
            if kind is None or size < width * height * 4:
                return None
            return QImage(ctypes.string_at(self._x.xcb_get_image_data(got), size), width, height, width * 4, kind).copy()
        finally:
            self._c.free(got)
