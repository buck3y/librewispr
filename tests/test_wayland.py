"""The Wayland pieces that can be checked without a Wayland desktop."""
import os
import struct
import sys
import time

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("Linux only", allow_module_level=True)

from sotto.desktop import evdev


def spin(cond, seconds=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.01)
    return cond()


def test_keys_read_from_the_kernel(tmp_path):
    pipe = str(tmp_path / "event0")
    os.mkfifo(pipe)
    keep = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)  # stands in for a keyboard
    got = []
    r = evdev.Reader("Control_R", lambda what, at: got.append(what), paths=lambda: [pipe])
    r.start()
    assert spin(lambda: r._fds)

    def key(code, value):
        os.write(keep, struct.pack("llHHi", 0, 0, 1, code, value) + struct.pack("llHHi", 0, 0, 0, 0, 0))
    for code, value in ((97, 1), (97, 2), (97, 2), (57, 1), (57, 0), (97, 0), (42, 1), (42, 0), (30, 1), (30, 0), (1, 1), (1, 0)):
        key(code, value)
    assert spin(lambda: len(got) >= 6)
    assert got == ["down", "space", "up", "shift", "other", "other"]  # a held key repeats, but is pressed once
    r.escape = True
    key(1, 1)
    assert spin(lambda: got[-1] == "escape")
    key(42, 1)
    assert spin(lambda: r.shift)
    r.stop()
    os.close(keep)


def test_the_menu_entry_names_this_copy(tmp_path, monkeypatch):
    from sotto import app
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    path = app.install_menu_entry()
    assert path == tmp_path / "applications/sotto.desktop" and "Exec=" in path.read_text() and "Name=Sotto" in path.read_text()


def test_gnome_repeats_are_one_press_and_their_end_is_the_release(monkeypatch):
    from sotto.desktop import wayland
    monkeypatch.setattr(evdev, "readable", lambda: False)
    got = []
    k = wayland.KeyWatcher("Control_R", lambda what, at: got.append(what))
    k._pressed("dictate", True)
    for _ in range(12):
        time.sleep(0.03)
        k._pressed("dictate", True)
    assert got == ["down"]
    assert spin(lambda: got == ["down", "up"], 1)
    k._pressed("dictate", False)  # a late release changes nothing
    k._pressed("dictate", True)
    k._pressed("dictate", False)
    assert got == ["down", "up", "down", "up"]


def test_shortcuts_are_written_the_way_people_do():
    from sotto.desktop.portal import readable
    assert readable("Press <Control><Alt>space") == "Ctrl + Alt + Space"
    assert readable("Ctrl+Alt+Space") == "Ctrl + Alt + Space" and readable("Meta+F9") == "Super + F9" and readable("F9") == "F9" and readable("") == ""
