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

from . import project, slides
from .learn import Personal, Term, unusual

_WIDE = 480       # the window is looked at in about this many steps across, without blending any, so that its colours stay exact
_LARGE = 0.12     # of the window: a shared screen is at least this big
_SAME = 0.06      # tiles of one gallery differ by less than this
_MOVED = 0.4      # this much of a pane in motion: a face or a film
_OFTEN = 0.45     # in motion: at least three of the last looks. A new slide, or a player's buttons that come and go, change everything once or twice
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
            elif min(p.shape) >= 8 and _filled(p):
                solid.append(box)
            else:
                rows = np.flatnonzero(p.mean(1) > 0.015)  # as tall as it is, and not as what stands beside it
                ragged.append((box[0], box[1] + int(rows[0]), box[2], box[1] + int(rows[-1]) + 1) if len(rows) else box)
    return solid, ragged


def _written(marks: list[Box]) -> bool:
    """Whether a few of these stand in a line close to each other, as letters do. A page's icons and buttons don't."""
    marks = sorted(marks)
    for first in marks:
        n, last, tall = 1, first, first[3] - first[1]
        for m in marks:
            if last[2] <= m[0] < last[2] + tall and m[1] < first[3] and m[3] > first[1]:
                n, last = n + 1, m
        if n > 3:
            return True
    return False


def _filled(p: np.ndarray) -> bool:
    """A rectangle, and not letters. One side may have gaps: a speaker in black on a black page."""
    rows, cols = p.mean(1), p.mean(0)
    sides = sorted((rows[1:4].max(), rows[-4:-1].max(), cols[1:4].max(), cols[-4:-1].max()))  # an edge can be soft for a few pixels
    return bool(sides[0] > 0.9 or sides[0] > 0.4 and sides[1] > 0.9 and p.mean() > 0.8)


def _seams(a: np.ndarray) -> list[tuple[str, int]]:
    """Straight lines from edge to edge where one pane ends and another begins without a gap, such as the line beside a chat."""
    out = []
    for way, lines in (("y", a), ("x", a.swapaxes(0, 1))):
        first = lines[:, :1]
        plain = (np.abs(lines - first).max(2) <= 2).mean(1) > 0.97
        for i in np.flatnonzero(plain[1:-1]) + 1:
            for near in (i - 1, i + 1):
                if (np.abs(lines[near] - first[i]).max(1) <= 2).mean() < 0.7:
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
        drawn = np.abs(a - ground).max(2) > 2
        solid, ragged = _cut(drawn)
        big = [b for b in ragged if 0.033 * h < b[3] - b[1] < 0.2 * h and b[2] - b[0] < 0.15 * w
               and drawn[b[1]:b[3], b[0]:b[2]].any(1).mean() > 0.9]  # not bits of two lines, one above the other
        return [b for b in solid if _area([b]) > 0.004 * h * w and (b[2] - b[0] < 0.985 * w or b[3] - b[1] < 0.985 * h)], _written(big)
    best, written = within(a)
    if _area(best) > 0.2 * h * w:
        return _inside(a, step, best, written)
    for x, y, part in _strips(a):  # nothing yet: a browser has its own bars above and below the page, a call its chat at the side
        found = [(b[0] + x, b[1] + y, b[2] + x, b[3] + y) for b in within(part)[0]]
        if _area(found) > max(_area(best), _LARGE * h * w):
            best, written = found, False
    return _inside(a, step, best, written)


def _inside(a: np.ndarray, step: int, boxes: list[Box], written: bool) -> tuple[list[Box], bool]:
    """If one rectangle is nearly the whole window, it's probably the page in a browser. The player on that page is what matters."""
    for l, t, r, b in boxes:
        if _area([(l, t, r, b)]) > 0.7 * a.shape[0] * a.shape[1]:
            inner, letters = panes(a[t:b, l:r], step)
            if _area(inner) > _LARGE * a.shape[0] * a.shape[1] and not letters:
                return [(l + x, t + y, l + x2, t + y2) for x, y, x2, y2 in inner], False
    return boxes, written


def _strips(a: np.ndarray, deep: int = 0) -> list[tuple[int, int, np.ndarray]]:
    """The larger parts between such lines, and the parts of those: left, top, and the part."""
    h, w = a.shape[:2]
    out = []
    seams = _seams(a)
    for way, long in (("y", h), ("x", w)):
        at = sorted({0, long, *(i for v, i in seams if v == way)})
        ends = list(zip(at, at[1:]))
        # Between two lines, and also from an edge to each line: some lines only look like one, such as a rule across the page.
        for i, j in dict.fromkeys(ends + [(0, k) for k in at[1:-1]] + [(k, long) for k in at[1:-1]]):
            if j - i < max(20, 0.3 * long) or j - i == long:
                continue
            x, y, part = (0, i, a[i:j]) if way == "y" else (i, 0, a[:, i:j])
            out.append((x, y, part))
            if deep < 1:
                out += [(x + x2, y + y2, p) for x2, y2, p in _strips(part, deep + 1)]
    return out[:60]


