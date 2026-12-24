"""The outline around a window that is being looked at: a thin hollow frame and a small label, on top of everything.

Made of narrow windows, one for each side, rather than one see-through window the size of the screen: that costs next to no memory, works
without a compositor, and leaves nothing in the middle that could catch a click or end up in a picture."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QRasterWindow, QSurfaceFormat

from .system import MAC

THICK, TALL = 3, 24
LAVENDER, GREY, INK, EDGE = "#C9A9EE", "#A3A194", "#1A1A1A", "#59407A"
_FLAGS = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus
          | Qt.WindowType.X11BypassWindowManagerHint | Qt.WindowType.NoDropShadowWindowHint)


def around(window: QRect, room: QRect) -> tuple[list[QRect], QRect]:
    """The four sides just outside a window, and the whole frame. Where the screen ends, they lie on the window's own edge instead."""
    o = window.adjusted(-THICK, -THICK, THICK, THICK) & room
    return [QRect(o.x(), o.y(), o.width(), THICK), QRect(o.x(), o.bottom() - THICK + 1, o.width(), THICK),
            QRect(o.x(), o.y() + THICK, THICK, max(1, o.height() - 2 * THICK)), QRect(o.right() - THICK + 1, o.y() + THICK, THICK, max(1, o.height() - 2 * THICK))], o


def on_screen(rect: tuple[int, int, int, int]) -> tuple[QRect, QRect]:
    """A window's place in the units Qt counts in, and the screens it may use. Systems count in pixels, except for macOS."""
    window = QRect(*rect)
    screens = QGuiApplication.screens()
    if not MAC:
        def real(s):
            g = s.geometry()
            return QRect(g.topLeft(), g.size() * s.devicePixelRatio())
        s = next((s for s in screens if real(s).contains(window.center())), None) or max(screens, key=lambda s: (lambda c: c.width() * c.height())(real(s) & window))
        k, o = s.devicePixelRatio(), s.geometry().topLeft()
        window = QRect(o.x() + round((window.x() - o.x()) / k), o.y() + round((window.y() - o.y()) / k), round(window.width() / k), round(window.height() / k))
    room = QRect()
    for s in screens:
        if s.geometry().intersects(window):
            room |= s.geometry()
    return window, room


def real(window, part: QRect | None = None) -> QRect:
    """Where one of our own windows is, or a part of it, in the system's numbers."""
    g, o, k = window.geometry(), window.screen().geometry().topLeft(), 1.0 if MAC else window.devicePixelRatio()
    g = part.translated(g.topLeft()) if part else g
    return QRect(o + (g.topLeft() - o) * k, g.size() * k)


def tag_font() -> QFont:
    font = QFont("Figtree", weight=QFont.Weight.DemiBold)
    font.setPixelSize(13)
    font.setFeature(QFont.Tag("tnum"), 1)
    return font


class _Side(QRasterWindow):
    """A plain strip of colour."""

    def __init__(self, title: str = "Sotto outline", clicks: bool = False):
        super().__init__()
        self.setFlags(_FLAGS if clicks else _FLAGS | Qt.WindowType.WindowTransparentForInput)
        self.setTitle(title)
        self.color = LAVENDER
        f = QSurfaceFormat()  # see-through where it isn't painted, and window managers draw no shadow around such windows
        f.setAlphaBufferSize(8)
        self.setFormat(f)

    def paintEvent(self, _) -> None:
        QPainter(self).fillRect(QRect(0, 0, self.width(), self.height()), QColor(self.color))


class _Tag(_Side):
    """The label, or the button beside it."""

    def __init__(self, title: str, on_click: Callable[[], None] | None = None):
        super().__init__(title, clicks=on_click is not None)
        self.on_click, self.text, self.up = on_click, "", True
        self.font = tag_font()
        if on_click:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def wide(self) -> int:
        return QFontMetrics(self.font).horizontalAdvance(self.text) + 22

    def paintEvent(self, _) -> None:
        p, w, h = QPainter(self), self.width(), self.height()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(QRect(0, 0, w, h), Qt.GlobalColor.transparent)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Rounded away from the frame, square where it touches it.
        shape = QPainterPath()
        shape.addRoundedRect(0, 0 if self.up else -8, w, h + 8, 8, 8)
        p.fillPath(shape, QColor(INK if self.on_click else self.color))
        p.setFont(self.font)
        p.setPen(QColor("#E6CFFB" if self.on_click else INK))
        p.drawText(QRect(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, self.text)

    def mouseReleaseEvent(self, e) -> None:
        if self.on_click and e.button() == Qt.MouseButton.LeftButton:
            self.on_click()


class Outline(QObject):
    """show() puts it around a place on the screen, in the system's own numbers; hide() takes it away."""

    def __init__(self, desktop, on_change: Callable[[], None]):
        super().__init__()
        self.desktop, self._on_change = desktop, on_change
        self._sides: list[_Side] = []
        self._label: _Tag | None = None
        self._change: _Tag | None = None
        self._where: tuple | None = None
        self.paused = False
        self.frame = QRect()

    @property
    def windows(self) -> list[_Side]:
        return [*self._sides, self._label, self._change] if self._sides else []

    def _build(self) -> None:
        self._sides = [_Side() for _ in range(4)]
        self._label, self._change = _Tag("Sotto is taking notes"), _Tag("Change what Sotto takes notes of", self._on_change)
        self._change.text = "Change"
        for w in self.windows:
            w.create()
            self.desktop.overlay(int(w.winId()))
            if w is self._change and hasattr(self.desktop, "click_through"):
                self.desktop.click_through(int(w.winId()), False)

    def show(self, rect: tuple[int, int, int, int], text: str, paused: bool = False) -> None:
        if not self._sides:
            self._build()
        if paused != self.paused:
            self.paused = paused
            for w in self.windows:
                w.color = GREY if paused else LAVENDER
                w.update()
        window, room = on_screen(rect)
        label = self._label
        if text != label.text:
            wide, label.text = label.wide() if label.text else 0, text
            label.update()
            if label.wide() != wide:
                self._where = None
        if (window, room) != self._where:
            self._where = (window, room)
            sides, o = around(window, room)
            for w, r in zip(self._sides, sides):
                w.setGeometry(r)
            a, b = label.wide(), self._change.wide()
            up = o.y() - TALL + THICK >= room.y()
            x, y = max(room.x(), min(o.x() + (o.width() - a - b) // 2, room.right() - a - b)), o.y() - TALL + THICK if up else o.y()
            for w, r in ((label, QRect(x, y, a, TALL)), (self._change, QRect(x + a, y, b, TALL))):
                w.up = up
                w.setGeometry(r)
                w.update()
            self.frame = o
        for w in self.windows:
            if not w.isVisible():
                w.show()

    def lift(self) -> None:
        """Back on top, for window managers that put a window used just now above everything."""
        for w in self.windows:
            if w.isVisible():
                w.raise_()

    def hide(self) -> None:
        for w in self.windows:
            w.hide()
        self._where = None

    @property
    def visible(self) -> bool:
        return any(w.isVisible() for w in self.windows)

    def close(self) -> None:
        for w in self.windows:
            w.destroy()
        self._sides, self._label, self._change, self._where = [], None, None, None
