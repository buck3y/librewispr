"""The recordings: a folder for each. Its name can change, by hand or because the recording got a title, so the index remembers which is which (shelf.path),
and the folder itself says when it was recorded."""
from __future__ import annotations

import errno
import json
import os
import shutil
import time
from pathlib import Path

from .. import sheet
from ..store import Store, clock
from . import swap, tapes
from .units import SKIP, Files, Unit, spares
from .words import Mistake

ROOT = "recordings"
STEADY_S = 3  # a folder that was changed this recently may still be on its way here


def _dirty(note: str) -> str:
    return f"UPDATE shelf SET dirty=dirty+1 WHERE name='{ROOT}/' || {note};"


TRIGGERS = [f"CREATE TRIGGER IF NOT EXISTS shelf_{name} AFTER {when} BEGIN {do} END" for name, when, do in (
    ("notes_insert", "INSERT ON notes", f"INSERT INTO shelf(name) VALUES('{ROOT}/' || NEW.id);"),
    ("notes_update", "UPDATE OF started, title, seconds, kind, written, private, file ON notes", _dirty("NEW.id")),
    # Its folder has to go. The number may be used again before that has happened.
    ("notes_delete", "DELETE ON notes", f"DELETE FROM shelf WHERE name='{ROOT}/' || OLD.id AND path='';"
                                        f"UPDATE OR REPLACE shelf SET name='gone/' || path, dirty=dirty+1 WHERE name='{ROOT}/' || OLD.id;"),
    ("parts_insert", "INSERT ON parts", _dirty("NEW.note")), ("parts_update", "UPDATE ON parts", _dirty("NEW.note")), ("parts_delete", "DELETE ON parts", _dirty("OLD.note")),
    ("slides_insert", "INSERT ON slides", _dirty("NEW.note")), ("slides_update", "UPDATE OF start, text ON slides", _dirty("NEW.note")), ("slides_delete", "DELETE ON slides", _dirty("OLD.note")))]


