"""A damaged database, after a disk error or a copy that was made while it was in use: what can still be read of it goes into a new one, and the old file is put aside."""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import suppress
from pathlib import Path

from .config import DATA_DIR
from .store import Store

OTHERS = ("", "-wal", "-shm")  # the files of one database


def opened(at: Path | None = None) -> tuple[Store, str]:
    """The database, and what to tell the user if it was damaged. A full disk or another program that holds it is no damage: that raises OperationalError, and nothing is touched."""
    at, store = at or DATA_DIR / "sotto.db", None
    at.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        store = Store(at)
        # 50 ms for 12,000 dictations and 60 recordings. If only the index of what was said isn't as SQLite wants it, nothing is lost and nobody has to hear of it.
        if all(r[0] == "ok" or "inverted index" in r[0] for r in store.db.execute("PRAGMA quick_check")):
            return store, ""
    except sqlite3.OperationalError:
        raise
    except sqlite3.DatabaseError:  # "malformed", or not a database at all
        pass
    if store:
        store.db.close()  # Windows moves no file that is open
    new, aside = at.with_name("sotto.new.db"), at.with_name(f"sotto.damaged-{time.strftime('%Y%m%d-%H%M%S')}.db")
    _drop(new)
    try:
        _copy(at, new)
    except BaseException:  # no room for it: the damaged one stays, and there's another try at the next start
        _drop(new)
        raise
    for end in OTHERS:
        with suppress(FileNotFoundError):
            os.replace(f"{at}{end}", f"{aside}{end}")
    os.replace(new, at)
    store = Store(at)
    said, recorded = store.db.execute("SELECT COUNT(*) FROM history").fetchone()[0], len(store.notes())
    return store, f"What could still be read is here again: {said:,} dictation{'s' * (said != 1)}, {recorded:,} recording{'s' * (recorded != 1)}. The old file is still there."


def _drop(path: Path) -> None:
    for end in OTHERS:
        Path(f"{path}{end}").unlink(missing_ok=True)


def _rows(db: sqlite3.Connection, table: str) -> list[sqlite3.Row]:
    """All that can be read. At a hole it jumps ahead, twice as far each time, until there's ground again."""
    got, after, jump = [], 0, 1
    while jump < 2**40:
        try:
            for row in db.execute(f"SELECT rowid AS _at, * FROM {table} WHERE rowid>? ORDER BY rowid", (after,)):
                got.append(row)
                after, jump = row["_at"], 1
            break
        except sqlite3.Error:
            after, jump = after + jump, jump * 2
    return got


def _copy(old: Path, path: Path) -> None:
    """The index of what was said is left out, because it's made again by itself. So is what sync knows: it looks at everything again, and brings back what was lost here. With
    the old list it would take that for deleted, and delete it on all devices."""
    new, db = Store(path), sqlite3.connect(old)
    db.row_factory, db.text_factory = sqlite3.Row, lambda b: b.decode("utf-8", "replace")
    try:
        db.execute("PRAGMA writable_schema=ON")  # or SQLite reads nothing at all of a file that is shorter than it should be
        new.db.execute("PRAGMA foreign_keys=OFF")  # the recording that a piece of text belongs to may be lost
        for (table,) in new.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'said%' AND name NOT IN ('moments', 'unread', 'memory')").fetchall():
            columns = {r["name"]: r["type"] for r in new.db.execute(f"PRAGMA table_info({table})")}
            rows = [{k: r[k] for k in columns if k in r.keys()} for r in _rows(db, table)]
            with new.db:
                for r in rows:
                    if all(isinstance(v, (int, float)) for k, v in r.items() if columns[k] != "TEXT"):  # no row that is only half right
                        new.db.execute(f"INSERT OR IGNORE INTO {table}({','.join(r)}) VALUES({','.join('?' * len(r))})", list(r.values()))
        with new.db:
            new.db.execute("INSERT OR IGNORE INTO notes(id, started, title) SELECT DISTINCT note, ?+note, 'Recovered' FROM parts", (time.time(),))
        kept = new.kept_audio()
        for f in sorted((old.parent / "untranscribed").glob("*.wav")):  # sound that was waiting for another try. Nobody else knows of it any more, and it would be tidied away
            if str(f) not in kept:
                new.add_failed("", f.stat().st_size / 32000, "Its place in the history was lost", str(f))
    finally:
        db.close()
        new.db.close()
