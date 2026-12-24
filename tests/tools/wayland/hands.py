"""Presses keys and takes pictures inside a GNOME test container, through Mutter's own interfaces.

  hands.py tap Return | hold F9 5.6 | click 640 400 | shot /shots/a.png     several can follow each other, with "wait 1" in between"""
import sys
import time

from gi.repository import Gio, GLib

CODES = {"Escape": 1, "Tab": 15, "Return": 28, "Control_L": 29, "Shift_L": 42, "space": 57, "F9": 67, "Control_R": 97, "Super_L": 125, "Alt_L": 56, "Down": 108, "Up": 103,
         "Left": 105, "Right": 106, "F12": 88, "d": 32, "a": 30, "s": 31}
bus = Gio.bus_get_sync(Gio.BusType.SESSION)


def call(name, path, iface, method, args=None):
    return bus.call_sync(name, path, iface, method, args, None, Gio.DBusCallFlags.NONE, 8000, None).unpack()


remote = None


def key(name, down):
    global remote
    if remote is None:
        remote = call("org.gnome.Mutter.RemoteDesktop", "/org/gnome/Mutter/RemoteDesktop", "org.gnome.Mutter.RemoteDesktop", "CreateSession")[0]
        call("org.gnome.Mutter.RemoteDesktop", remote, "org.gnome.Mutter.RemoteDesktop.Session", "Start")
        time.sleep(0.2)
    call("org.gnome.Mutter.RemoteDesktop", remote, "org.gnome.Mutter.RemoteDesktop.Session", "NotifyKeyboardKeycode", GLib.Variant("(ub)", (CODES[name], down)))


def session(method, args):
    call("org.gnome.Mutter.RemoteDesktop", remote, "org.gnome.Mutter.RemoteDesktop.Session", method, GLib.Variant(*args))


def click(x, y):
    key("Shift_L", False)  # makes the session, if there isn't one yet
    session("NotifyPointerMotionRelative", ("(dd)", (-5000.0, -5000.0)))
    time.sleep(0.05)
    session("NotifyPointerMotionRelative", ("(dd)", (x, y)))
    time.sleep(0.15)
    for down in (True, False):
        session("NotifyPointerButton", ("(ib)", (0x110, down)))
        time.sleep(0.05)


args = sys.argv[1:]
while args:
    do = args.pop(0)
    if do == "wait":
        time.sleep(float(args.pop(0)))
    elif do == "click":
        click(float(args.pop(0)), float(args.pop(0)))
    elif do == "shot":
        call("org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot", "Screenshot", GLib.Variant("(bbs)", (False, False, args.pop(0))))
    else:
        names, held = args.pop(0).split("+"), float(args.pop(0)) if do == "hold" else 0.06
        for n in names:
            key(n, True)
            time.sleep(0.03)
        time.sleep(held)
        for n in reversed(names):
            key(n, False)
        time.sleep(0.12)
