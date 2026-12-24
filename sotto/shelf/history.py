"""history/2026-12-23.md: what was said on a day, in order.

    # Tuesday, December 23, 2026

    ## 09:41:07 · ghostty · in my-project

    Fix the read selection function.

The day and the time are those of the clock on the wall at that moment, wherever that was, and they stay the same if the computer moves on to another time zone.
What the speech model heard, before it was tidied up, is in .kept/history/."""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime
from pathlib import Path

from ..store import Store, folder_name
from . import tapes
from .snippets import front
from .units import Files, Unit, digest, spares
from .words import Mistake

ROOT = "history"
OPEN_S = 3600  # how long a file may have been open in an editor
DAY = re.compile(r"\d{4}-\d\d-\d\d")
_HEAD = re.compile(r"## (\d\d?:\d\d(?::\d\d)?)(?: · (?!in )(.+?))?(?: · in (.+))?$")

_ROW = f"INSERT INTO shelf(name) SELECT '{ROOT}/' || %s WHERE NOT EXISTS (SELECT 1 FROM shelf WHERE name='{ROOT}/' || %s); UPDATE shelf SET dirty=dirty+1 WHERE name='{ROOT}/' || %s;"
_OF = "(SELECT day FROM lines WHERE id=%s.id)"
_WHEN = "strftime('%Y-%m-%d', {0}, 'unixepoch', 'localtime'), strftime('%H:%M:%S', {0}, 'unixepoch', 'localtime')"


def _dirty(day: str) -> str:
    return _ROW % (day, day, day)


TRIGGERS = [f"CREATE TRIGGER IF NOT EXISTS shelf_{name} AFTER {when} BEGIN {do} END" for name, when, do in (
    ("history_insert", "INSERT ON history", f"INSERT OR REPLACE INTO lines(id, day, at) VALUES(NEW.id, {_WHEN.format('NEW.ts')}); {_dirty(_OF % 'NEW')}"),
    ("history_update", "UPDATE OF text, app, folder ON history", _dirty(_OF % "NEW")),
    ("history_delete", "DELETE ON history", f"{_dirty(_OF % 'OLD')} DELETE FROM lines WHERE id=OLD.id;"),
    ("private_insert", "INSERT ON private_days", _dirty("NEW.day")), ("private_delete", "DELETE ON private_days", _dirty("OLD.day")))]
# For those that were there before. Every line gets its day once.
BEGIN = [f"INSERT INTO lines(id, day, at) SELECT id, {_WHEN.format('ts')} FROM history WHERE id NOT IN (SELECT id FROM lines)",
         f"INSERT INTO shelf(name) SELECT DISTINCT '{ROOT}/' || day FROM lines WHERE '{ROOT}/' || day NOT IN (SELECT name FROM shelf)"]


def _guard(line: str) -> str:
    return "\\" + line if _HEAD.match(line) or line.startswith("\\") else line


def read(data: bytes) -> tuple[dict[str, str], str, list[tuple[str, list[str]]]]:
    """What is at the top, what comes before the first time, and (time, [text, app, project]) for the rest."""
    if not data.strip():
        raise Mistake(1, "it's empty, so the day has been left as it is. To delete a day, delete its file")
    said, body = front(data)
    lead: list[str] = []
    found: list[tuple[str, str, str, list[str]]] = []
    for line in body.split("\n"):
        if m := _HEAD.match(line.rstrip()):
            found.append((":".join(f"{int(x):02}" for x in f"{m[1]}:00".split(":")[:3]), m[2] or "", m[3] or "", []))
        else:
            (found[-1][3] if found else lead).append(line[1:] if line.startswith("\\") else line)
    return said, "\n".join(lead).strip("\n"), [(at, [tapes.tidy("\n".join(text)), app, where]) for at, app, where, text in found if any(x.strip() for x in text)]