def in_blur(a: np.ndarray) -> Box | None:
    """The shared screen in a call that fills the space around it with a blurred copy, as Jitsi Meet does. There is no background of one colour to cut
    along, but its four edges are the only long straight ones, and above and below it nothing is sharp."""
    h, w = a.shape[:2]

    def edges(lines: np.ndarray) -> np.ndarray:  # [i] is where line i differs from the one before it, or one of those next to it does
        sharp = np.zeros(lines.shape[:2], bool)
        sharp[1:] = np.abs(np.diff(lines, axis=0)).max(2) > 10
        near = sharp.copy()
        near[1:] |= sharp[:-1]
        near[:-1] |= sharp[1:]
        return near
    level, upright = edges(a), edges(a.swapaxes(0, 1))

    def lines(sharp: np.ndarray, least: float) -> list[int]:
        much = sharp.mean(1)
        groups = [range(i, j) for i, j in _runs(much > least)]
        return sorted({0, len(sharp), *(i for g in sorted(groups, key=lambda g: -max(much[list(g)]))[:9] for i in (g[0], max(g, key=lambda i: much[i]), g[-1]))})
    rows, cols = lines(level, 0.4), lines(upright, 0.35)

    def drawn(sharp: np.ndarray, at: int, a: int, b: int) -> float:  # how much of this side is an edge. At the window's own edge it can't be seen
        return 0.9 if at in (0, len(sharp)) else float(sharp[at, a:b].mean())

    def soft(t: int, b: int, l: int, r: int) -> bool:
        """Nothing sharp here, apart from a logo or a few buttons, and not simply one colour."""
        part = a[t:b, l:r]
        return (np.abs(np.diff(part, axis=1)).max(2) > 10).mean() < 0.08 and (np.abs(part - np.median(part, (0, 1))).max(2) > 6).mean() > 0.2
    best, most = None, 0.0
    for t in rows:
        for b in rows:
            if b - t < 0.4 * h or t < 0.02 * h or abs(t - (h - b)) > 0.08 * h:  # it stands in the middle
                continue
            for l in cols:
                for r in cols:
                    if not (r - l > 0.4 * w and 1.1 < (r - l) / (b - t) < 2.6):
                        continue
                    sides = drawn(level, t, l, r), drawn(level, b, l, r), drawn(upright, l, t, b), drawn(upright, r, t, b)
                    good = sum(sides) + 0.5 * (r - l) * (b - t) / (h * w)
                    if min(sides) > 0.85 and good > most and soft(0, t - 1, l, r) and soft(b + 2, h, l, r):
                        best, most = (l, t, r, b), good
    if not best:
        return None
    l, t, r, b = best

    def plain(part: np.ndarray) -> bool:
        """One colour: that is still the slide, with a bar at its side."""
        return part.size > 0 and bool((np.abs(part - np.median(part, (0, 1))).max(2) <= 6).mean() > 0.95)
    return 0 if l < 0.1 * w and plain(a[t:b, :max(l - 3, 0)]) else l, t, w if r > 0.9 * w and plain(a[t:b, r + 3:]) else r, b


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


def _same(a: np.ndarray, b: np.ndarray, where: np.ndarray) -> bool:
    """The same slide, even if it was shown larger or smaller in between. Looks only `where` nobody stands in front of it."""
    def soft(p):
        return sum(np.roll(np.roll(p.astype(float), i, 0), j, 1) for i in (-1, 0, 1) for j in (-1, 0, 1)) / 9
    rows = slice(2, -slides._BOTTOM)  # below that, subtitles and buttons come and go
    d, where = np.abs(soft(a) - soft(b))[rows, 2:-2], where[rows, 2:-2]
    return bool(where.mean() > 0.3 and (d[where] > 14).mean() < 0.012)


class Watcher:
    """Give it the window every few seconds. It answers "new", "more" or "" like slides.Watcher, and the part of the picture that is the slide."""

    def __init__(self):
        self.blurred = False               # it's an app that surrounds the shared screen with a blurred copy of it
        self._kept: list[tuple[np.ndarray, np.ndarray]] = []  # every slide so far, very small, and where it was visible: going back to one isn't a new slide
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
        self._missed = 0                   # for how many looks a slide that was there can't be found, because something lies across its edge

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
        if self._news > 0 or self._news % (3 if self._found is None else 12) == 0:
            a = pixels(image, step)
            boxes, written = panes(a, step)
            if self.blurred and _area(boxes) < 0.2 * a.shape[0] * a.shape[1]:
                box = in_blur(a)
                self._missed = 0 if box else self._missed + 1
                boxes, written = [box] if box else [], False
            self._found, self._size = shared_screen(boxes, written, self._moving > _OFTEN, a.shape[:2]), a.shape
            if self.blurred and not boxes and self._where and self._where != (0, 0, a.shape[1], a.shape[0]) and self._missed < 6:
                self._found = None  # the app's buttons are over it for a moment
        where, size = self._found, self._size
        if where is None:
            return "", image
        if self._where is None or max(abs(p - q) for p, q in zip(where, self._where)) > 0.012 * size[1]:
            self._where, self._slide = where, slides.Watcher(self._slide)  # rearranged: what moved until now moved somewhere else
        l, t, r, b = (v * step for v in self._where)
        whole = self._where == (0, 0, size[1], size[0])
        part = image if whole else image.copy(QRect(l, t, min(r, image.width()) - l, min(b, image.height()) - t))
        look = slides.small(part)
        what = self._slide.look(look)
        visible = self._slide._seen
        if what == "new" and any(_same(k, look, seen & visible) for k, seen in self._kept):
            self._again = True
            return "", part
        if what == "new" or what and self._again:
            self._kept.append((look, visible))
            self._again = False
            return "new", part
        if what:
            self._kept[-1:] = [(self._slide._kept, visible)]
        return what, part

    @property
    def redrawn(self) -> bool:
        """Whether the last new slide is the one before with much of it drawn differently. Then the same words don't make it the same slide."""
        return self._slide.redrawn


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
    found = {project._letters(w): w for w in list(seen) if len(project._parts(w)) > 1}
    return project.Project(names=found) if found else None
