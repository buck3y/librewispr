"""Presses keys and takes pictures inside a KDE test container, through KWin's own interfaces. Used like hands.py.
KWin must be started with its permission checks for these two interfaces off."""
import os
import socket
import struct
import subprocess
import sys
import time

from gi.repository import Gio, GLib

CODES = {"Escape": 1, "Tab": 15, "Return": 28, "Control_L": 29, "Shift_L": 42, "space": 57, "F9": 67, "Alt_L": 56, "Down": 108, "a": 30, "e": 18, "s": 31}


def text(value):
    b = value.encode() + b"\0"
    return struct.pack("I", len(b)) + b + b"\0" * (-len(b) % 4)


class FakeInput:
    """org_kde_kwin_fake_input, spoken by hand. KWin counts it as a real keyboard and mouse."""

    def __init__(self):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]))
        self.last, number = 2, None
        self.send(1, 1, struct.pack("I", 2))  # wl_display.get_registry
        for obj, code, body in self.settle():
            if obj == 2 and code == 0 and body[8:8 + 23] == b"org_kde_kwin_fake_input":
                number = body[:4]
        self.last += 1
        self.id = self.last
        self.send(2, 0, number + text("org_kde_kwin_fake_input") + struct.pack("II", 4, self.id))
        self.do(0, text("test") + text("test"))  # authenticate

    def send(self, obj, code, args=b""):
        self.s.sendall(struct.pack("II", obj, (8 + len(args)) << 16 | code) + args)

    def settle(self):
        self.last += 1
        done, seen = self.last, []
        self.send(1, 0, struct.pack("I", done))
        while True:
            obj, what = struct.unpack("II", self.s.recv(8, socket.MSG_WAITALL))
            body = self.s.recv((what >> 16) - 8, socket.MSG_WAITALL) if what >> 16 > 8 else b""
            if obj == done:
                return seen
            if obj == 1 and what & 0xFFFF == 0:
                raise SystemExit("KWin: " + body[12:].decode(errors="replace"))
            seen.append((obj, what & 0xFFFF, body))

    def do(self, code, args):
        self.send(self.id, code, args)
        self.settle()

    def key(self, name, down):
        self.do(10, struct.pack("II", CODES[name], down))

    def click(self, x, y):
        self.do(9, struct.pack("ii", int(x * 256), int(y * 256)))
        time.sleep(0.15)
        for down in (1, 0):
            self.do(2, struct.pack("II", 0x110, down))
            time.sleep(0.05)


def shot(path):
    r, w = os.pipe()
    fds = Gio.UnixFDList.new()
    fds.append(w)
    os.close(w)
    said, _ = Gio.bus_get_sync(Gio.BusType.SESSION).call_with_unix_fd_list_sync(
        "org.kde.KWin", "/org/kde/KWin/ScreenShot2", "org.kde.KWin.ScreenShot2", "CaptureActiveScreen", GLib.Variant("(a{sv}h)", ({}, 0)), None,
        Gio.DBusCallFlags.NONE, 8000, fds, None)
    del fds
    about = said.unpack()[0]
    with open(r, "rb") as f:
        raw = f.read(about["stride"] * about["height"])
    subprocess.run(["magick", "-size", f"{about['stride'] // 4}x{about['height']}", "-depth", "8", "bgra:-", "-crop", f"{about['width']}x{about['height']}+0+0", "-alpha", "off", path],
                   input=raw, check=True)


def main(args):
    hands = FakeInput()
    while args:
        do = args.pop(0)
        if do == "wait":
            time.sleep(float(args.pop(0)))
        elif do == "click":
            hands.click(float(args.pop(0)), float(args.pop(0)))
        elif do == "shot":
            shot(args.pop(0))
        else:
            names, held = args.pop(0).split("+"), float(args.pop(0)) if do == "hold" else 0.06
            for n in names:
                hands.key(n, 1)
                time.sleep(0.03)
            time.sleep(held)
            for n in reversed(names):
                hands.key(n, 0)
            time.sleep(0.12)


main(sys.argv[1:])
