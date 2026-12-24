"""The clipboard as the desktop itself sees it, for KDE.

LibreWispr is an X11 program to a Wayland desktop. KDE shows those what was copied or highlighted in a Wayland app only while an X11 window is in front,
so LibreWispr could neither put back what you had copied nor see the text you want to edit. Clipboard managers have a protocol without that limit,
ext-data-control. This speaks just enough of it to read. GNOME doesn't offer it, and doesn't need it."""
from __future__ import annotations

import os
import select
import socket
import struct
import time

OURS = "application/x-sotto"  # marks what LibreWispr itself puts on the clipboard
_MANAGERS = ("ext_data_control_manager_v1", "zwlr_data_control_manager_v1")  # the second is its older name; the messages are the same
_MOST = 64 << 20  # bytes
_DISPLAY, _REGISTRY = 1, 2  # object numbers


def _text(value: str) -> bytes:
    b = value.encode() + b"\0"
    return struct.pack("I", len(b)) + b + b"\0" * (-len(b) % 4)


def _string(body: bytes, at: int = 0) -> str:
    return body[at + 4:at + 3 + struct.unpack_from("I", body, at)[0]].decode("utf-8", "replace")


class Offer:
    """What is on the clipboard: `types` says in which forms, read() fetches them. Use in a `with` block."""

    def __init__(self, primary: bool = False):
        self.types: list[str] = []
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._buffer, self._last = b"", _REGISTRY
        try:
            self._sock.settimeout(1)
            self._sock.connect(os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), os.environ.get("WAYLAND_DISPLAY") or "wayland-0"))
            self._find(primary)
        except BaseException:
            self._sock.close()
            raise

    def _send(self, obj: int, code: int, args: bytes = b"", fds: tuple = ()) -> None:
        msg = struct.pack("II", obj, (8 + len(args)) << 16 | code) + args
        socket.send_fds(self._sock, [msg], fds) if fds else self._sock.sendall(msg)

    def _new(self) -> int:
        self._last += 1
        return self._last

    def _events(self):
        """Everything the desktop has to say, up to its answer to a question asked now."""
        done = self._new()
        self._send(_DISPLAY, 0, struct.pack("I", done))
        while True:
            while len(self._buffer) < 8 or len(self._buffer) < struct.unpack_from("I", self._buffer, 4)[0] >> 16:
                more = self._sock.recv(65536)
                if not more:
                    raise OSError("the desktop hung up")
                self._buffer += more
            obj, what = struct.unpack_from("II", self._buffer)
            body, self._buffer = self._buffer[8:what >> 16], self._buffer[what >> 16:]
            if obj == done:
                return
            if obj == _DISPLAY and what & 0xFFFF == 0:
                raise OSError(_string(body, 8))
            yield obj, what & 0xFFFF, body

    def _bind(self, number: int, kind: str, version: int) -> int:
        new = self._new()
        self._send(_REGISTRY, 0, struct.pack("I", number) + _text(kind) + struct.pack("II", version, new))
        return new

    def _find(self, primary: bool) -> None:
        self._send(_DISPLAY, 1, struct.pack("I", _REGISTRY))
        known = {}
        for obj, code, body in self._events():
            if obj == _REGISTRY and code == 0:
                name = _string(body, 4)
                known.setdefault(name, (struct.unpack_from("I", body)[0], struct.unpack_from("I", body, len(body) - 4)[0]))
        kind = next((k for k in _MANAGERS if k in known), None)
        if kind is None or "wl_seat" not in known:
            raise OSError("no data control here")
        manager = self._bind(known[kind][0], kind, min(2 if kind.startswith("zwlr") else 1, known[kind][1]))
        seat, device = self._bind(known["wl_seat"][0], "wl_seat", 1), self._new()
        self._send(manager, 1, struct.pack("II", device, seat))
        offers: dict[int, list[str]] = {}
        self._id = 0
        for obj, code, body in self._events():
            if obj == device and code == 0:
                offers[struct.unpack("I", body)[0]] = []
            elif obj == device and code == (3 if primary else 1):
                self._id = struct.unpack("I", body)[0]
            elif obj in offers and code == 0:
                offers[obj].append(_string(body))
        self.types = offers.get(self._id, [])

    def read(self, types: list[str] | None = None, seconds: float = 1.0) -> dict[str, bytes]:
        """The contents, in every form unless told otherwise. An app that is too slow to answer is left out."""
        got: dict[int, tuple[str, list[bytes]]] = {}
        done, size = {}, 0
        try:
            for t in dict.fromkeys(self.types if types is None else types):
                if t not in self.types:
                    continue
                r, w = os.pipe()
                got[r] = (t, [])
                try:
                    self._send(self._id, 0, _text(t), (w,))
                finally:
                    os.close(w)
            end = time.monotonic() + seconds
            while got and size < _MOST and (left := end - time.monotonic()) > 0:
                for r in select.select(list(got), [], [], left)[0]:
                    piece = os.read(r, 1 << 20)
                    size += len(piece)
                    if piece:
                        got[r][1].append(piece)
                    else:
                        os.close(r)
                        t, pieces = got.pop(r)
                        done[t] = b"".join(pieces)
        finally:
            for r in got:
                os.close(r)
        return done

    def close(self) -> None:
        self._sock.close()

    def __enter__(self) -> Offer:
        return self

    def __exit__(self, *_) -> None:
        self.close()


def look(primary: bool = False) -> Offer | None:
    """What was copied last or, with `primary`, what is highlighted. None if this desktop doesn't tell."""
    try:
        return Offer(primary)
    except (OSError, ValueError, struct.error, KeyError):
        return None
