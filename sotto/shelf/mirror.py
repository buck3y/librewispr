"""Keeps the files and the index the same, whichever of them was changed.

For every unit (units.py) the index remembers what both last agreed on, as a short hash of each thing in it. So it's plain who changed something since: what differs in the
file was changed by hand and goes into the index, what differs in the index was changed in Sotto and goes into the file, and if both did, the file wins, and nothing is
thrown away that somebody has written. It can stop at any point, and does the rest next time: comparing again gives the same answer.

What this never does: write over a file that it hasn't read, take a file with a mistake in it for an answer, or take a folder that isn't there for an empty one."""
from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import shutil
import socket
import time
from collections.abc import Callable
from pathlib import Path

from sotto_cli import places
from sotto_cli.places import short

from ..store import Store
from . import guide, history, recordings, swap, tapes, units
from .history import Day
from .recordings import Recording
from .units import CONFLICT, Learned, Settings, Snippets, Unit, Words, digest, spares
from .words import Mistake

SCHEMA = """
-- dirty: how many changes in the index aren't in the file yet. look: what the file looked like from outside when both were the same. base: what they agreed on. path: where a recording is
CREATE TABLE IF NOT EXISTS shelf(name TEXT PRIMARY KEY, dirty INTEGER NOT NULL DEFAULT 1, look TEXT NOT NULL DEFAULT '', base TEXT NOT NULL DEFAULT '{}', path TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS shelf_dirty ON shelf(dirty) WHERE dirty;
CREATE TABLE IF NOT EXISTS shelf_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
MARKER = "folder.json"   # in .kept: this folder is really here
MANY, FEW = 20, 3        # when more things, or more recordings or days, have vanished at once than this, and more than what's left, it's taken for an accident
FRESH_S = 2              # a file that was changed this recently may change again without looking any different
QUIET_S = 300
WATCHED = 400            # days, and as many recordings


class Away(Exception):
    """The folder isn't there: a drive that isn't connected, or somebody has moved it."""


class Vanished(Exception):
    def __init__(self, unit: Unit, n: int):
        super().__init__(f"{n} of your {unit.kind} are suddenly missing from it, so nothing has been deleted")


def compare(base: dict[str, str], mine: dict, theirs: dict) -> tuple[dict, dict, dict]:
    """What the files should say, what has to change in the index (None: it goes), and what the index had where both changed the same thing."""
    want, changes, clashes = {}, {}, {}
    for key in [*mine, *(k for k in theirs if k not in mine)]:
        m, t, b = mine.get(key), theirs.get(key), base.get(key)
        if m != t:
            if (digest(t) if t is not None else None) == b or t is None and digest(m) != b:  # the file is as we left it, or something was deleted there that has changed here since
                t = m
            else:
                changes[key] = t
                if m is not None and digest(m) != b:
                    clashes[key] = m
        if t is not None:
            want[key] = t
    return want, changes, clashes


class Mirror:
    """Used from one thread, which has its own connection to the index. news(kinds): these were changed by hand."""

    def __init__(self, home: Path, db: Path | str, config, put: Callable[[dict], None], news: Callable[[str], None] = lambda kind: None, busy: Callable[[], set[int]] = set):
        """busy: the recordings that aren't finished"""
        self.home, self.news, self.busy, self.learn = home, news, busy, lambda: config["learn"]
        self.store = Store(db)
        self.db = self.store.db
        self.db.execute("PRAGMA synchronous=NORMAL")  # if the power goes, the last few steps here are done again
        self.db.executescript(SCHEMA)
        me = hashlib.blake2b(f"{socket.gethostname()} {Path.home()}".encode(), digest_size=4).hexdigest()
        self.units: list[Unit] = [Settings(home, self.store, config, put), Words(home, self.store), Snippets(home, self.store), Learned(home, self.store, me)]
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO shelf(name) VALUES(?)", [(u.name,) for u in self.units])
            for t in [t for u in self.units for t in u.triggers] + recordings.TRIGGERS + history.TRIGGERS + history.BEGIN:
                self.db.execute(t)
            self.db.execute("INSERT INTO shelf(name) SELECT 'recordings/' || id FROM notes WHERE 'recordings/' || id NOT IN (SELECT name FROM shelf)")
        if self._meta("settings") != config.id:  # they were lost, or are new here: the file knows better
            with self.db:
                self.db.execute("UPDATE shelf SET base='{}', look='', dirty=dirty+1 WHERE name=?", (Settings.name,))
            self._set("settings", config.id)
        self._settings = ""
        self.trouble: dict[str, str] = {}
        self.notices: list[str] = []
        self.waiting = False  # something is on its way here: look again in a moment, and don't write a second one of it
        self._looked = False
        self._quiet_at = 0.0

    # --- the folder itself -------------------------------------------------------------------------------------
    def _meta(self, key: str) -> str:
        row = self.db.execute("SELECT value FROM shelf_meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else ""

    def _set(self, key: str, value: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO shelf_meta VALUES(?,?)", (key, value))

    def there(self) -> bool:
        """Is it the folder we know? A new one (True) gets everything we have, and gives everything it has."""
        kept = self.home / ".kept"
        said = swap.read(kept / MARKER)
        if said is None:
            if self._meta("folder"):
                raise Away
            self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
            kept.mkdir(exist_ok=True, mode=0o700)
            for d in (self.home, kept):
                with contextlib.suppress(OSError):  # some drives have no permissions
                    d.chmod(0o700)
            said = (json.dumps({"version": 1, "id": os.urandom(8).hex()}) + "\n").encode()
            if (found := swap.write(kept / MARKER, said, None)) is not None:
                said = found
            swap.write(self.home / guide.NAME, guide.TEXT.encode(), None)
            self._set("guide", swap.mark(guide.TEXT.encode()))
        try:
            id_ = str(json.loads(said)["id"])
        except (ValueError, KeyError, TypeError):
            id_ = swap.mark(said)
        if (new := swap.mark(guide.TEXT.encode())) != self._meta("guide"):  # a later version says more
            if (old := swap.read(self.home / guide.NAME)) is not None and swap.mark(old) == self._meta("guide"):
                swap.write(self.home / guide.NAME, guide.TEXT.encode(), old)
            self._set("guide", new)
        if id_ == self._meta("folder"):
            return False
        with self.db:
            self.db.execute("DELETE FROM shelf WHERE name LIKE 'gone/%'")
            self.db.execute("UPDATE shelf SET base='{}', look='', path='', dirty=dirty+1")
        self._set("folder", id_)
        return True

    def again(self) -> None:
        """The folder is gone for good: make it again from what the index has."""
        self._set("folder", "")

    def decide(self, name: str, keep: bool) -> None:
        """After something vanished: put it back, or let it go."""
        if keep and name in (recordings.ROOT, history.ROOT):
            here = (recordings if name == recordings.ROOT else history).there(self.home)
            with self.db:
                self.db.executemany("UPDATE shelf SET path='', base='{}', dirty=dirty+1 WHERE name=?",
                                    [(r["name"],) for r in self.db.execute("SELECT name, path FROM shelf WHERE name LIKE ? || '/%'", (name,)).fetchall() if (r["path"] or r["name"]) not in here])
        elif keep:
            with self.db:
                self.db.execute("UPDATE shelf SET base='{}', dirty=dirty+1 WHERE name=?", (name,))
        else:
            self._set(f"let go {name}", "1")

    def done(self) -> bool:
        """Has everything been here before? Says no only once."""
        before = self._meta("done")
        self._set("done", "1") if not before else None
        return bool(before)

    # --- what somebody asks for -------------------------------------------------------------------------------------
    def check(self) -> str:
        """Reads everything again, however old it looks, and compares it with the index. Returns what is there, in words."""
        with self.db:
            self.db.execute("UPDATE shelf SET look=''")
        self.round(look=True, last=True)
        count = lambda table: self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        parts = [(count("dictionary"), "word"), (count("snippets"), "snippet"), (count("history WHERE text<>''"), "dictation"), (count("notes"), "recording")]
        return ", ".join(f"{n:,} {what}{'' if n == 1 else 's'}" for n, what in parts)

    def move(self, to: Path) -> None:
        """Everything goes to another place. Raises OSError if that can't be, and then nothing has changed."""
        if to.is_relative_to(self.home) or self.home.is_relative_to(to):
            raise OSError(errno.EINVAL, "One of these folders would be inside the other")
        if to.exists() and any(to.iterdir()):
            raise OSError(errno.ENOTEMPTY, "There's something in that folder already. Give one that's empty, or a new name")
        if not self.round(look=True, last=True):
            raise OSError(errno.EBUSY, next(iter(self.trouble.values())))
        old, on_the_way = self.home, to.with_name(f"{swap.OURS}{to.name}")
        to.parent.mkdir(parents=True, exist_ok=True)
        if to.exists():
            to.rmdir()
        places.set_home(to, old)  # if the power goes from here on, it's found in the place where it is
        try:
            os.rename(old, to)
        except OSError:  # another drive: copy it, compare, and only then use it
            shutil.rmtree(on_the_way, ignore_errors=True)
            try:
                shutil.copytree(old, on_the_way)
                there = {p.relative_to(on_the_way): p for p in on_the_way.rglob("*") if p.is_file()}
                for p in old.rglob("*"):
                    if p.is_file() and swap.mark(swap.read(there[p.relative_to(old)])) != swap.mark(p.read_bytes()):
                        raise OSError(errno.EIO, f"The copy of {p.name} isn't the same")
                os.sync() if hasattr(os, "sync") else None
                os.rename(on_the_way, to)
            except (OSError, KeyError, shutil.Error) as e:
                shutil.rmtree(on_the_way, ignore_errors=True)
                places.set_home(old)
                raise e if isinstance(e, OSError) and e.strerror else OSError(errno.EIO, "Not everything could be copied") from None
            (old / ".kept" / MARKER).rename(old / ".kept" / "moved.json")  # what is left there isn't used again by accident
        places.set_home(to)
        self.home = to
        for u in self.units:
            u.home = to
        with self.db:
            self.db.execute("UPDATE slides SET picture=? || substr(picture, ?) WHERE substr(picture, 1, ?)=?", (str(to), len(str(old)) + 1, len(str(old)) + 1, f"{old}{os.sep}"))
            self.db.execute("UPDATE shelf SET look=''")

    # --- one unit -----------------------------------------------------------------------------------------------
    def _look(self, unit: Unit) -> str:
        """Without reading. Empty if a file has only just been changed: a second change right after it might not show."""
        looks = [(p.name, swap.look(p)) for p in unit.paths()]
        newest = max((int(x.split()[0]) for _, x in looks if x), default=0)
        return "" if time.time_ns() - newest < FRESH_S * 1e9 else digest(looks)

    def settle(self, unit: Unit) -> None:
        """Bring both sides to the same."""
        for _ in range(8):
            row = self.db.execute("SELECT * FROM shelf WHERE name=?", (unit.name,)).fetchone()
            look = self._look(unit)
            if not row["dirty"] and look and look == row["look"]:
                return
            had = unit.files()
            if not (self.home / ".kept" / MARKER).exists():  # it went away just now
                raise Away
            base = unit.base = json.loads(row["base"]) if not unit.quiet else {}
            theirs, mine = unit.parse(had), unit.mine()
            for key in unit.overlooked(mine, theirs):  # as if it had never been in the file: it's written again
                del base[key]
            gone = sum(k not in theirs and k in mine for k in base)
            if unit.many and gone > MANY and gone > len(theirs):
                if not self._meta(f"let go {unit.name}"):
                    raise Vanished(unit, gone)
                self._set(f"let go {unit.name}", "")
            want, changes, clashes = compare(base, mine, theirs)
            if changes:
                unit.take(changes, clashes)
                self.news(unit.kind)
                now = unit.mine()
                base = {k: b for k, b in base.items() if k not in changes} | {k: digest(v) for k, v in changes.items() if v is not None and k in now}
                with self.db:
                    self.db.execute("UPDATE shelf SET base=? WHERE name=?", (json.dumps(base), unit.name))
                continue  # see what that has made of it
            if unit.place():
                with self.db:
                    self.db.execute("UPDATE shelf SET path=? WHERE name=?", (unit.path, unit.name))
                continue
            new = {p: data for p, data in unit.write(want, had).items() if data != had.get(p)}
            if not all([self._swap(p, data, had.get(p)) for p, data in new.items()]):
                continue  # somebody has saved one of them just now
            look = "" if new else look  # see _look: next time
            with self.db:
                if not want and isinstance(unit, Day):
                    return self.db.execute("DELETE FROM shelf WHERE name=? AND dirty=?", (unit.name, row["dirty"]))
                self.db.execute("UPDATE shelf SET dirty=CASE dirty WHEN ? THEN 0 ELSE dirty END, look=?, base=? WHERE name=?",
                                (row["dirty"], look, json.dumps({k: digest(v) for k, v in want.items()}), unit.name))
            return
        raise OSError(errno.EBUSY, "Something else keeps changing it")

    def _swap(self, path: Path, data: bytes | None, was: bytes | None) -> bool:
        if data is None:
            if swap.read(path) != was:
                return False
            swap.remove(path)
            return True
        return swap.write(path, data, was) is None

    # --- all of them -------------------------------------------------------------------------------------------
    def round(self, look: bool = False, last: bool = False) -> bool:
        """Settle what has changed. look: in the files as well, not only here. last: Sotto is closing, so don't put anything off. True if nothing is left to do."""
        try:
            look = self.there() or look or not self._looked  # what is there comes first, or it would be written a second time
            if (now := digest(self.units[0].mine())) != self._settings:  # they aren't in the database, so nothing points at them
                self._settings = now
                self._point(self.units[0].name)
            with swap.alone(self.home / ".kept"):
                if look and not self._looked:  # what a crash has left
                    for d in (self.home, *(self.home / d for d in ("styles", "snippets", history.ROOT, ".kept", ".kept/" + history.ROOT)), *(d / x for d in recordings.there(self.home).values() for x in (".", "slides", "sound"))):
                        swap.tidy(d)
                if look:
                    self.trouble = {}
                    self._recordings()
                    self._days()
                    self._looked = True
                self._remove()
                now = [u for u in self.units if look or self._dirty(u)] + self._each(look)
                if not last and time.monotonic() - self._quiet_at < QUIET_S and self._quiet_at:
                    now = [u for u in now if not u.quiet]
                elif any(u.quiet for u in now):
                    self._quiet_at = time.monotonic()
                self.trouble = {k: v for k, v in self.trouble.items() if k not in {"", *(u.name for u in now)}}
                spare = look and any(spares(d) for d in (self.home, *(self.home / d for d in ("styles", "snippets", history.ROOT)), *recordings.there(self.home).values()))
                unread = self._meta("learned") != self._meta("folder")  # what was learned, by an index that isn't there any more
                for unit in now:
                    if unread and unit.quiet:
                        if self.trouble:  # it needs the words
                            continue
                        self.store.relearn(units.learned(self.home))
                        self._set("learned", self._meta("folder"))
                    self._try(unit)
                    if spare:
                        self._conflicts(unit)
        except Away:
            self.trouble = {"": f"{short(self.home)} isn't there. If it's on a drive, connect that. Sotto goes on with its own copy"}
        except (OSError, TimeoutError) as e:
            self.trouble[""] = f"Sotto can't use {short(self.home)}: {e.strerror if isinstance(e, OSError) and e.strerror else e}. Nothing is lost: it goes there as soon as that works again"
        return not self.trouble

    def _conflicts(self, unit: Unit) -> None:
        """Two computers that share the folder, through Syncthing or the like, changed the same file. Both versions count, and the spare one is put aside."""
        for path in unit.spares():
            try:
                said = unit.adopt(path, path.read_bytes())
            except (Mistake, OSError) as e:
                said = f"{path.name} is another version of it that Sotto can't read ({e})"
            aside = self.home / ".kept" / "aside"
            aside.mkdir(exist_ok=True, mode=0o700)
            to, n = aside / path.name, 2
            while to.exists():
                to, n = aside / f"{path.stem} {n}{path.suffix}", n + 1
            path.rename(to)
            if said:
                which = path.with_name(CONFLICT.sub("", path.name))
                self.notices.append(f"{short(which)} was changed on two computers. {said.replace(path.name, short(to))}")

    # --- recordings -----------------------------------------------------------------------------------------------------
    def _each(self, look: bool) -> list[Unit]:
        """Those that are finished, and have changed, or with `look` all of them."""
        days = self.db.execute("SELECT name, base FROM shelf WHERE name LIKE 'history/%' AND (dirty OR ?) ORDER BY name DESC", (look,)).fetchall()
        here = history.there(self.home) if history.ROOT in self.trouble else {}
        rows, busy = self.db.execute("SELECT name, path FROM shelf WHERE name LIKE 'recordings/%' AND (dirty OR ?)", (look,)).fetchall(), self.busy()
        return [Day(self.home, self.store, r["name"].split("/")[1], self.learn) for r in days if history.ROOT not in self.trouble or r["base"] == "{}" or r["name"] in here] + [
            Recording(self.home, self.store, n, r["path"]) for r in rows if (n := int(r["name"].split("/")[1])) not in busy and ((self.home / r["path"]).is_dir() if r["path"] else not self.waiting)]

    def _days(self) -> None:
        """Which days have come with the folder, and which were deleted there?"""
        rows = {r["name"]: r["base"] != "{}" for r in self.db.execute("SELECT name, base FROM shelf WHERE name LIKE 'history/%'")}
        here = history.there(self.home)
        with self.db:
            self.db.executemany("INSERT INTO shelf(name) VALUES(?)", [(name,) for name in here if name not in rows])
        self._few([name for name, was in rows.items() if was and name not in here], len(here), history.ROOT, "days")

    def _few(self, lost: list[str], left: int, root: str, what: str) -> bool:
        """Were these deleted by somebody who meant it?"""
        self.trouble.pop(root, None)
        if len(lost) <= FEW or len(lost) <= left:
            return True
        if self._meta(f"let go {root}"):
            self._set(f"let go {root}", "")
            return True
        self.trouble[root] = f"{short(self.home / root)}: {len(lost)} of your {what} are suddenly missing from it, so nothing has been deleted"
        return False

    def _remove(self) -> None:
        """Folders of recordings that were deleted in Sotto."""
        for r in self.db.execute("SELECT name, path FROM shelf WHERE name LIKE 'gone/%'").fetchall():
            recordings.remove(self.home / r["path"])
            with self.db:
                self.db.execute("DELETE FROM shelf WHERE name=?", (r["name"],))

    def _recordings(self) -> None:
        """Which folders are new, have another name, or are gone?"""
        rows = {r["name"]: r["path"] for r in self.db.execute("SELECT name, path FROM shelf WHERE name LIKE 'recordings/%'")}
        gone = {r["path"] for r in self.db.execute("SELECT path FROM shelf WHERE name LIKE 'gone/%'")}
        here, self.waiting = recordings.there(self.home), False
        began = {f"recordings/{n['id']}": n["started"] for n in self.store._all("SELECT id, started FROM notes")}
        for path in [p for p in here if p not in gone and p not in rows.values()]:
            folder = here[path]
            if not (at := tapes.started(folder)):
                continue
            if not recordings.steady(folder):
                self.waiting = True
                continue
            near = 0.001 if tapes.side(folder) else 1  # what somebody can read is only exact to the second
            name = next((n for n, began_at in began.items() if n in rows and abs(began_at - at) < near), None)
            if name and rows[name] in here:
                continue  # a copy of one that is still there
            if not name:
                try:
                    name = f"recordings/{recordings.adopt(self.home, self.store, path)}"
                except Mistake as e:
                    self.trouble[f"new {path}"] = f"{short(e.path or folder)}, {e}"
                    continue
                self.news(Recording.kind)
            elif rows[name] and tapes.titled(folder.name) != tapes.titled(rows[name].split("/", 1)[1]):  # somebody gave it another name
                self.store.set_note(int(name.split("/")[1]), title=tapes.titled(folder.name))
                self.news(Recording.kind)
            with self.db:
                self.db.execute("UPDATE shelf SET base=CASE path WHEN '' THEN '{}' ELSE base END, path=?, look='' WHERE name=?", (path, name))
            rows[name] = path
        lost = [n for n, path in rows.items() if path and path not in here]
        for name in lost if self._few(lost, len(here), recordings.ROOT, "recordings") else []:
            with self.db:
                self.db.execute("DELETE FROM shelf WHERE name=?", (name,))
            self.store.delete_note(int(name.split("/")[1]))
            shutil.rmtree(self.store.work / name, ignore_errors=True)  # with the file for an agent, if there was one
            self.news(Recording.kind)

    def _point(self, name: str) -> None:
        with self.db:
            self.db.execute("UPDATE shelf SET dirty=dirty+1 WHERE name=?", (name,))

    def _dirty(self, unit: Unit) -> bool:
        return bool(self.db.execute("SELECT 1 FROM shelf WHERE name=? AND dirty", (unit.name,)).fetchone())

    def _try(self, unit: Unit) -> None:
        began = time.monotonic()
        try:
            self.settle(unit)
        except Mistake as e:
            self.trouble[unit.name] = f"{short(e.path or self.home / unit.name)}, {e}"
        except Vanished as e:
            self.trouble[unit.name] = f"{short(self.home / unit.name)}: {e}"
        except OSError as e:
            if e.errno in (errno.ENOSPC, errno.EDQUOT, errno.EROFS, errno.EIO):  # the same for all of them
                raise
            self.trouble[unit.name] = f"{short(Path(e.filename) if e.filename else self.home / unit.name)}: {e.strerror}. Nothing is lost: Sotto tries again"
        time.sleep(min(0.05, time.monotonic() - began))  # the interface goes first

    def left(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM shelf WHERE dirty").fetchone()[0]

    def watched(self) -> list[Path]:
        """What to keep an eye on: the folders, for what comes and goes, and the files, for editors that write into them. The oldest are left to the look every few minutes."""
        out = [self.home, *(self.home / d for d in ("styles", "snippets", recordings.ROOT, history.ROOT))]
        for u in self.units:
            if not u.quiet:
                out += u.paths()
        out += [path for _, path in sorted(history.there(self.home).items(), reverse=True)[:WATCHED]]
        for _, path in sorted(recordings.there(self.home).items(), reverse=True)[:WATCHED]:
            out += [path, path / tapes.TRANSCRIPT, path / tapes.NOTES]
        return [p for p in out if p.exists()]
