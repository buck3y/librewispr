"""Prints the id of a never-shown window on the real display, for Xephyr to live in. That way test
displays can't take focus, and the real mouse and keyboard can't leak into a test."""
import sys
import time

from Xlib import display

d = display.Display()
w, h = map(int, sys.argv[1].split("x"))
win = d.screen().root.create_window(0, 0, w, h, 0, d.screen().root_depth)
d.sync()
print(win.id, flush=True)
time.sleep(600)
