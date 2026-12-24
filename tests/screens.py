"""Made-up windows of the kind Sotto captures: a call with faces, a shared slide, a chat, a video page. Drawn the way such apps draw themselves:
panes on a plain background."""
import random
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter, QPainterPath

app = QGuiApplication.instance() or QGuiApplication([])
QFontDatabase.addApplicationFont(str(Path(__file__).resolve().parents[1] / "sotto/ui/fonts/Figtree-Medium.ttf"))  # the same letters on every system
DARK, W, H = "#1A1A1A", 1280, 760
SLIDES = [("CPU Scheduling", ["Who runs next?", "The scheduler picks from the ready queue", "CS 341, week 7"]),
          ("Metrics", ["Turnaround = completion - arrival", "Response = first run - arrival", "Throughput = jobs / time"]),
          ("Round robin", ["Time slice q", "Too small: overhead of context switches", "Too large: becomes FIFO"]),
          ("The convoy effect", ["Short jobs wait behind a long one", "Average turnaround: 110 s", "Shortest job first: 50 s"])]


def slide(p: QPainter, r: QRect, n: int, bullets: int = 3, paper: str = "#FDFDFC", ink: str = "#22222A") -> None:
    p.fillRect(r, QColor(paper))
    k = r.width() / 960
    p.setPen(QColor(ink))
    f = QFont("Figtree")
    f.setPixelSize(round(46 * k))
    p.setFont(f)
    title, lines = SLIDES[n % 4]
    p.drawText(QRectF(r.x() + 60 * k, r.y() + 50 * k, r.width() - 80 * k, 70 * k), title)
    f.setPixelSize(round(28 * k))
    p.setFont(f)
    for i, line in enumerate(lines[:bullets]):
        p.drawText(QRectF(r.x() + 80 * k, r.y() + (170 + 80 * i) * k, r.width() - 100 * k, 50 * k), "•  " + line)


