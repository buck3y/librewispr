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
from ..store import Store, _named, clock, label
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
    ("speakers_insert", "INSERT ON speakers", _dirty("(SELECT id FROM notes WHERE started=NEW.started)")),
    ("speakers_update", "UPDATE OF voices, names ON speakers", _dirty("(SELECT id FROM notes WHERE started=NEW.started)")),
    ("parts_insert", "INSERT ON parts", _dirty("NEW.note")), ("parts_update", "UPDATE ON parts", _dirty("NEW.note")), ("parts_delete", "DELETE ON parts", _dirty("OLD.note")),
    ("slides_insert", "INSERT ON slides", _dirty("NEW.note")), ("slides_update", "UPDATE OF start, text ON slides", _dirty("NEW.note")), ("slides_delete", "DELETE ON slides", _dirty("OLD.note")))]


class Recording(Unit):
    """Its content: title, kind, private and notes, "0:12" -> [who, text] for what was said then, and "0:15 Slide" -> its text."""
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
        names = self.store._speakers(self.note)["names"]  # one that somebody has given shows, also where all of it is one voice
        rows = [("part", {**p, "who": p["who"] or names.get(p["voice"], "")}) for p in self.store.parts(self.note)] + [("slide", s) for s in self.store._all("SELECT * FROM slides WHERE note=?", self.note)]
        rows.sort(key=lambda r: (int(r[1]["start"]), r[0] == "part", r[1]["start"], r[1]["n"]))
        marks = [f"{clock(r['start'])}{' Slide' if what == 'slide' else ''}" for what, r in rows]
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
                out |= {k: text if who == "Slide" else [who, text] for k, (_, who, text) in zip(tapes.keys([f"{at}{' Slide' if who == 'Slide' else ''}" for at, who, _ in rest[1]]), rest[1])}
        return out

    def mine(self) -> dict:
        info = self.store.note(self.note)
        if not info:
            return {}
        said = {"title": " ".join(info["title"].split()), "kind": info["kind"], "private": bool(info["private"]), "notes": tapes.plain(info["written"])}
        return {k: v for k, v in said.items() if v} | {k: tapes.tidy(r["text"]) if what == "slide" else [r["who"], tapes.tidy(r["text"])] for k, (what, _, r) in self._entries().items()}

    def take(self, changes: dict, clashes: dict) -> None:
        here = self._entries()
        who: dict[int, str] = {}  # paragraphs that somebody has given to somebody else
        for key, value in changes.items():
            if key in ("title", "kind", "private", "notes"):
                if key == "notes" and key in clashes and clashes[key]:  # written again here, and changed by hand: both
                    value = f"{value}\n\n{clashes[key]}"
                if key != "kind" or value:
                    self.store.set_note(self.note, **{{"notes": "written"}.get(key, key): int(bool(value)) if key == "private" else value or ""})
            elif key in here:
                what, n, row = here[key]
                if what == "part":
                    self.store.set_part(self.note, n, value[1]) if value and value[1] else self.store.drop_part(self.note, n)
                    if value and value[0] != row["who"]:
                        who[n] = value[0]
                elif value is None:
                    self.store.drop_slide(self.note, n)
                    Path(row["picture"]).unlink(missing_ok=True) if row["picture"] else None
                else:
                    self.store.set_slide(self.note, n, row["start"], row["picture"], value)
            elif value and not key.partition(" #")[0].endswith(" Slide"):  # a line with a time that somebody has written
                n = max((r["n"] for r in self.store._all("SELECT n FROM parts WHERE note=?", self.note)), default=-1) + 1
                self.store.add_part(self.note, n, tapes.seconds(key.split(" ")[0]), value[1], value[1])
                who[n] = value[0]
        if who:
            self._say_who(who, here)

    def _voices(self) -> dict[str, str]:
        """Everybody who speaks in it, and what they are called."""
        s = self.store._speakers(self.note)
        return {v: s["names"].get(v) or label(v) for v in s["voices"].values()}

    def _say_who(self, who: dict[int, str], here: dict) -> None:
        """A name that was changed everywhere is the name of that voice now. Changed in one place, that paragraph belongs to somebody else."""
        others = self._voices()
        for voice in others:
            theirs = {r["n"] for what, _, r in here.values() if what == "part" and r["voice"] == voice}
            now = {who.get(n) for n in theirs}
            if len(now) == 1 and (new := now.pop()) and new not in others.values():
                self.store.name_speaker(self.note, voice, new)
                who = {n: v for n, v in who.items() if n not in theirs}
        for n, name in who.items():
            others = self._voices()
            voice = tapes.voice(name, others)
            self.store.set_voice(self.note, n, voice)
            if voice and voice not in others and name != label(voice):
                self.store.name_speaker(self.note, voice, name)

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
            try:
                if self.path:
                    os.rename(self.folder, self.home / path)
                self.path = path
            except OSError:  # Windows doesn't rename a folder while somebody has a file in it open. It keeps its name, which harms nobody
                pass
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
            who = next((label(x) for x in more if x in ("you", "call") or x[:1] == "s" and x[1:].isdigit()), "")
            t = int(ms) // 1000
            _bring(f, self.folder / "sound" / f"{t // 3600:02}.{t // 60 % 60:02}.{t % 60:02}{f' {who}' if who else ''} {n}.wav")
            f.unlink()
        for d in (work / "slides", work):
            try:
                d.rmdir()  # only when it's empty
            except OSError:
                pass

    def _side(self, info: dict) -> bytes:
        parts = self.store._all("SELECT n, start, raw, COALESCE((SELECT at FROM clocks c WHERE c.kind='part' AND c.note=p.note AND c.n=p.n), 0) AS at FROM parts p WHERE note=? AND text<>'' ORDER BY n", self.note)
        slides = self.store._all("SELECT n, start, picture, COALESCE((SELECT at FROM clocks c WHERE c.kind='slide' AND c.note=s.note AND c.n=s.n), 0) AS at FROM slides s WHERE note=? ORDER BY n", self.note)
        written = self.store._all("SELECT title, written FROM notes WHERE id=?", self.note)[0]  # with "Speaker 2" in it, whatever they are called
        data = {"started": info["started"], **written, "seconds": info["seconds"], "device": info["device"], "file": info["file"], "filed": info["filed"],
                "speakers": self.store._speakers(self.note), "parts": [list(p.values()) for p in parts], "slides": [[s["n"], s["start"], Path(s["picture"]).name, s["at"]] for s in slides]}
        return (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode()

    def write(self, want: dict, had: Files) -> Files:
        info = self.store.note(self.note)
        transcript, notes, side = self.paths()
        told = {"private": "true"} if want.get("private") else {}
        out: Files = {side: self._side(info), notes: None}
        entries = [(clock(r["start"]), "Slide", want[k], Path(r["picture"]).name) if what == "slide" else (clock(r["start"]), *want[k], "") for k, (what, _, r) in self._entries().items() if k in want]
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
    folder, unit = home / path, Recording(home, store, 0, path)
    side, said = tapes.side(folder), unit.parse(unit.files())

    def known(what: str, mark: str) -> dict[str, list]:
        rows = sorted((r for r in side.get(what, []) if len(r) == 4), key=lambda r: (int(r[1]), r[1], r[0]))
        return dict(zip(tapes.keys([f"{clock(r[1])}{mark}" for r in rows]), rows))
    before, shown = known("parts", ""), known("slides", " Slide")
    who = side.get("speakers") or {}
    voices, names = dict(who.get("voices", {})), dict(who.get("names", {}))
    parts, slides = [], []
    for key, value in said.items():
        if key in ("title", "kind", "private", "notes"):
            continue
        at = key.split(" ")[0]
        if isinstance(value, str):
            n, start, name, when = shown.get(key) or (max([s[0] for s in slides], default=0) + 1, tapes.seconds(at), f"{at.replace(':', '.')}.jpg", 0)
            slides.append((n, start, str(folder / "slides" / name) if (folder / "slides" / name).exists() else "", value, when))
            continue
        n, start, raw, when = before.get(key) or (max([*(p[0] for p in before.values()), *(p[0] for p in parts), -1]) + 1, tapes.seconds(at), value[1], 0)
        parts.append((n, start, raw, value[1], when))
        if value[0] and str(n) not in voices:
            others = {v: names.get(v) or label(v) for v in voices.values()}
            voices[str(n)] = voice = tapes.voice(value[0], others)
            if voice not in others and value[0] != label(voice):
                names[voice] = value[0]
    title = said.get("title") or (tapes.titled(folder.name) if not side else "")
    as_shown = _named({"title": str(side.get("title", "")), "written": str(side.get("written", "")), "names": json.dumps(names)})
    title = side["title"] if side and as_shown["title"] == title else title
    notes = said.get("notes", "")
    notes = side["written"] if side and tapes.plain(as_shown["written"]) == notes else notes
    return store.bring_note({"started": tapes.started(folder), "seconds": float(side.get("seconds") or max([p[1] for p in parts], default=0)), "title": title, "kind": said.get("kind", "lecture"),
                             "written": notes, "private": int(said.get("private", False)),
                             "device": str(side.get("device", "")), "file": str(side.get("file", "")), "filed": int(side.get("filed", -1))}, parts, slides, {"voices": voices, "names": names, "maybe": dict(who.get("maybe", {}))})


def there(home: Path) -> dict[str, Path]:
    try:
        return {f"{ROOT}/{d.name}": d for d in (home / ROOT).iterdir() if d.is_dir() and not d.name.startswith(SKIP)}
    except (FileNotFoundError, NotADirectoryError):
        return {}


def steady(folder: Path) -> bool:
    newest = max((f.stat().st_mtime for f in (folder, *folder.iterdir())), default=0)
    return not 0 <= time.time() - newest < STEADY_S
