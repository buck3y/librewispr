"""Finding what matters in a window: the shared screen or the player, without the faces, the chat and the app's own controls around it.

Apps put their panes next to each other as rectangles, on a background of one exact colour. So the window is cut along lines of that colour
until solid rectangles are left. Faces give themselves away by moving all the time, and a gallery by being many tiles of one size. What
remains and is large enough is the shared screen. When a window has no such panes, as when a slide fills it, all of it is kept."""
from __future__ import annotations

import re
from collections import Counter

import numpy as np
from PySide6.QtCore import QRect
from PySide6.QtGui import QImage
from sotto_cli import project as spelling

from . import project, slides
from .learn import Personal, Term, unusual

_WIDE = 480       # the window is looked at in about this many steps across, without blending any, so that its colours stay exact
_LARGE = 0.12     # of the window: a shared screen is at least this big
_SAME = 0.06      # tiles of one gallery differ by less than this
_MOVED = 0.4      # this much of a pane in motion: a face or a film
Box = tuple[int, int, int, int]  # left, top, right, bottom


def _step(image: QImage) -> int:
    return max(1, round(image.width() / _WIDE))


def pixels(image: QImage, step: int) -> np.ndarray:
    """Every so many pixels of a picture: rows, columns, and blue, green, red."""
    i = image.convertToFormat(QImage.Format.Format_RGB32)
    a = np.frombuffer(i.constBits(), np.uint8).reshape(i.height(), i.bytesPerLine() // 4, 4)[::step, :i.width():step, :3]
    return a.astype(np.int16)


def _ground(a: np.ndarray, step: int) -> np.ndarray | None:
    """The app's background: a colour that fills whole lines and runs around the edge. A hairline between two panes isn't one."""
    found: Counter = Counter()
    for lines in (a, a.swapaxes(0, 1)):
        plain = (np.abs(lines - lines[:, lines.shape[1] // 2][:, None]).max(2) <= 2).mean(1) > 0.985
        found.update(tuple(int(v) for v in c) for c in lines[plain, lines.shape[1] // 2])
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    best = max((((np.abs(edge - np.array(c)).max(1) <= 2).mean(), c) for c, n in found.most_common(3) if n * step >= 4), default=(0, None))
    return np.array(best[1], np.int16) if best[0] > 0.4 else None  # a slide's paper or a side panel can fill lines too, but not run all around


def _runs(filled: np.ndarray) -> list[tuple[int, int]]:
    """Where a line of yes and no is yes, as (from, to)."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], filled.astype(np.int8), [0]))))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def _cut(m: np.ndarray, x: int = 0, y: int = 0, deep: int = 0) -> tuple[list[Box], list[Box]]:
    """Cuts a mask along its empty lines again and again. What is left: solid rectangles, and ragged bits such as letters."""
    solid: list[Box] = []
    ragged: list[Box] = []
    for top, bottom in _runs(m.mean(1) > 0.015):
        for left, right in _runs(m[top:bottom].mean(0) > 0.015):
            p, box = m[top:bottom, left:right], (x + left, y + top, x + right, y + bottom)
            if deep < 5 and min(p.shape) >= 8 and (len(_runs(p.mean(1) > 0.015)) > 1 or p.shape != m.shape and len(_runs(p.mean(0) > 0.015)) > 1):
                more = _cut(p, x + left, y + top, deep + 1)
                solid += more[0]
                ragged += more[1]
            elif min(p.shape) >= 8 and min(p[1].mean(), p[-2].mean(), p[:, 1].mean(), p[:, -2].mean()) > 0.9:
                solid.append(box)
            else:
                ragged.append(box)
    return solid, ragged


def _seams(a: np.ndarray) -> list[tuple[str, int]]:
    """Straight lines from edge to edge where one pane ends and another begins without a gap, such as the line beside a chat."""
    out = []
    for way, lines in (("y", a), ("x", a.swapaxes(0, 1))):
        first = lines[:, :1]
        plain = (np.abs(lines - first).max(2) <= 2).mean(1) > 0.97
        for i in np.flatnonzero(plain[1:-1]) + 1:
            for near in (i - 1, i + 1):
                if (np.abs(lines[near] - first[i]).max(1) <= 2).mean() < 0.1:
                    out.append((way, int(max(i, near))))
    return out


def panes(a: np.ndarray, step: int = 1) -> tuple[list[Box], bool]:
    """The solid rectangles in a window, such as a shared screen and the faces beside it. And whether there is large writing around them: then it's
    a slide with a picture on it that fills the window, and not an app."""
    h, w = a.shape[:2]

    def within(a: np.ndarray) -> tuple[list[Box], bool]:
        ground = _ground(a, step)
        if ground is None:
            return [], False
        solid, ragged = _cut(np.abs(a - ground).max(2) > 2)
        big = [b for b in ragged if 0.033 * h < b[3] - b[1] < 0.2 * h and b[2] - b[0] < 0.15 * w]
        return [b for b in solid if _area([b]) > 0.004 * h * w and (b[2] - b[0] < 0.985 * w or b[3] - b[1] < 0.985 * h)], len(big) > 3
    best, written = within(a)
    if _area(best) > 0.2 * h * w:
        return best, written
    for way, at in _seams(a):  # nothing yet: try each side of such a line by itself
        if not 0.1 < at / (h if way == "y" else w) < 0.95:
            continue
        for x, y, part in ((0, 0, a[:at] if way == "y" else a[:, :at]), (0, at, a[at:]) if way == "y" else (at, 0, a[:, at:])):
            found = [(b[0] + x, b[1] + y, b[2] + x, b[3] + y) for b in within(part)[0]] if min(part.shape[:2]) > 20 else []
            if _area(found) > max(_area(best), 0.2 * h * w):
                best, written = found, False
    return best, written


def _area(boxes: list[Box]) -> int:
    return sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes)


def shared_screen(boxes: list[Box], written: bool, moving: np.ndarray, size: tuple[int, int]) -> Box | None:
    """The pane that is a slide or a document. The whole window if it has no panes, None if there are only faces.
    `moving` says for a coarse grid over the window how much goes on there."""
    h, w = size
    whole = (0, 0, w, h)
    if _area(boxes) < 0.15 * h * w:
        return whole

    def busy(b: Box) -> float:
        rows, cols = moving.shape
        part = moving[b[1] * rows // h:max(b[1] * rows // h + 1, -(-b[3] * rows // h)), b[0] * cols // w:max(b[0] * cols // w + 1, -(-b[2] * cols // w))]
        return float(part.mean())
    faces = [b for b in boxes if busy(b) > _MOVED]
    still = sorted((b for b in boxes if b not in faces and _area([b]) >= _LARGE * h * w and 0.6 < (b[2] - b[0]) / (b[3] - b[1]) < 3.3), key=lambda b: -_area([b]))
    if not faces and (written or not still) or written and _area(boxes) < 0.35 * h * w:  # a slide with a photo on it, or with a speaker in its corner
        return whole
    if not still:
        return None
    best = still[0]

    def alike(b: Box) -> bool:
        return abs((b[2] - b[0]) / (best[2] - best[0]) - 1) < _SAME and abs((b[3] - b[1]) / (best[3] - best[1]) - 1) < _SAME
    if any(b is not best and alike(b) for b in boxes) or any(_area([f]) > _area([best]) for f in faces):  # someone with the camera off
        return None
    return best


def _same(a: np.ndarray, b: np.ndarray) -> bool:
    """The same slide, even if it was shown larger or smaller in between."""
    def soft(p):
        return sum(np.roll(np.roll(p.astype(float), i, 0), j, 1) for i in (-1, 0, 1) for j in (-1, 0, 1)) / 9
    d = np.abs(soft(a) - soft(b))[2:-2, 2:-2]
    return bool((d > 14).mean() < 0.012)


class Watcher:
    """Give it the window every few seconds. It answers "new", "more" or "" like slides.Watcher, and the part of the picture that is the slide."""

    def __init__(self):
        self._kept: list[np.ndarray] = []  # every slide so far, very small: going back to one isn't a new slide
        self._again = False                # the slide now on the screen is one from before
        self.start_over()

    def start_over(self) -> None:
        """Another window, or the same one arranged differently."""
        self._slide = slides.Watcher()
        self._last: np.ndarray | None = None
        self._moving = np.zeros((54, 96))
        self._where: Box | None = None
        self._found: Box | None = None  # the same, or None while there are only faces
        self._news = 9

    def look(self, image: QImage) -> tuple[str, QImage]:
        now, before = slides.small(image), self._last
        self._last = now
        if before is None or before.shape != now.shape:
            return "", image
        moved, usual = np.abs(now - before) > 6, self._moving > 0.15
        self._moving = self._moving * 0.8 + moved * 0.2
        step = _step(image)
        # Finding the panes is work, so only after something new happened: elsewhere than usual, or no longer where it was usual.
        self._news = 9 if (moved & ~usual).mean() > 0.01 or (usual & ~moved).mean() > 0.05 else self._news - 1
        if self._news > 0 or self._news % 12 == 0:
            a = pixels(image, step)
            self._found, self._size = shared_screen(*panes(a, step), self._moving > 0.15, a.shape[:2]), a.shape
        where, size = self._found, self._size
        if where is None:
            return "", image
        if self._where is None or max(abs(p - q) for p, q in zip(where, self._where)) > 0.012 * size[1]:
            kept = self._slide._kept
            self._where, self._slide = where, slides.Watcher()  # rearranged: what moved until now moved somewhere else
            self._slide._kept = kept
        l, t, r, b = (v * step for v in self._where)
        whole = self._where == (0, 0, size[1], size[0])
        part = image if whole else image.copy(QRect(l, t, min(r, image.width()) - l, min(b, image.height()) - t))
        look = slides.small(part)
        what = self._slide.look(look)
        if what and any(_same(k, look) for k in self._kept):
            self._again = True
            return "", part
        if what == "new" or what and self._again:
            self._kept.append(look)
            self._again = False
            return "new", part
        if what:
            self._kept[-1:] = [look]
        return what, part


# --- words on slides, for spelling ---------------------------------------------------------------------------

def names(words: str) -> list[str]:
    """What a slide says that isn't an everyday word: names, terms, identifiers."""
    code = re.findall(r"\b[A-Za-z]\w*_\w+\b|\b[a-z]+[A-Z]\w+\b", words)
    return list(dict.fromkeys([*code, *unusual(re.sub(r"\b\w*_\w*\b", " ", words))]))


def terms(seen: dict[str, int], known: Personal) -> list[Term]:
    """Those words as something to listen for. They were on the screen while people talked about them, so they count as often said."""
    mine = {t.word.lower() for t in known.terms}
    return [Term(w, uses=6 + n) for w, n in list(seen.items())[:300] if w.lower() not in mine and "_" not in w]


def spelled(seen: dict[str, int]) -> project.Project | None:
    """Identifiers with several parts, which people say word by word."""
    found = {spelling.letters(w): w for w in list(seen) if len(spelling.parts(w)) > 1}
    return project.Project(names=found) if found else None
