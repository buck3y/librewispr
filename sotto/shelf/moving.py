"""The first start with ~/.sotto. What there was before is copied, never moved: the old places stay as they are, and Sotto doesn't use them any more.

Only the database and the settings are copied here. Everything that belongs in the folder goes there afterwards, in the background, the way later changes do."""
from __future__ import annotations

import contextlib
import os
import shutil
import sqlite3
from pathlib import Path

from ..config import CONFIG_DIR, DATA_DIR
from ..store import Store

INDEX, SETTINGS, WORK, REMAKE = DATA_DIR / "index.db", DATA_DIR / "settings.json", DATA_DIR / "work", DATA_DIR / "make-new-index"
OLD_INDEX, OLD_SETTINGS = DATA_DIR / "sotto.db", CONFIG_DIR / "config.json"
OLD_FILES = {"recordings": ("slides", "picture"), "untranscribed": ("history", "audio")}  # sound and pictures, and what in the database points at them


def old() -> list[Path]:
    """What an earlier version has left, and nobody needs any more."""
    return [p for p in (OLD_INDEX, OLD_SETTINGS, *(DATA_DIR / name for name in OLD_FILES)) if p.exists()] if SETTINGS.exists() else []


def _settle(new: Path, path: Path) -> None:
    with open(new, "rb+") as f:
        os.fsync(f.fileno())
    os.replace(new, path)


def _link(old: str, new: str) -> None:
    """A second name for the same file: it takes no room and no time. Sotto never writes into a finished one."""
    if not os.path.exists(new):
        try:
            os.link(old, new)
        except OSError:
            shutil.copy2(old, new)


def _index() -> None:
    new = INDEX.with_suffix(".new")
    new.unlink(missing_ok=True)
    with contextlib.closing(sqlite3.connect(f"{OLD_INDEX.as_uri()}?mode=ro", uri=True)) as was, contextlib.closing(sqlite3.connect(new)) as to:
        new.chmod(0o600)
        was.backup(to)
        if to.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("the copy is damaged")
        for name, (table, column) in OLD_FILES.items():
            if (DATA_DIR / name).exists():
                shutil.copytree(DATA_DIR / name, WORK / name, copy_function=_link, ignore=shutil.ignore_patterns("*.md", "*.tmp"), dirs_exist_ok=True)
                with to:
                    to.execute(f"UPDATE {table} SET {column}=? || substr({column}, ?) WHERE substr({column}, 1, ?)=?", (str(WORK / name), len(str(DATA_DIR / name)) + 1, len(str(DATA_DIR / name)), str(DATA_DIR / name)))
    _settle(new, INDEX)


def _damaged() -> bool:
    """Can't the index be read at all? Then it's put aside, and made again from the folder."""
    try:
        with contextlib.closing(sqlite3.connect(INDEX)) as db:
            db.execute("SELECT count(*) FROM history").fetchone()
        return False
    except sqlite3.OperationalError:  # locked, or made by an earlier start that didn't get far
        return False
    except sqlite3.DatabaseError:
        return True


def again() -> None:
    """The next start makes a new index from the folder. The one there is stays beside it until that has worked."""
    for end in ("", "-wal", "-shm"):
        with contextlib.suppress(FileNotFoundError):
            os.replace(f"{INDEX}{end}", f"{INDEX.with_name('index-before.db')}{end}")


def finished() -> None:
    """Everything is in the new index. What the old one knew that isn't in the folder was deleted, and has to be gone."""
    for f in INDEX.parent.glob("index-before.db*"):
        f.unlink(missing_ok=True)


def begin() -> str:
    """"ready", "again" if the index has to be made from the folder, or "old" if there's no room for a copy, or it went wrong: then this start works from the old places,
    as before, and the next one tries again."""
    try:
        if INDEX.exists() and SETTINGS.exists() and (REMAKE.exists() or _damaged()):
            again()
            REMAKE.unlink(missing_ok=True)
        anew = SETTINGS.exists() and not INDEX.exists()
        DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not INDEX.exists() and not SETTINGS.exists() and OLD_INDEX.exists():  # with settings but no index, somebody wants a new one made from the folder
            _index()
        if not SETTINGS.exists() and OLD_SETTINGS.exists():
            new = SETTINGS.with_suffix(".new")
            with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                f.write(OLD_SETTINGS.read_bytes())
            _settle(new, SETTINGS)
        return "again" if anew else "ready"
    except (OSError, sqlite3.Error, shutil.Error):
        with contextlib.suppress(OSError):
            for f in (INDEX, SETTINGS):
                f.with_suffix(".new").unlink(missing_ok=True)
        return "ready" if INDEX.exists() and SETTINGS.exists() or not OLD_INDEX.exists() and not OLD_SETTINGS.exists() else "old"


def leftovers(store: Store) -> None:
    """After the index is gone: sound that nobody has turned into text yet. The old numbers mean nothing any more, and will soon mean something else."""
    for f in sorted((WORK / "untranscribed").glob("*.wav")):
        store.add_failed("", max(0.0, (f.stat().st_size - 44) / 32000), "Sotto had to make a new index", str(f), int(f.stem) / 1e9 if f.stem.isdigit() else f.stat().st_mtime)
    folder = WORK / "recordings"
    if not folder.is_dir():
        return
    for d in sorted(d for d in folder.iterdir() if d.name.isdigit()):
        d.rename(folder / f"before-{d.name}")
    for d in sorted(folder.glob("before-*")):
        pieces = sorted(d.glob("*.wav"))
        if not pieces:
            continue  # pictures of a recording whose text is gone. They stay where they are
        note, said = store.new_note(), pieces[0].stem.split("-")
        store.set_note(note, started=int(said[2]) / 1000 if len(said) > 2 and said[2].isdigit() else pieces[0].stat().st_mtime)
        d.rename(folder / str(note))
