"""The first start with ~/.sotto. What there was before is copied, never moved: the old places stay as they are, and Sotto doesn't use them any more.

Only the database and the settings are copied here. Everything that belongs in the folder goes there afterwards, in the background, the way later changes do."""
from __future__ import annotations

import contextlib
import os
import shutil
import sqlite3
from pathlib import Path

from ..config import CONFIG_DIR, DATA_DIR

INDEX, SETTINGS, WORK = DATA_DIR / "index.db", DATA_DIR / "settings.json", DATA_DIR / "work"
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


def begin() -> bool:
    """False if there's no room for a copy, or it went wrong: then this start works from the old places, as before, and the next one tries again."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not INDEX.exists() and not SETTINGS.exists() and OLD_INDEX.exists():  # with settings but no index, somebody wants a new one made from the folder
            _index()
        if not SETTINGS.exists() and OLD_SETTINGS.exists():
            new = SETTINGS.with_suffix(".new")
            with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                f.write(OLD_SETTINGS.read_bytes())
            _settle(new, SETTINGS)
        return True
    except (OSError, sqlite3.Error, shutil.Error):
        with contextlib.suppress(OSError):
            for f in (INDEX, SETTINGS):
                f.with_suffix(".new").unlink(missing_ok=True)
        return INDEX.exists() and SETTINGS.exists() or not OLD_INDEX.exists() and not OLD_SETTINGS.exists()
