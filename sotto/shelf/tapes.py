"""recordings/2026-12-23 Weekly call/ with

    transcript.md     what was said, and what was on the slides, with the time of each
    notes.md          the notes, if there are any
    slides/  sound/   the pictures, and the sound if it's kept
    .recording.json   what only machines need: exact times, and what the speech model heard before it was tidied up

    ---
    title: Weekly call
    started: 2026-12-23 09:41:07
    ---

    **0:00 You** Hello, everyone.

    **0:12 Slide** ![](slides/0.12.jpg)

    > Numbers for the third quarter"""
from __future__ import annotations

import json
import re
import zlib
from collections import Counter
from datetime import datetime
from pathlib import Path

from .. import sheet
from .snippets import file_name, front
from .words import Mistake

TRANSCRIPT, NOTES, SIDE = "transcript.md", "notes.md", ".recording.json"
KINDS = ("lecture", "meeting", "talk")
FRONT = ("title", "started", "length", "kind", "private")
_STAMP = re.compile(r"\*\*(\d+:\d\d(?::\d\d)?)(?: ([^*\n]+))?\*\*(?: (.*))?$")
_PICTURE = re.compile(r"(?m)^!\[Slide at [^\]]*\]\(slides/[^)]*\)\n*")
_DAY = re.compile(r"\d{4}-\d\d-\d\d(?:$| )")


def voice(label: str, others: dict[str, str]) -> str:
    """Whose voice a name in the file stands for: one of `others` (voice -> name), or a new one."""
    if not label:
        return ""
    if m := re.fullmatch(r"Speaker (\d+)", label):
        return f"s{m[1]}"
    known = {"You": "you", "Call": "call"} | {name: v for v, name in others.items()}
    return known.get(label) or f"s{max([int(v[1:]) for v in others if v[1:].isdigit()], default=0) + 1}"


def titled(folder: str) -> str:
    """The title that is in the name of a recording's folder."""
    return re.sub(r" \(\d+\)$", "", _DAY.sub("", folder, count=1))


def folder_name(started: float, name: str) -> str:
    return f"{datetime.fromtimestamp(started):%Y-%m-%d} {file_name(name, 80)}"


def keys(marks: list[str]) -> list[str]:
    """Each its own, also if two are from the same second."""
    n: Counter = Counter()
    out = []
    for m in marks:
        n[m] += 1
        out.append(m if n[m] == 1 else f"{m} #{n[m]}")
    return out


def private(said: dict[str, str]) -> bool:
    return said.get("private", "").lower() in ("true", "yes", "on", "1")


def tidy(text: str) -> str:
    """Text as it comes back from a file."""
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()


def _guard(line: str) -> str:
    return "\\" + line if _STAMP.match(line) or line.startswith("\\") else line


def read_transcript(data: bytes) -> tuple[dict[str, str], str, list[tuple[str, str, str]]]:
    """What is at its top, what comes before the first time, and (time, who, text) for the rest. who is "Slide" for a slide."""
    if not data.strip():
        raise Mistake(1, "it's empty, so the recording has been left as it is. To delete it, delete its folder")
    said, body = front(data)
    lead: list[str] = []
    found: list[tuple[str, str, list[str]]] = []
    for line in body.split("\n"):
        if m := _STAMP.match(line.rstrip()):
            found.append((m[1], (m[2] or "").strip(), [m[3] or ""]))
        else:
            (found[-1][2] if found else lead).append(line[1:] if line.startswith("\\") else line)
    out = []
    for at, who, text in found:
        if who == "Slide":
            text = [re.sub(r"^> ?", "", line) for line in text[1:]]
        out.append((at, who, tidy("\n".join(text))))
    return said, "\n".join(lead).strip("\n"), out


def write_front(said: dict[str, str], now: dict[str, str]) -> str:
    """Ours first, and whatever else somebody has put there."""
    rows = {k: said[k] for k in FRONT if said.get(k)} | {k: v for k, v in now.items() if k not in FRONT}
    return "---\n" + "".join(f"{k}: {v}\n" for k, v in rows.items()) + "---\n\n" if rows else ""


def write_transcript(said: dict[str, str], entries: list[tuple[str, str, str, str]], now: bytes | None) -> bytes:
    """entries: (time, who, text, picture)"""
    before, lead, _ = read_transcript(now) if now and now.strip() else ({}, "", [])
    out = [write_front(said, before) + (f"{lead}\n\n" if lead.strip() else "")]
    for at, who, text, picture in entries:
        top = f"**{at}{f' {who}' if who else ''}**"
        if who == "Slide":
            out.append(f"{top}{f' ![](slides/{picture})' if picture else ''}\n\n" + ("".join(f"> {line}\n" if line else ">\n" for line in text.split("\n")) + "\n" if text else ""))
        else:
            first, *more = text.split("\n")
            out.append("\n".join([f"{top} {first}", *map(_guard, more)]).rstrip() + "\n\n")
    return ("".join(out).rstrip("\n") + "\n").encode()


def plain(written: str) -> str:
    """The notes without the slides that are put beside their topics."""
    return re.sub(r"\n{3,}", "\n\n", _PICTURE.sub("", written.replace("\r\n", "\n"))).strip()


def read_notes(data: bytes) -> tuple[dict[str, str], str]:
    if not data.strip():
        raise Mistake(1, "it's empty, so the notes have been left as they are. To delete them, delete the file")
    said, body = front(data)
    return said, plain(body)


def write_notes(said: dict[str, str], written: str, shown: list[dict], started: float, now: bytes | None) -> bytes:
    before = front(now)[0] if now and now.strip() else {}
    body = sheet.with_pictures(written, shown, "slides", started).strip()
    return ((write_front(said, before) or "---\n---\n\n" * body.startswith("---")) + body + "\n").encode()


def seconds(at: str) -> float:
    return float(sheet.seconds(at))


def side(folder: Path) -> dict:
    """What machines need, or nothing if it's missing or damaged."""
    try:
        got = json.loads((folder / SIDE).read_bytes())
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def started(folder: Path) -> float:
    """When the recording in this folder began, which is what tells it apart from all others. 0 if there's no recording in it."""
    if at := side(folder).get("started"):
        return float(at)
    for name in (TRANSCRIPT, NOTES):
        try:
            said = front((folder / name).read_bytes())[0]
        except OSError:
            continue
        except Mistake:  # it's said where, when the rest is read
            said = {}
        try:
            return datetime.strptime(said.get("started", ""), "%Y-%m-%d %H:%M:%S").timestamp()
        except ValueError:
            day = _DAY.match(folder.name)
            return datetime.fromisoformat(day[0].strip()).timestamp() + 12 * 3600 + zlib.crc32(folder.name.encode()) % 3600 if day else (folder / name).stat().st_mtime
    return 0
