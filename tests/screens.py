"""Made-up windows of the kind LibreWispr captures: a call with faces, a shared slide, a chat, a video page. Drawn the way such apps draw themselves:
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


def in_blur(t: int, n: int, buttons: bool = False, bar: bool = False) -> tuple[QImage, QRect]:
    """A shared slide as Jitsi Meet shows it: from the left edge, faces at the right, and around all of it a blurred copy that is darker at the edges."""
    im, p = _start()
    r = QRect(0, 86, 1090, 614)

    def shown(p, r):
        slide(p, r, n)
        if bar:
            p.fillRect(QRect(r.x(), r.y(), r.width() // 32, r.height()), QColor("#1F5F8B"))
    p.end()
    q = QPainter(im)
    shown(q, QRect(-40, 0, W + 80, H))
    q.end()
    small = im.scaled(8, 5, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    im = small.scaled(W, H, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGB32)
    p = QPainter(im)
    p.fillRect(im.rect(), QColor(0, 0, 0, 30))
    for i in range(60):
        p.setPen(QColor(0, 0, 0, 150 - i * 150 // 60))
        p.drawRect(i, i, W - 1 - 2 * i, H - 1 - 2 * i)
    shown(p, r)
    for i in range(4):
        face(p, QRect(1106, 100 + i * 152, 150, 142), i, t)
    p.setPen(QColor("white"))
    f = QFont("Figtree")
    f.setPixelSize(34)
    p.setFont(f)
    p.drawText(QRect(40, 20, 200, 50), "jitsi")
    if buttons:
        p.fillRect(QRect(300, 660, 640, 72), QColor("#141414"))
        controls(p, W, H - 20)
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


def talk_page(t: int, n: int, buttons: bool = False, stands: int | None = None) -> tuple[QImage, QRect]:
    """A recorded talk in a browser: bars above and below the page, a menu beside the player, and the speaker in front of the slide in a shirt
    as black as the page. Subtitles run below, and with `buttons` the player shows them and dims the rest. `stands`: somewhere, without moving."""
    im, p = _start(1600, 1022, "#0F0F0F")
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    f = QFont("Figtree")

    def text(x, y, words, size=16, colour="#F1F1F1", wide=700):
        f.setPixelSize(size)
        p.setFont(f)
        p.setPen(QColor(colour))
        p.drawText(QRectF(x, y, wide, 60), Qt.TextFlag.TextWordWrap, words)

    def box(x, y, w, h, colour, round_=12):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(colour))
        p.drawRoundedRect(QRectF(x, y, w, h), round_, round_)
    text(76, 112, "ExampleTube", 22)
    text(506, 116, "Search", 17, "#888888")
    for i, word in enumerate(("Home", "Liked", "History", "Watch later", "Playlists", "Settings")):
        p.fillRect(30, 184 + i * 44, 20, 18, QColor("white"))
        text(80, 183 + i * 44, word)
    r = QRect(293, 184, 807, 453)
    p.save()
    around = QPainterPath()
    around.addRoundedRect(QRectF(r), 12, 12)
    p.setClipPath(around)
    slide(p, r, n)
    q = random.Random(t)
    x = 950 + (stands if stands is not None else q.randint(-14, 14))
    box(x - 110, 470, 220, 300, "#111214", 100)
    box(x - 36, 380 + (0 if stands is not None else q.randint(-4, 4)), 72, 100, "#C79A82", 36)
    said = "so the thing about this is that you really have to look at what the machine does and then it gets interesting".split()
    p.fillRect(465, 585, 330, 26, QColor(8, 8, 8, 200))
    text(470, 587, " ".join((said * 2)[t * 3 % 20:][:6]), 18)
    if buttons:
        p.fillRect(r, QColor(0, 0, 0, 110))
        text(380, 200, "A talk about operating systems", 21)
        p.fillRect(327, 553, 725, 4, QColor("#AAAAAA"))
        p.fillRect(327, 553, 20 + t, 4, QColor("#FF0033"))
        box(666, 380, 60, 60, "#444444", 30)
    p.restore()
    text(293, 655, "A talk about operating systems and more, the joint keynote of this year", 22, wide=800)
    for i, word in enumerate(("Like", "Later", "Share")):
        box(293 + i * 160, 783, 140, 40, "#272727", 20)
        text(330 + i * 160, 792, word)
    box(293, 836, 807, 200, "#272727")
    text(307, 850, "46K views, 5 years ago. " + " ".join(said), wide=780)
    for i in range(7):
        box(1127, 185 + i * 114, 186, 105, QColor.fromHsv(i * 50, 90, 60 + i * 25).name(), 8)
        text(1322, 186 + i * 114, f"Another video about something, part {i}", wide=240)
    for y, h, colour, words in ((0, 49, "#1D2021", ""), (49, 46, "#282828", "tube.example/watch/36my"), (972, 50, "#1D2021", "Find in page")):
        p.fillRect(0, y, 1600, h, QColor(colour))
        text(317, y + 10, words, 19, "#D5C4A1")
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
