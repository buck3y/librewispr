"""A native Wayland GTK 4 text box that mirrors its contents to a file."""
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402


def up(app):
    v = Gtk.TextView()
    b = v.get_buffer()
    b.connect("changed", lambda *_: open(sys.argv[1], "w").write(b.get_text(b.get_start_iter(), b.get_end_iter(), False)))
    w = Gtk.ApplicationWindow(application=app, title="Text box", default_width=640, default_height=360, child=v)
    w.present()
    v.grab_focus()


a = Gtk.Application(application_id="test.textbox")
a.connect("activate", up)
a.run([])
