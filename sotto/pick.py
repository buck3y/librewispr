"""Pick mode: point at what LibreWispr should take notes of, as in a screenshot tool.

One see-through window covers each screen. It dims everything a little except for what is under the pointer, which gets the lavender outline
and its name. A click starts, and since the click lands on that cover, the app underneath never notices. For the keyboard: Tab and the arrows
go through the windows, 1, 2 and 3 choose window, screen or selection, Enter starts, Escape leaves."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QCursor, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QRasterWindow, QRegion, QSurfaceFormat

from .outline import INK, LAVENDER, TALL, THICK, tag_font
from .system import MAC

DIM = QColor(12, 12, 10, 92)
MOVE_MS = 80
_ENDS = (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
LEAST = 60  # a selection smaller than this is a slip of the hand


def under(x: float, y: float, windows: list[dict]) -> dict | None:
    """The topmost window at a place on the screen. `windows` has the one in front first."""
    return next((w for w in windows if w["rect"][0] <= x < w["rect"][0] + w["rect"][2] and w["rect"][1] <= y < w["rect"][1] + w["rect"][3]), None)


def box(a: QPointF, b: QPointF) -> tuple[int, int, int, int]:
    return round(min(a.x(), b.x())), round(min(a.y(), b.y())), round(abs(a.x() - b.x())), round(abs(a.y() - b.y()))


class _Cover(QRasterWindow):
    def __init__(self, picker: Picker, screen):
        super().__init__()
        self.picker = picker
        self.setScreen(screen)
        self.setFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.X11BypassWindowManagerHint | Qt.WindowType.NoDropShadowWindowHint)
        f = QSurfaceFormat()
        f.setAlphaBufferSize(8)
        self.setFormat(f)
        self.setTitle("Click a window to take notes of it")
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(screen.geometry())
        self.back = None  # without a compositor nothing is see-through: show how the screen looked just now

    # Between this window's own units and the system's: pixels, or points on a Mac.
    @property
    def _scale(self) -> float:
        return 1.0 if MAC else self.devicePixelRatio()

    def real(self, p: QPointF) -> QPointF:
        return QPointF(self.screen().geometry().topLeft()) + p * self._scale

    def own(self, r: QRectF) -> QRectF:
        o, k = self.screen().geometry().topLeft(), self._scale
        return QRectF((r.x() - o.x()) / k, (r.y() - o.y()) / k, r.width() / k, r.height() / k)

    @property
    def whole(self) -> tuple[int, int, int, int]:
        g = self.screen().geometry()
        return g.x(), g.y(), round(g.width() * self._scale), round(g.height() * self._scale)

    def paintEvent(self, e) -> None:
        p, all_ = QPainter(self), QRect(0, 0, self.width(), self.height())
        p.setClipRegion(e.region())
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        if self.back:
            p.drawPixmap(all_, self.back)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        at = self.picker.at
        hole = self.own(at).toRect() & all_ if at else QRect()
        for r in QRegion(all_).subtracted(QRegion(hole)):
            p.fillRect(r, DIM)
        if hole.isEmpty():
            return
        if not self.back:
            p.fillRect(hole, QColor(0, 0, 0, 1))  # nearly nothing, because Windows lets clicks through where there is nothing at all
        frame = hole.adjusted(-THICK, -THICK, THICK, THICK) & all_
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        for r in QRegion(frame).subtracted(QRegion(frame.adjusted(THICK, THICK, -THICK, -THICK))):
            p.fillRect(r, QColor(LAVENDER))
        font, words = tag_font(), self.picker.words
        wide = min(QFontMetrics(font).horizontalAdvance(words) + 22, self.width())
        up = frame.y() - TALL + THICK >= 0
        tag = QRect(max(0, min(frame.x() + (frame.width() - wide) // 2, self.width() - wide)), frame.y() - TALL + THICK if up else frame.y(), wide, TALL)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(tag.x(), tag.y() - (0 if up else 8), tag.width(), TALL + 8), 8, 8)
        p.setClipRegion(QRegion(tag) & e.region())
        p.fillPath(shape, QColor(LAVENDER))
        p.setFont(font)
        p.setPen(QColor(INK))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, words)

    def mouseMoveEvent(self, e) -> None:
        self.picker.point(self, self.real(e.position()), bool(e.buttons() & Qt.MouseButton.LeftButton))

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.picker.press(self, self.real(e.position()))

    def mouseReleaseEvent(self, e) -> None:
        # When the button comes up, not down: otherwise its coming up would reach the app below.
        if e.button() == Qt.MouseButton.LeftButton:
            self.picker.release(self, self.real(e.position()))
        elif e.button() == Qt.MouseButton.RightButton:
            self.picker.leave()

    def keyPressEvent(self, e) -> None:
        if not e.isAutoRepeat() or e.key() not in _ENDS:
            self.picker.key(e.key(), bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier), down=True)

    def keyReleaseEvent(self, e) -> None:
        if not e.isAutoRepeat():
            self.picker.key_up(e.key())


class Picker(QObject):
    """open() with the windows there are, each with its "rect". `chosen` tells what was picked: one of them, or {"area": "screen" or "selection", "rect"}."""
    chosen = Signal(dict)
    left = Signal()
    changed = Signal()

    def __init__(self, desktop, name):
        super().__init__()
        self.desktop, self.name = desktop, name  # name(window): what to call it
        self.covers: list[_Cover] = []
        self.windows: list[dict] = []
        self.mode = "window"  # window | screen | selection
        self.hot: dict = {}
        self.at: QRectF | None = None  # where the outline is now, on its way to the hot one
        self.words = ""
        self._from: QPointF | None = None
        self.cover: _Cover | None = None  # the screen the pointer is on
        self._down = 0        # the key that will end this once it's let go
        self._slide = QVariantAnimation(self, duration=MOVE_MS, easingCurve=QEasingCurve.Type.OutCubic)
        self._slide.valueChanged.connect(self._move)
        self._grab = QTimer(self, interval=40)
        self._grab.timeout.connect(self._take_keyboard)
        self.still = False  # less movement was asked for

    @property
    def is_open(self) -> bool:
        return bool(self.covers)

    def open(self, windows: list[dict], mode: str = "window") -> None:
        self.windows, self.mode, self.hot, self.at, self.words, self._from = windows, mode, {}, None, "", None
        self._down = 0
        self.covers = [_Cover(self, s) for s in QGuiApplication.screens()]
        see_through = self.desktop.composited()
        for c in self.covers:
            c.back = None if see_through else c.screen().grabWindow(0)
            c.show()
            self.desktop.overlay(int(c.winId()))
            if hasattr(self.desktop, "click_through"):
                self.desktop.click_through(int(c.winId()), False)
            c.raise_()
        here = self._here()
        here.requestActivate()
        if hasattr(self.desktop, "to_front"):
            self.desktop.to_front(int(here.winId()))
        self._tries = 0
        self._grab.start()
        self.point(here, here.real(QPointF(QCursor.pos() - here.geometry().topLeft())), False)
        self.changed.emit()

    def _here(self) -> _Cover:
        return next((c for c in self.covers if c.geometry().contains(QCursor.pos())), self.covers[0])

    def _take_keyboard(self) -> None:
        """These windows are outside the window manager's reach on X11, so the keys have to be asked for. Not before the letter that opened this is let go."""
        self._tries += 1
        if not self.covers or self._here().setKeyboardGrabEnabled(True) or self._tries > 100:
            self._grab.stop()

    # --- what is under the pointer --------------------------------------------------------------------------
    def choose_mode(self, mode: str) -> None:
        if mode != self.mode:
            self.mode, self._from = mode, None
            self._go({}, jump=True)
            here = self._here()
            self.point(here, here.real(QPointF(QCursor.pos() - here.geometry().topLeft())), False)
            self.changed.emit()

    def point(self, cover: _Cover, p: QPointF, held: bool) -> None:
        if cover is not self.cover:
            self.cover = cover  # the choices follow the pointer to another screen
            self.changed.emit()
        if self.mode == "window":
            self._go(under(p.x(), p.y(), self.windows) or {})
        elif self.mode == "screen":
            self._go({"area": "screen", "rect": cover.whole})
        elif self._from and held:
            r = box(self._from, p)
            self._go({"area": "selection", "rect": r} if min(r[2:]) > 4 else {}, jump=True)

    def press(self, cover: _Cover, p: QPointF) -> None:
        if self.mode == "selection":
            self._from = p
            self._go({}, jump=True)

    def release(self, cover: _Cover, p: QPointF) -> None:
        self.point(cover, p, True)
        self._from = None
        if self.hot and min(self.hot["rect"][2:]) >= LEAST:
            self.choose()
        elif self.mode == "selection":
            self._go({}, jump=True)

    def escape(self) -> None:
        """Escape was pressed, as the watcher of the dictation key sees it. If it came here too, it counts when it comes up."""
        if self._down != Qt.Key.Key_Escape:
            self.leave()

    def key_up(self, key: int) -> None:
        """Like a click, these keys count when they come up: some apps look which keys are down when they get the keyboard back."""
        if key == self._down:
            self._down = 0
            if key == Qt.Key.Key_Escape:
                self.leave()
            elif self.hot:
                self.choose()

    def key(self, key: int, back: bool = False, down: bool = False) -> None:
        if key in _ENDS:
            self._down = key
            if not down:
                self.key_up(key)
        elif key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3):
            self.choose_mode({Qt.Key.Key_1: "screen", Qt.Key.Key_2: "window", Qt.Key.Key_3: "selection"}[key])
        elif key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Right, Qt.Key.Key_Left, Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = -1 if back or key in (Qt.Key.Key_Backtab, Qt.Key.Key_Left, Qt.Key.Key_Up) else 1
            if self.mode == "window" and self.windows:
                n = self.windows.index(self.hot) + step if self.hot in self.windows else 0 if step > 0 else -1
                self._go(self.windows[n % len(self.windows)])
            elif self.mode == "screen":
                n = next((i for i, c in enumerate(self.covers) if c.whole == self.hot.get("rect")), -1) + step
                self._go({"area": "screen", "rect": self.covers[n % len(self.covers)].whole})

    def _go(self, to: dict, jump: bool = False) -> None:
        if to == self.hot:
            return
        self.hot = to
        self.words = f"{self.name(to)}: click to take notes" if to and self.mode != "selection" else "Let go to take notes of this" if to else ""
        self._slide.stop()
        if not to:
            return self._move(None)
        end = QRectF(*to["rect"])
        if jump or self.at is None or self.still:
            self._move(end)
        else:
            self._slide.setStartValue(self.at)
            self._slide.setEndValue(end)
            self._slide.start()
        self.changed.emit()

    def _move(self, r: QRectF | None) -> None:
        before, self.at = self.at, r
        for c in self.covers:
            dirty = QRegion()
            for x in (before, r):
                if x is not None:
                    o = c.own(x).toAlignedRect().adjusted(-THICK - 1, -TALL - 2, THICK + 1, TALL + 2)
                    wide = max(0, 700 - o.width()) // 2  # the name can be wider than the window
                    dirty += QRegion(o) + QRegion(QRect(o.x() - wide, o.y(), o.width() + 2 * wide, 2 * TALL + 4))
            c.update(dirty)

    # --- the end ----------------------------------------------------------------------------------------------
    def choose(self) -> None:
        what = dict(self.hot)
        self._quiet()
        self.chosen.emit(what)  # the outline is put there first, so that it seems to stay
        self._close()

    def leave(self) -> None:
        if self.covers:
            self._quiet()
            self._close()
            self.left.emit()

    def _quiet(self) -> None:
        self._grab.stop()
        self._slide.stop()
        for c in self.covers:
            c.setKeyboardGrabEnabled(False)

    def _close(self) -> None:
        for c in self.covers:
            c.hide()
            c.deleteLater()
        self.covers, self.cover = [], None
        self.changed.emit()