def face(p: QPainter, r: QRect, seed: int, t: int) -> None:
    """A camera: soft light that is a little different in every frame, and a head that sways."""
    q = random.Random(seed * 1000 + t)
    hue = seed * 67 % 360
    for x in range(8):
        for y in range(6):
            p.fillRect(QRect(r.x() + x * r.width() // 8, r.y() + y * r.height() // 6, r.width() // 8 + 1, r.height() // 6 + 1) & r, QColor.fromHsv(hue, 60, 60 + (x * 7 + y * 11) % 50 + q.randint(0, 24)))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor.fromHsv(20, 90, 200))
    p.drawEllipse(QRectF(r.center().x() - r.height() * 0.2 + q.randint(-6, 6), r.y() + r.height() * 0.25 + q.randint(-4, 4), r.height() * 0.4, r.height() * 0.5))


def off(p: QPainter, r: QRect, letter: str) -> None:
    """Somebody with the camera off."""
    p.fillRect(r, QColor("#2E2E30"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#7A5AA6"))
    p.drawEllipse(r.center(), r.height() // 5, r.height() // 5)
    p.setPen(QColor("white"))
    f = QFont("Figtree")
    f.setPixelSize(r.height() // 5)
    p.setFont(f)
    p.drawText(r, Qt.AlignmentFlag.AlignCenter, letter)


def controls(p: QPainter, w: int, h: int) -> None:
    p.setPen(QColor("#DDDDDD"))
    f = QFont("Figtree")
    f.setPixelSize(12)
    p.setFont(f)
    for i, t in enumerate(("Mute", "Stop Video", "Participants", "Chat", "Share Screen", "Record", "Leave")):
        p.drawText(QRect(40 + i * w // 8, h - 40, 110, 24), Qt.AlignmentFlag.AlignCenter, t)


def chat(p: QPainter, r: QRect, t: int) -> None:
    """A white panel right against the rest, with a line beside it. A new message every few looks."""
    p.fillRect(r, QColor("#FFFFFF"))
    p.fillRect(QRect(r.x(), r.y(), 2, r.height()), QColor("#D8D8DC"))
    f = QFont("Figtree")
    f.setPixelSize(13)
    p.setFont(f)
    p.setPen(QColor("#333333"))
    last = t // 3
    for i in range(12):
        n = last - i
        if n >= 0:
            p.drawText(QRect(r.x() + 16, r.bottom() - 60 - i * 46, r.width() - 24, 40), Qt.TextFlag.TextWordWrap, f"Ana {n}: " + ("could you say that again please" if n % 2 else "yes, page forty two, the second one"))


def _start(w=W, h=H, ground=DARK):
    im = QImage(w, h, QImage.Format.Format_RGB32)
    im.fill(QColor(ground))
    return im, QPainter(im)


def gallery(t: int, cameras_off: tuple = ()) -> QImage:
    im, p = _start()
    for i in range(6):
        r = QRect(20 + (i % 3) * 415, 60 + (i // 3) * 310, 405, 300)
        off(p, r, "ABCDEF"[i]) if i in cameras_off else face(p, r, i, t)
    controls(p, W, H)
    p.end()
    return im


def side_by_side(t: int, n: int, bullets: int = 3, with_chat: bool = False, paper: str = "#FDFDFC") -> tuple[QImage, QRect]:
    """A shared slide with a strip of faces beside it."""
    im, p = _start()
    if with_chat:
        chat(p, QRect(W - 300, 0, 300, H), t)
        r = QRect(0, 60, W - 300, (W - 300) * 9 // 16)
    else:
        r = QRect(10, 60, 1000, 562)
        for i in range(4):
            face(p, QRect(1030, 60 + i * 142, 240, 134), i, t)
    slide(p, r, n, bullets, paper)
    controls(p, W if not with_chat else W - 300, H)
    p.end()
    return im, r


def video_page(t: int, n: int, ground: str = "#FFFFFF") -> tuple[QImage, QRect]:
    """A lecture on a video site: the player, the title below it and other videos at the side."""
    im, p = _start(1280, 800, ground)
    r = QRect(40, 80, 820, 461)
    slide(p, r, n, 3, "#F4F6FF")
    face(p, QRect(r.right() - 170, r.bottom() - 120, 160, 110), 1, t)
    p.setPen(QColor("#111111" if ground == "#FFFFFF" else "#EEEEEE"))
    f = QFont("Figtree")
    f.setPixelSize(20)
    p.setFont(f)
    p.drawText(QRect(40, 560, 800, 30), "Operating systems, lecture 7: who runs next?")
    f.setPixelSize(13)
    p.setFont(f)
    for i in range(5):
        path = QPainterPath()
        path.addRoundedRect(QRectF(890, 80 + i * 110, 168, 94), 8, 8)
        p.fillPath(path, QColor.fromHsv(i * 70, 120, 170))
        p.drawText(QRect(1070, 84 + i * 110, 190, 60), Qt.TextFlag.TextWordWrap, f"Another video about something, part {i}")
    p.end()
    return im, r


def full(t: int, n: int, bullets: int = 3) -> QImage:
    """A slide that fills the window, with a camera in its corner."""
    im, p = _start(960, 540)
    slide(p, QRect(0, 0, 960, 540), n, bullets, "#FFFFFF")
    face(p, QRect(780, 420, 160, 110), 2, t)
    p.end()
    return im


def with_picture(n: int) -> QImage:
    """A slide that fills the window and has a photo on it."""
    im, p = _start(960, 540, "#FFFFFF")
    slide(p, QRect(0, 0, 960, 540), n, 0, "#FFFFFF")
    q = random.Random(n)
    for x in range(20):
        for y in range(12):
            p.fillRect(QRect(300 + x * 30, 150 + y * 30, 30, 30), QColor.fromHsv(n * 90, 80 + q.randint(0, 100), 90 + q.randint(0, 100)))
    p.end()
    return im