class Day(Unit):
    """Its content: for each dictation, "09:41:07" and exactly when -> [text, app, project], and whether the day is private. Two dictations can be from the same second,
    of two computers for example, so the time in the file alone doesn't say which is which. The file beside it does."""
    kind = "dictations"

    def __init__(self, home: Path, store: Store, day: str, learn=lambda: False):
        super().__init__(home, store)
        self.day, self.name, self.learn = day, f"{ROOT}/{day}", learn
        self.page, self.side = home / ROOT / f"{day}.md", home / ".kept" / ROOT / f"{day}.json"
        self._known: dict[str, list] = {}  # what machines have kept of those that are only in the file

    def paths(self) -> list[Path]:
        return [self.page, self.side]

    def spares(self) -> list[Path]:
        return spares(self.page.parent, self.day)

    def _rows(self) -> dict[str, dict]:
        rows = self.store._all("SELECT h.*, l.at FROM lines l JOIN history h ON h.id=l.id WHERE l.day=? AND h.text<>'' ORDER BY l.at, h.ts, h.id", self.day)
        return dict(zip(tapes.keys([f"{r['at']} {r['ts']!r}" for r in rows]), rows))

    def parse(self, files: Files) -> dict:
        data = files[self.page]
        self.many = data is not None  # a file that is gone is a day that was deleted. One that has lost most of it looks like an accident
        self._known = {}
        if data is None:
            return {}
        said, _, entries = read(data)
        return ({"private": True} if tapes.private(said) else {}) | self._which(entries, _side(files.get(self.side)))

    def _which(self, entries: list[tuple[str, list[str]]], side: list[list]) -> dict[str, list[str]]:
        """Which of the dictations here is each of those in the file?"""
        here: dict[str, dict[str, dict]] = {}
        for key, row in self._rows().items():
            here.setdefault(row["at"], {})[key] = row
        beside: dict[str, dict[str, list]] = {}
        for key, x in zip(tapes.keys([f"{x[0]} {x[1]!r}" for x in side]), side):
            beside.setdefault(x[0], {})[key] = x[1:]
        before: dict[str, dict[str, str]] = {}
        for key, mark in self.base.items():
            before.setdefault(key.split(" ")[0], {})[key] = mark
        found: list[str] = [""] * len(entries)
        # First those that say what was in the file already, then those that say what is here.
        for same in (lambda at, value: next((k for k, b in before.get(at, {}).items() if b == digest(value)), ""), lambda at, value: next((k for k, r in here.get(at, {}).items() if _value(r) == value), "")):
            for i, (at, value) in enumerate(entries):
                if not found[i] and (key := same(at, value)):
                    found[i] = key
                    for them in (before, here, beside):
                        them.get(at, {}).pop(key, None)
        for i, (at, _) in enumerate(entries):
            if found[i]:
                continue
            left, known = here.get(at, {}), beside.get(at, {})
            if known:
                found[i] = next(iter(known))
                x = known.pop(found[i])
                if left.pop(found[i], None) is None:  # not one of ours
                    self._known[found[i]] = x
            elif key := next((k for k in left if k in self.base), ""):  # changed by hand
                del left[key]
                found[i] = key
            else:
                found[i] = f"{at} new {i}"
        return dict(zip(found, (value for _, value in entries)))

    def mine(self) -> dict:
        return ({"private": True} if self.day in self.store.private_days() else {}) | {k: _value(r) for k, r in self._rows().items()}

    def overlooked(self, mine: dict, theirs: dict) -> list[str]:
        """Somebody had the file open in an editor, went on dictating, and saved. An editor that doesn't notice writes back the file as it was before, without the newest
        ones. That isn't deleting: whoever deletes the last thing they said has changed nothing else."""
        known = [k for k in mine if k != "private" and k in self.base]
        gone = [k for k in known if k not in theirs]
        edited = any(digest(v) != self.base.get(k) for k, v in theirs.items())
        if gone and edited and gone == known[-len(gone):] and time.time() - float(gone[0].split(" ")[1]) < OPEN_S:
            return gone
        return []

    def take(self, changes: dict, clashes: dict) -> None:
        here = self._rows()
        for key, value in changes.items():
            if key == "private":
                self.store.set_private_day(self.day, bool(value))
            elif value is None:
                self.store.delete_history(here[key]["id"])
            elif key in here:
                row, (text, app, where), (_, old_app, old_where) = here[key], value, _value(here[key])
                self.store.edit_history(row["id"], text, learn=self.learn())
                self.store.move_history(row["id"], app if app != old_app else row["app"], where if where != old_where else row["folder"])
        self.store.bring_history(self.day, [self._new(key.split(" ")[0], value, self._known.get(key)) for key, value in changes.items() if key not in here and key != "private" and value])

    def _new(self, at: str, value: list[str], known: list | None) -> tuple[str, dict]:
        """A dictation that is only in the file: it came from another computer, the index is new, or somebody has typed it in. known: what machines have kept of it."""
        text, app, where = value
        try:
            ts, raw, app_, folder, speech_s, latency_ms, polished, device = known
            app, folder = app_ if _plain(app_) == app else app, folder if _plain(folder_name(folder)) == where else where
        except (TypeError, ValueError):
            ts, raw, folder, speech_s, latency_ms, polished, device = _moment(self.day, at), text, where, 0.0, 0, 1, ""
        return at, {"ts": ts, "raw": raw, "text": text, "app": app, "words": len(text.split()), "speech_s": speech_s, "latency_ms": latency_ms, "polished": polished, "folder": folder, "device": device}

    def adopt(self, path: Path, data: bytes) -> str:
        """From two computers that share the folder: everything that isn't here yet."""
        beside = self.side.with_name(path.stem + ".json")
        side = _side(beside.read_bytes() if beside.exists() else None)
        beside.unlink(missing_ok=True)
        said, _, entries = read(data)
        self._known, here = {}, self._rows()
        found = self._which(entries, side)
        self.store.bring_history(self.day, [self._new(key.split(" ")[0], value, self._known.get(key)) for key, value in found.items() if key not in here])
        if tapes.private(said):
            self.store.set_private_day(self.day, True)
        return ""

    def write(self, want: dict, had: Files) -> Files:
        entries = {k: v for k, v in want.items() if k != "private"}
        now = had[self.page]
        before, lead, _ = read(now) if now and now.strip() else ({}, "", [])
        d = date.fromisoformat(self.day)
        title = f"# {d:%A}, {d:%B} {d.day}, {d.year}"
        if not entries and not want.get("private") and lead.strip() in ("", title):
            return {self.page: None, self.side: None}
        out = [tapes.write_front({"private": "true"} if want.get("private") else {}, before) + (lead or title) + "\n"]
        for key, (text, app, where) in entries.items():
            out.append(f"## {key.split(' ')[0]}{f' · {app}' if app else ''}{f' · in {where}' if where else ''}\n\n" + "\n".join(map(_guard, text.split("\n"))) + "\n")
        page = "\n".join(out).encode()
        side = [[r["at"], r["ts"], r["raw"], r["app"], r["folder"], r["speech_s"], r["latency_ms"], r["polished"], r["device"]] for k, r in self._rows().items() if k in entries]
        if now is not None and self.parse({self.page: now, self.side: had[self.side]}) == want:
            page = now
        return {self.page: page, self.side: ('{"said":[\n' + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in side) + "\n]}\n").encode()}


