"""A window that plays one tone: player.py FREQUENCY SECONDS_BEFORE_IT_STARTS TITLE"""
import subprocess
import sys
import threading

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLabel

tone, wait, title = float(sys.argv[1]), float(sys.argv[2]), sys.argv[3]
RATE = 48000
a = QApplication(sys.argv)
w = QLabel(title)
w.setWindowTitle(title)
w.resize(420, 260)
w.show()
at = 0


def fill(out, frames, *_):
    global at
    out[:, 0] = np.sin(2 * np.pi * tone * (np.arange(frames) + at) / RATE) * 0.3
    at += frames


def start():
    global stream
    if sys.platform.startswith("linux"):  # from a child process, as browsers do
        stream = subprocess.Popen(["pacat", "--raw", "--format=float32le", f"--rate={RATE}", "--channels=1", "--latency-msec=60"], stdin=subprocess.PIPE)
        threading.Thread(target=feed, daemon=True).start()
    else:
        import sounddevice as sd
        stream = sd.OutputStream(samplerate=RATE, channels=1, dtype="float32", callback=fill)
        stream.start()
    print("playing", flush=True)


def feed():
    block = np.zeros((4800, 1), "<f4")
    while True:
        fill(block, len(block))
        stream.stdin.write(block.tobytes())


QTimer.singleShot(int(wait * 1000), start)
a.exec()
