"""A window that shows slides, bullet by bullet, with a "camera" moving in its corner: slideshow.py SECONDS_FOR_EACH"""
import random
import sys

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QApplication, QWidget

SLIDES = [
    ("CPU Scheduling", ["Who runs next?", "The scheduler picks from the ready queue", "CS 341, week 7"]),
    ("Metrics", ["T_turnaround = T_completion - T_arrival", "T_response = T_firstrun - T_arrival", "Throughput = jobs / time"]),
    ("Round robin", ["Time slice (quantum) q", "q too small: overhead of context switches", "q too large: becomes FIFO"]),
    ("sched_setscheduler(2)", ["SCHED_OTHER, SCHED_FIFO, SCHED_RR", "nice(2): -20 to 19", "chrt -r 10 ./server"]),
]


class Show(QWidget):
    step = 0

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("white"))
        i = min(self.step // 3, len(SLIDES) - 1)
        title, bullets = SLIDES[i]
        p.setFont(QFont("DejaVu Sans", 26, QFont.Weight.Bold))
        p.drawText(QRectF(50, 30, 800, 60), title)
        p.setFont(QFont("DejaVu Sans", 17))
        for k, b in enumerate(bullets[:self.step % 3 + 1 if self.step < 3 * len(SLIDES) else 3]):
            p.drawText(QRectF(70, 130 + 60 * k, 800, 50), "•  " + b)
        for x in range(8):
            for y in range(6):
                p.fillRect(700 + x * 16, 400 + y * 14, 16, 14, QColor(*(random.randint(30, 220) for _ in range(3))))


a = QApplication(sys.argv)
w = Show()
w.setWindowTitle("Lecture 7 - Zoom Meeting")
w.resize(850, 500)
w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
w.show()
camera = QTimer(interval=400)
camera.timeout.connect(w.update)
camera.start()
turn = QTimer(interval=int(float(sys.argv[1]) * 1000 / 3))
turn.timeout.connect(lambda: (setattr(w, "step", w.step + 1), w.update()))
turn.start()
a.exec()