def _side(data: bytes | None) -> list[list]:
    """What machines have kept: [time, exactly when, what was heard, app, folder, …] in the order of the file. Nothing if it's missing or damaged."""
    try:
        return [x for x in json.loads(data or b"{}")["said"] if len(x) == 9]
    except (ValueError, KeyError, TypeError):
        return []


def _value(row: dict) -> list[str]:
    return [tapes.tidy(row["text"]), _plain(row["app"]), _plain(folder_name(row["folder"]))]


def _plain(name: str) -> str:
    """As it can stand in a heading."""
    name = " ".join(name.replace("·", " ").split())
    return name.removeprefix("in ")


def _moment(day: str, at: str) -> float:
    try:
        return datetime.fromisoformat(f"{day}T{at}").timestamp()
    except ValueError:  # 25:61
        return datetime.fromisoformat(f"{day}T12:00:00").timestamp()


def there(home: Path) -> dict[str, Path]:
    try:
        return {f"{ROOT}/{f.stem}": f for f in (home / ROOT).iterdir() if f.suffix == ".md" and DAY.fullmatch(f.stem) and _real(f.stem)}
    except (FileNotFoundError, NotADirectoryError):
        return {}


def _real(day: str) -> bool:
    try:
        return bool(date.fromisoformat(day))
    except ValueError:
        return False

