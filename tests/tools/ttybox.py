"""Runs inside a terminal: raw mode with bracketed paste, like Claude Code or Pi. Mirrors input to a file."""
import os
import re
import sys
import tty

tty.setraw(0)
os.write(1, b"\x1b[?2004hready\r\n")
open(sys.argv[1] + ".ready", "w").close()  # a terminal can be on the screen for a while before its program runs
got = b""
while True:
    got += os.read(0, 4096)
    open(sys.argv[1] + ".raw", "wb").write(got)
    open(sys.argv[1], "wb").write(re.sub(rb"\x1b\[20[01]~", b"", got))
