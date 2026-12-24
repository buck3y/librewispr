"""What the small mark in a coding agent shows. For people without a window it is the whole interface, so it also says what was heard and where that goes."""
from __future__ import annotations

from sotto_cli.presence import MARK

_HEIGHTS = "▁▂▃▄▅▆▇█"
LONG = 60


def _bars(bands: list[float]) -> str:
    """The five bars, as high as the voice."""
    return "".join(_HEIGHTS[min(7, round(b * 7))] for b in bands[1:6]) if any(bands) else MARK


def _small(notice: str) -> str:
    return notice[:1].lower() + notice[1:] if notice[1:2].islower() or notice[1:2] in (" ", "'") else notice


def _list(names: list[str]) -> str:
    return " and ".join(names) if len(names) < 3 else f"{len(names)} agents"


def _short(words: str) -> str:
    words = " ".join(words.split())
    return words if len(words) <= LONG else words[:LONG - 1].rstrip() + "…"


def shown(engine, notes, cards, words: bool) -> str:
    """`words`: nothing else shows what was heard, so the mark does, for a moment."""
    view = cards.view if words else {"id": 0}
    if engine.state == "recording":
        to = f", for {view['who']}" if view["id"] > 3 else ". Say a name, then what to do" if view["id"] == 3 else ""
        return f"{_bars(engine.bands)} listening{to}" + (", but I can't hear you" if engine.quiet else "")
    if view["id"] == 1:
        return f"{MARK} {view['who']}: {_short(view['text'])}  (Esc stops it)"
    if view["id"] == 2:
        choices = "  ".join(f"{i} {c}" for i, c in enumerate(view["choices"], 1)) if len(view["choices"]) > 1 else "Enter sends it, Esc doesn't"
        return f"{MARK} {_small(view['who'])}  {choices}"
    if engine.state == "processing":
        return f"{MARK} tidying up"
    if engine.state == "notice":
        return f"{MARK} {_small(engine.notice)}"
    if notes.active:
        return f"{MARK} {'paused' if notes.paused else 'recording'} {notes.elapsed}"
    if waiting := cards.waiting():
        return f"{MARK} {_list(waiting)} {'asks' if len(waiting) == 1 else 'ask'}"
    return MARK