class Recording(Unit):
    """Its content: title, kind, private and notes, and "0:12 You" for what was said then."""
    kind, many = "paragraphs", True

    def __init__(self, home: Path, store: Store, note: int, path: str):
        super().__init__(home, store)
        self.note, self.name, self.path = note, f"{ROOT}/{note}", path

    @property
    def folder(self) -> Path:
        return self.home / self.path

    def paths(self) -> list[Path]:
        return [self.folder / name for name in (tapes.TRANSCRIPT, tapes.NOTES, tapes.SIDE)] if self.path else []

    def files(self) -> Files:
        had = super().files()
        if self.path and not self.folder.is_dir():  # that isn't an empty recording, see Mirror._recordings
            raise FileNotFoundError(errno.ENOENT, "It isn't there", str(self.folder))
        return had

    def spares(self) -> list[Path]:
        return spares(self.folder) if self.path else []

    def _entries(self) -> dict[str, tuple[str, int, dict]]:
        """Everything with a time, in order: key -> ("part" or "slide", its number, the row)"""
        rows = [("part", p) for p in self.store._all("SELECT * FROM parts WHERE note=? AND text<>''", self.note)] + [("slide", s) for s in self.store._all("SELECT * FROM slides WHERE note=?", self.note)]
        rows.sort(key=lambda r: (int(r[1]["start"]), r[0] == "part", r[1]["n"]))
        marks = [f"{clock(r['start'])} {'Slide' if what == 'slide' else tapes.WHO.get(r['who'], r['who'])}".strip() for what, r in rows]
        return {k: (what, r["n"], r) for k, (what, r) in zip(tapes.keys(marks), rows)}

    def parse(self, files: Files) -> dict:
        if not self.path:
            return {}
        out: dict = {}
        for name, read in ((tapes.TRANSCRIPT, tapes.read_transcript), (tapes.NOTES, tapes.read_notes)):
            data = files[self.folder / name]
            if data is None:
                continue
            try:
                said, *rest = read(data)
            except Mistake as e:
                raise Mistake(e.line, e.what, self.folder / name) from None
            if tapes.private(said):  # one of the two is enough
                out["private"] = True
            if name == tapes.NOTES:
                out |= {"notes": rest[0]} if rest[0] else {}
            else:
                out |= {"title": said["title"]} if said.get("title") else {}
                out["kind"] = said["kind"] if said.get("kind") in tapes.KINDS else "lecture"
                out |= {k: text for k, (_, _, text) in zip(tapes.keys([f"{at} {who}".strip() for at, who, _ in rest[1]]), rest[1])}
        return out

    def mine(self) -> dict:
        info = self.store.note(self.note)
        if not info:
            return {}
        said = {"title": " ".join(info["title"].split()), "kind": info["kind"], "private": bool(info["private"]), "notes": tapes.plain(info["written"])}
        return {k: v for k, v in said.items() if v} | {k: tapes.tidy(r["text"]) for k, (_, _, r) in self._entries().items()}

    def take(self, changes: dict, clashes: dict) -> None:
        here = self._entries()
        for key, value in changes.items():
            if key in ("title", "kind", "private", "notes"):
                if key == "notes" and key in clashes and clashes[key]:  # written again here, and changed by hand: both
                    value = f"{value}\n\n{clashes[key]}"
                if key != "kind" or value:
                    self.store.set_note(self.note, **{{"notes": "written"}.get(key, key): int(bool(value)) if key == "private" else value or ""})
            elif key in here:
                what, n, row = here[key]
                if what == "part":
                    self.store.set_part(self.note, n, value) if value else self.store.drop_part(self.note, n)
                elif value is None:
                    self.store.drop_slide(self.note, n)
                    Path(row["picture"]).unlink(missing_ok=True) if row["picture"] else None
                else:
                    self.store.set_slide(self.note, n, row["start"], row["picture"], value)
            elif value:  # a line with a time that somebody has written
                at, _, who = key.partition(" #")[0].partition(" ")
                n = max((r["n"] for r in self.store._all("SELECT n FROM parts WHERE note=?", self.note)), default=-1) + 1
                self.store.add_part(self.note, n, tapes.seconds(at), value, value, who={v: k for k, v in tapes.WHO.items()}.get(who, who))

    # --- the files -------------------------------------------------------------------------------------------------
    def _name(self) -> str:
        return self.store.notes(self.note)[0]["name"]

    def place(self) -> bool:
        """Has a folder, with the right name, and with everything that isn't text in it. True if that is another folder than before."""
        info, before = self.store.note(self.note), self.path
        if not info:
            return False
        want = tapes.folder_name(info["started"], self._name())
        if not self.path or tapes.titled(self.folder.name) != tapes.titled(want):
            path, n = f"{ROOT}/{want}", 2
            while not _free(self.home / path):
                path, n = f"{ROOT}/{want} ({n})", n + 1
            if self.path:
                os.rename(self.folder, self.home / path)
            self.path = path
        self.folder.parent.mkdir(exist_ok=True, mode=0o700)
        self.folder.mkdir(exist_ok=True, mode=0o700)
        first = self.folder / tapes.SIDE  # so that it can be recognised if this is as far as it gets
        if not first.exists():
            swap.write(first, self._side(info), None)
        self._carry()
        return self.path != before

    def _carry(self) -> None:
        """Pictures and sound were made in another folder, on this computer. They go into this one, and are deleted there once they're surely here."""
        work = self.store.work / ROOT / str(self.note)
        names: dict[str, None] = {}
        for s in self.store._all("SELECT n, start, picture FROM slides WHERE note=? AND picture<>'' ORDER BY start, n", self.note):
            now, name, n = Path(s["picture"]), sheet.picture(s), 2
            while name in names:
                name, n = f"{sheet.picture(s).removesuffix('.jpg')} ({n}).jpg", n + 1
            names[name] = None
            to = self.folder / "slides" / name
            if now == to:
                continue
            if now.exists() and not now.is_relative_to(self.home / ROOT):
                _bring(now, to)
            if to.exists():
                self.store.set_picture(self.note, s["n"], str(to))
                if work in now.parents:
                    now.unlink(missing_ok=True)
        for f in sorted(work.glob("*.wav")):
            n, ms, *more = f.stem.split("-")
            who = next((tapes.WHO[x] for x in more if x in tapes.WHO), "")
            t = int(ms) // 1000
            _bring(f, self.folder / "sound" / f"{t // 3600:02}.{t // 60 % 60:02}.{t % 60:02}{f' {who}' if who else ''} {n}.wav")
            f.unlink()
        for d in (work / "slides", work):
            try:
                d.rmdir()  # only when it's empty
            except OSError:
                pass

    def _side(self, info: dict) -> bytes:
        parts = self.store._all("SELECT n, start, raw, who, COALESCE((SELECT at FROM clocks c WHERE c.kind='part' AND c.note=p.note AND c.n=p.n), 0) AS at FROM parts p WHERE note=? AND text<>'' ORDER BY n", self.note)
        slides = self.store._all("SELECT n, start, picture, COALESCE((SELECT at FROM clocks c WHERE c.kind='slide' AND c.note=s.note AND c.n=s.n), 0) AS at FROM slides s WHERE note=? ORDER BY n", self.note)
        data = {"started": info["started"], "seconds": info["seconds"], "device": info["device"], "file": info["file"], "filed": info["filed"],
                "parts": [list(p.values()) for p in parts], "slides": [[s["n"], s["start"], Path(s["picture"]).name, s["at"]] for s in slides]}
        return (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode()

    def write(self, want: dict, had: Files) -> Files:
        info = self.store.note(self.note)
        transcript, notes, side = self.paths()
        told = {"private": "true"} if want.get("private") else {}
        out: Files = {side: self._side(info), notes: None}
        entries = [(clock(r["start"]), "Slide" if what == "slide" else tapes.WHO.get(r["who"], r["who"]), want[k], Path(r["picture"]).name if what == "slide" else "") for k, (what, _, r) in self._entries().items()]
        top = told | {"title": want.get("title", ""), "started": f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(info['started']))}", "length": clock(info["seconds"]), "kind": want["kind"]}
        out[transcript] = tapes.write_transcript(top, entries, had.get(transcript))
        if want.get("notes"):
            shown = [{**s, "at": clock(s["start"])} for s in self.store._all("SELECT * FROM slides WHERE note=? AND picture<>'' ORDER BY start", self.note)]
            out[notes] = tapes.write_notes(told, want["notes"], shown, info["started"], had.get(notes))
        # What says the same already stays as somebody has written it.
        for path in (transcript, notes):
            if had.get(path) and out[path] and (alone := {p: had[p] if p == path else None for p in self.paths()}) and self.parse(alone) == self.parse(alone | {path: out[path]}):
                out[path] = had[path]
        return out


