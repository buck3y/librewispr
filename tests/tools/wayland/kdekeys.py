"""KDE's record of LibreWispr's shortcuts, for kde.sh. forget: as if never asked. choose-f9: what System Settings does. watch: LibreWispr's own side, printed."""
import sys
import time

COMPONENT = "sotto"

if sys.argv[1] == "watch":
    sys.path.insert(0, "/src")
    from sotto.desktop import wayland
    keys = wayland.KeyWatcher("Control_R", lambda what, at: print(what, flush=True))
    keys.start()
    was = None
    while True:
        if keys.state != was:
            was = keys.state
            print(f"{was}: {wayland.permission() or keys.label}", flush=True)
        time.sleep(0.05)

from gi.repository import Gio, GLib  # noqa: E402  (not in LibreWispr's own Python)

bus = Gio.bus_get_sync(Gio.BusType.SESSION)


def call(method, args):
    bus.call_sync("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel", method, args, None, Gio.DBusCallFlags.NONE, 3000, None)


if sys.argv[1] == "forget":
    for name in ("dictate", "edit", "record"):
        call("unregister", GLib.Variant("(ss)", (COMPONENT, name)))
else:
    f9 = 0x01000038  # Qt's number for it
    call("setForeignShortcutKeys", GLib.Variant("(asa(ai))", ([COMPONENT, "dictate", "LibreWispr", ""], [([f9, 0, 0, 0],)])))
