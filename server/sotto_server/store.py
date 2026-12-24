# SPDX-License-Identifier: AGPL-3.0-or-later
"""Everything the server keeps, in one SQLite file. This list of tables is all there is: no names, no addresses, no times."""
from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path

FILE_KIND = 0x50770  # marks the file as ours, so that restoring another program's database is refused
SCHEMA = """
-- n: the newest page of its register. epoch: the number of its current content key. seq: counts every change. size: bytes of envelopes.
CREATE TABLE IF NOT EXISTS accounts(id BLOB PRIMARY KEY, n INTEGER NOT NULL, epoch INTEGER NOT NULL, seq INTEGER NOT NULL DEFAULT 0, size INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pages(account BLOB NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, n INTEGER NOT NULL, page TEXT NOT NULL, PRIMARY KEY(account, n));
-- What was on the server when the newest page was written.
CREATE TABLE IF NOT EXISTS inventories(account BLOB PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, n INTEGER NOT NULL, list BLOB NOT NULL);
-- Public keys that may log in. The recovery phrase counts as a device. Removed ones stay with active = 0, to be told so.
CREATE TABLE IF NOT EXISTS devices(device BLOB NOT NULL, account BLOB NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, active INTEGER NOT NULL, PRIMARY KEY(device, account));
CREATE TABLE IF NOT EXISTS items(account BLOB NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, id BLOB NOT NULL, version INTEGER NOT NULL, epoch INTEGER NOT NULL,
  seq INTEGER NOT NULL, envelope BLOB NOT NULL, PRIMARY KEY(account, id));
CREATE INDEX IF NOT EXISTS items_seq ON items(account, seq);
CREATE TABLE IF NOT EXISTS receipts(account BLOB NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, device BLOB NOT NULL, receipt TEXT NOT NULL, PRIMARY KEY(account, device));
-- Only a hash of each invitation, until it's used or too old.
CREATE TABLE IF NOT EXISTS invitations(code BLOB PRIMARY KEY, until INTEGER NOT NULL);
"""
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # without I, L, O and U, which get misread


def new_code(n: int) -> str:
    return "".join(secrets.choice(LETTERS) for _ in range(n))


def code_hash(code: str) -> bytes:
    plain = code.upper().replace("-", "").replace(" ", "").replace("O", "0").replace("I", "1").replace("L", "1")
    return hashlib.blake2b(plain.encode(), digest_size=32).digest()


class Store:
    def __init__(self, folder: Path):
        self.path = folder / "sync.db"
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=15)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute(f"PRAGMA application_id={FILE_KIND}")
        db.executescript(SCHEMA)
        db.close()
        self.path.chmod(0o600)

    @contextmanager
    def open(self, write: bool = False):
        """One connection and one transaction, for one request. Everything in it happens, or nothing does."""
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")  # what is replaced or deleted gets overwritten in the file
            if write:
                db.execute("BEGIN IMMEDIATE")
            else:
                db.execute("BEGIN")
            yield db
            if db.in_transaction:
                db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    # for whoever runs the server --------------------------------------------------
    def invite(self, days: float) -> str:
        code = new_code(20)
        with self.open(write=True) as db:
            db.execute("DELETE FROM invitations WHERE until<?", (time.time(),))
            db.execute("INSERT INTO invitations VALUES(?,?)", (code_hash(code), int(time.time() + days * 86400)))
        return "-".join(code[i:i + 5] for i in range(0, 20, 5))

    def accounts(self) -> list[sqlite3.Row]:
        with self.open() as db:
            return db.execute("SELECT lower(hex(id)) AS id, size, (SELECT COUNT(*) FROM items WHERE account=a.id) AS items,"
                              " (SELECT COUNT(*) FROM devices WHERE account=a.id AND active) - 1 AS devices FROM accounts a ORDER BY id").fetchall()

    def remove(self, id_: str) -> bool:
        with self.open(write=True) as db:
            gone = db.execute("DELETE FROM accounts WHERE id=?", (bytes.fromhex(id_),)).rowcount
        self.tidy()
        return bool(gone)

    def tidy(self) -> None:
        """Write everything into the main file and empty the journal, so that deleted things don't linger there."""
        db = sqlite3.connect(self.path, timeout=15)
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.close()

    def backup(self, to: Path) -> None:
        """A complete copy, also while the server is running."""
        source, target = sqlite3.connect(self.path, timeout=15), sqlite3.connect(to)
        try:
            source.backup(target)
            target.execute("PRAGMA journal_mode=DELETE")
        finally:
            target.close()
            source.close()


def check_backup(path: Path) -> str:
    """Why this file can't be used, or nothing."""
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            if db.execute("PRAGMA application_id").fetchone()[0] != FILE_KIND:
                return "That isn't a backup of a LibreWispr sync server"
            fault = db.execute("PRAGMA integrity_check").fetchone()[0]
            return "" if fault == "ok" else f"The backup is damaged: {fault}"
        finally:
            db.close()
    except sqlite3.Error:
        return "That isn't a backup of a LibreWispr sync server"


def count(path: Path) -> tuple[int, int]:
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return db.execute("SELECT (SELECT COUNT(*) FROM accounts), (SELECT COUNT(*) FROM items)").fetchone()
    finally:
        db.close()


def only_one(folder: Path):
    """Held by the running server, so that nobody restores a backup underneath it. None if someone else has it."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    f = open(folder / "lock", "w")
    if sys.platform != "win32":
        import fcntl
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            return None
    return f


def restore(folder: Path, new: Path) -> None:
    """Puts a checked backup in place. What was there is kept as sync.db.old."""
    path = folder / "sync.db"
    if path.exists():
        db = sqlite3.connect(path)
        try:
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass  # damaged, which may be why someone is restoring
        db.close()
        os.replace(path, folder / "sync.db.old")
    for rest in ("sync.db-wal", "sync.db-shm"):
        (folder / rest).unlink(missing_ok=True)
    os.replace(new, path)
    path.chmod(0o600)