def _free(path: Path) -> bool:
    """Nothing is there, or only the beginning of what we were doing when the power went."""
    return not os.path.lexists(path) or path.is_dir() and all(f.name.startswith(swap.OURS) for f in path.iterdir())


def _bring(now: Path, to: Path) -> None:
    """The same file in another place: whole, or not at all."""
    if to.exists() and to.stat().st_size == now.stat().st_size and swap.mark(swap.read(to)) == swap.mark(swap.read(now)):
        return
    to.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    new = to.parent / f"{swap.OURS}{now.name}"
    new.unlink(missing_ok=True)
    try:
        if now.stat().st_nlink > 1 and now.suffix != ".wav":  # an earlier version has it too. Only sound is large enough to share it
            raise OSError
        os.link(now, new)
        if new.stat().st_nlink == 2:
            new.chmod(0o600)
    except OSError:
        shutil.copyfile(now, new)
        new.chmod(0o600)
        with open(new, "rb+") as f:
            os.fsync(f.fileno())
    os.replace(new, to)


def remove(folder: Path) -> None:
    """The recording was deleted in Sotto. What somebody else has put into its folder stays."""
    for name in (tapes.NOTES, tapes.TRANSCRIPT, tapes.SIDE):
        (folder / name).unlink(missing_ok=True)
    for d in ("slides", "sound"):
        shutil.rmtree(folder / d, ignore_errors=True)
    try:
        folder.rmdir()
    except OSError:
        pass


def adopt(home: Path, store: Store, path: str) -> int:
    """A recording that came with the folder, from another computer or a backup. Returns its number here."""
    folder = home / path
    side = tapes.side(folder)
    unit = Recording(home, store, 0, path)
    said = unit.parse(unit.files())
    before = sorted(side.get("parts", []), key=lambda p: (int(p[1]), p[0]))
    exact = dict(zip(tapes.keys([f"{clock(p[1])} {tapes.WHO.get(p[3], p[3])}".strip() for p in before]), before))
    shown = sorted(side.get("slides", []), key=lambda s: (int(s[1]), s[0]))
    pictures = dict(zip(tapes.keys([f"{clock(s[1])} Slide" for s in shown]), shown))
    parts, slides, used = [], [], [p[0] for p in before]
    for key, text in said.items():
        if key in ("title", "kind", "private", "notes"):
            continue
        at, _, who = key.partition(" #")[0].partition(" ")
        if who == "Slide":
            n, start, name, when = pictures.get(key) or (max([s[0] for s in slides], default=0) + 1, tapes.seconds(at), f"{at.replace(':', '.')}.jpg", 0)
            slides.append((n, start, str(folder / "slides" / name) if (folder / "slides" / name).exists() else "", text, when))
        else:
            n, start, raw, who, when = exact.get(key) or (max([*used, *(p[0] for p in parts), -1]) + 1, tapes.seconds(at), text, {v: k for k, v in tapes.WHO.items()}.get(who, who), 0)
            parts.append((n, start, raw, text, who, when))
    title = said.get("title") or (tapes.titled(folder.name) if not side else "")
    return store.bring_note({"started": tapes.started(folder), "seconds": float(side.get("seconds") or max([p[1] for p in parts], default=0)), "title": title, "kind": said.get("kind", "lecture"), "written": said.get("notes", ""),
                             "private": int(said.get("private", False)), "device": str(side.get("device", "")), "file": str(side.get("file", "")), "filed": int(side.get("filed", -1))}, parts, slides)


def there(home: Path) -> dict[str, Path]:
    try:
        return {f"{ROOT}/{d.name}": d for d in (home / ROOT).iterdir() if d.is_dir() and not d.name.startswith(SKIP)}
    except (FileNotFoundError, NotADirectoryError):
        return {}


def steady(folder: Path) -> bool:
    newest = max((f.stat().st_mtime for f in (folder, *folder.iterdir())), default=0)
    return not 0 <= time.time() - newest < STEADY_S
