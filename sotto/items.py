"""What syncs, and what happens when two devices changed the same thing. The rules are listed in docs/sync-protocol.md.

Each word, snippet, style, dictation and recording is one item. The table sync_items says which item stands for which row here, which version of
it everyone has, and what both sides last agreed on (`base`). A change is a difference from that, whoever made it: the app, or someone with an editor.
SQLite's triggers point at what may have changed, so that not everything has to be compared all the time. They exist only while sync is on."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from . import memory
from .kept import Kept, Styles
from .sealed import Broken, H, b64, dumps, u64

# What can be switched on by itself -> the kinds of items in it. The first is always on.
GROUPS = {"words": ("device", "word", "heard", "ignored", "habit", "unwanted", "snippet", "style"), "history": ("history",), "recordings": ("note", "speakers")}
COUNTS = ("uses", "n")          # numbers that go up on several devices at once
QUIET = {"uses", "near"}        # changes with every dictation. Sending it every time would tell the server how many of your words you just used
QUIET_S = 3600
BY_ITSELF = {"habit"}           # kinds that only LibreWispr changes. A person can delete one, and that counts, whatever another device has worked out meanwhile
MANY = 20                       # when more than this has vanished, and more than what's left, it's taken for an accident
TRUST = ("used", "notes", "fixed", "you")
SCHEMA = """
-- state: here (row `local` stands for it), gone (deleted everywhere), hidden (too old for this device only), skipped (a kind that is off here).
-- version, mark: of the envelope that the server has, 0 if none. seen: whose changes are in what was agreed on, and how many of each. dirty: 1 may have changed, 2 has to be sent again anyway,
-- 4 was picked up for sending, and nothing more is known.
-- sent, sent_base, sent_seen: the mark and content of an envelope that is on its way, or whose arrival nobody confirmed.
CREATE TABLE IF NOT EXISTS sync_items(id BLOB PRIMARY KEY, kind TEXT NOT NULL, local TEXT, state TEXT NOT NULL DEFAULT 'here', version INTEGER NOT NULL DEFAULT 0,
  mark BLOB NOT NULL DEFAULT x'', base TEXT NOT NULL DEFAULT '{}', dirty INTEGER NOT NULL DEFAULT 1, sent BLOB, sent_base TEXT, seen TEXT NOT NULL DEFAULT '{}', sent_seen TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS sync_items_local ON sync_items(kind, local) WHERE local IS NOT NULL;
CREATE INDEX IF NOT EXISTS sync_items_dirty ON sync_items(dirty) WHERE dirty;
CREATE TABLE IF NOT EXISTS sync_meta(key TEXT PRIMARY KEY, value);
"""


def agreed(data: dict) -> dict:
    """What to remember of an item to see later which fields changed: a short hash of each, and counts as they are."""
    return {f: v if f in COUNTS else b64(H(dumps(v))[:9]) for f, v in data.items() if f != "device"}


def changed(base: dict, data: dict) -> set[str]:
    return {f for f, v in agreed(data).items() if f not in base or base[f] != v}


def by_hand(kind: str, base: dict, data: dict) -> set[str]:
    """The fields that a person changed."""
    return set() if kind in BY_ITSELF else changed(base, data) - QUIET


def lacks(seen: dict, other: dict) -> bool:
    """Is there a change in `other` that `seen` doesn't have? Both count the changes of each device that went into something."""
    return any(seen.get(d, 0) < n for d, n in other.items())


def _both(theirs: str, mine: str) -> str:
    return theirs if mine.strip() in theirs else mine if theirs.strip() in mine else f"{theirs}\n\n{mine}"


def merge(kind: str, base: dict, mine: dict, theirs: dict) -> tuple[dict, dict | None]:
    """Both sides may have changed since `base`. Returns what it becomes, and what has to be kept next to it because it doesn't fit in."""
    out, spare = dict(theirs), None
    i_did, they_did = changed(base, mine), changed(base, theirs)
    for f in theirs.keys() & mine.keys() - {"device"}:
        m, t = mine[f], theirs[f]
        if f not in i_did:
            continue
        if f in COUNTS:
            out[f] = t + m - base[f] if f in base else max(t, m, key=abs)
        elif f not in they_did or m == t:
            out[f] = m
        elif f == "near":
            top = {w: max(t.get(w, 0), m.get(w, 0)) for w in t | m}
            out[f] = dict(sorted(top.items(), key=lambda x: (-x[1], x[0]))[:30])
        elif f == "sounds":
            out[f] = ", ".join(dict.fromkeys(s.strip() for s in f"{t},{m}".split(",") if s.strip()))
        elif f == "source":
            out[f] = max(t, m, key=lambda s: TRUST.index(s) if s in TRUST else -1)
        elif f in ("note", "written"):
            out[f] = _both(t, m)
        elif f == "kinds":  # of text that a habit belongs to
            out[f] = sorted({*t, *m})
        elif f == "fixed":  # each device counts its own corrections
            out[f] = max(t, m)
        elif f == "private":  # not for agents: if one of them said so, it is
            out[f] = max(t, m)
        elif f == "title":
            out[f] = f"{t} / {m}" if t and m else t or m
        elif f == "names":  # of the speakers in a recording
            out[f] = {**m, **t}
        elif f in ("parts", "slides", "voices"):
            out[f] = sorted({p[0]: p for p in [*m, *t]}.values())
        elif f == "text" and kind in ("snippet", "history"):
            spare = mine
    return out, spare


class Items:
    """Used from one thread, which isn't the one that draws the interface. It has its own connection to the database."""

    def __init__(self, path: Path | str, styles: Styles):
        self.db = sqlite3.connect(str(path), timeout=20, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.kept = Kept(self.db, styles)
        self.clashes: list[str] = []

    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")
        self._since = time.monotonic()
        return self

    def __exit__(self, kind, *_):
        self.db.execute("ROLLBACK" if kind else "COMMIT")
        if self.kept.said_gone and not kind:
            memory.wipe(self.db)
            self.kept.said_gone = False
            self.kept.touched.add("gone")  # an answer on the screen may still have it
        time.sleep(min(0.05, time.monotonic() - self._since))  # leave the database alone for as long as it was held, so that a dictation gets its turn

    def _one(self, q: str, *a) -> sqlite3.Row | None:
        return self.db.execute(q, a).fetchone()

    # --- on and off --------------------------------------------------------------------------------------
    def start(self, me: str, name: str, groups: list[str]) -> None:
        """me: this device's id. Sets up the tables if they aren't there, and watches the kinds in `groups` and no others."""
        self.kept.me, self.kept.name = me, name
        self.kinds = {k for g in groups for k in GROUPS[g]}
        self.db.executescript(SCHEMA)
        for col in {"seen", "sent_seen"} - {r["name"] for r in self.db.execute("PRAGMA table_info(sync_items)")}:  # from a test version of 0.8
            self.db.execute(f"ALTER TABLE sync_items ADD COLUMN {col} TEXT" + " NOT NULL DEFAULT '{}'" * (col == "seen"))
        with self:
            self.db.execute("UPDATE sync_items SET dirty=3 WHERE sent IS NOT NULL")  # LibreWispr stopped while these were on their way
            for kind in (k for g in GROUPS.values() for k in g):
                self.kept.watch(kind, kind in self.kinds)
            for kind in {r["kind"] for r in self.db.execute("SELECT DISTINCT kind FROM sync_items WHERE state='here'")} - self.kinds:
                self.db.execute("DELETE FROM sync_items WHERE kind=? AND version=0 AND state='here'", (kind,))
                self.db.execute("UPDATE sync_items SET state='skipped', local=NULL, dirty=0 WHERE kind=? AND state='here'", (kind,))
            if self._one(f"SELECT 1 FROM sync_items WHERE state='skipped' AND kind IN ({','.join('?' * len(self.kinds))})", *self.kinds):
                self.set("cursor", 0)  # switched on now, or a newer LibreWispr that knows it: look at everything again
        self.scan()

    def scan(self, kinds: set[str] | None = None) -> None:
        """Finds what is new, changed or gone by comparing everything here with what was last agreed on."""
        for kind in kinds or self.kinds:
            here = self.kept.all(kind)
            for at in range(0, len(here), 200):  # in steps, so that the app never waits long for the database
                with self:
                    for local in here[at:at + 200]:
                        row = self._one("SELECT id, base, dirty FROM sync_items WHERE kind=? AND local=?", kind, local)
                        if not row:
                            self.db.execute("INSERT INTO sync_items(id, kind, local) VALUES(randomblob(16),?,?)", (kind, local))
                        elif not row["dirty"] and (data := self.kept.read(kind, local)) and changed(json.loads(row["base"]), data):
                            self.db.execute("UPDATE sync_items SET dirty=1 WHERE id=?", (row["id"],))
            with self:
                gone = {r["local"] for r in self.db.execute("SELECT local FROM sync_items WHERE kind=? AND state='here'", (kind,))} - set(here)
                gone -= set(self.kept.all(kind)) if gone else set()
                if len(gone) > MANY and len(gone) > len(here):
                    # Nobody deletes that much one by one, so it's rather a disk that isn't there or a folder that was moved. Don't delete it everywhere: get it back.
                    self.db.executemany("DELETE FROM sync_items WHERE kind=? AND local=?", [(kind, g) for g in gone])
                    self.set("cursor", 0)
                    self.clashes.append(f"{len(gone)} things were suddenly missing on this device. LibreWispr is getting them back from the server. To delete them everywhere, delete them in LibreWispr")
                    continue
                for local in gone:
                    self.db.execute("DELETE FROM sync_items WHERE kind=? AND local=? AND version=0 AND sent IS NULL", (kind, local))
                    self.db.execute("UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind=? AND local=?", (kind, local))

    def stop(self) -> None:
        """Back to how it was before sync. Everything that came from other devices stays."""
        with self:
            for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'sync\\_%' ESCAPE '\\'").fetchall():
                self.db.execute(f"DROP TRIGGER {r['name']}")
            for t in ("sync_items", "sync_meta"):
                self.db.execute(f"DROP TABLE IF EXISTS {t}")
            if self.kept.me:  # if this computer syncs again later, as a new device, this is still its own
                self.db.execute("INSERT OR REPLACE INTO devices(id, name) VALUES(?, '')", (self.kept.me,))

    def get(self, key: str, default=None):
        row = self._one("SELECT value FROM sync_meta WHERE key=?", key)
        return row["value"] if row else default

    def set(self, key: str, value) -> None:
        self.db.execute("INSERT OR REPLACE INTO sync_meta VALUES(?,?)", (key, value))

    def _keep_beside(self, kind: str, mine: dict) -> None:
        """Both devices rewrote the same text. Mine becomes one of its own."""
        if kind == "snippet":
            self.kept.write(kind, None, {**mine, "trigger": self.kept.free_name(mine["trigger"])})
            self.clashes.append(f"The snippet \"{mine['trigger']}\" was changed on two devices. Both are kept")
        else:
            self.kept.write(kind, None, {**mine, "ts": mine["ts"] + 0.001})
            self.clashes.append("A dictation was corrected differently on two devices. Both are kept")

    # --- what came in ------------------------------------------------------------------------------------------
    def _map(self, id_: bytes, kind: str, local: str | None, state: str, version: int, mark: bytes, base: dict, seen: dict, dirty: int) -> None:
        if local is not None:
            self.db.execute("DELETE FROM sync_items WHERE kind=? AND local=? AND id<>?", (kind, local, id_))
        self.db.execute("INSERT OR REPLACE INTO sync_items(id, kind, local, state, version, mark, base, seen, dirty) VALUES(?,?,?,?,?,?,?,?,?)",
                        (id_, kind, local, state, version, mark, json.dumps(base), json.dumps(seen), int(dirty)))

    def take(self, id_: bytes, version: int, mark: bytes, item: dict) -> None:
        """An envelope was opened, and it's newer than what we have. All of it happens, or nothing."""
        if not self.db.in_transaction:  # a style: see Sync._pull
            return self._take(id_, version, mark, item)
        self.db.execute("SAVEPOINT one")
        try:
            self._take(id_, version, mark, item)
        except BaseException:
            self.db.execute("ROLLBACK TO one")
            raise
        finally:
            self.db.execute("RELEASE one")

    def _take(self, id_: bytes, version: int, mark: bytes, item: dict) -> None:
        try:
            kind, gone, data, seen = str(item["kind"]), item.get("gone") is True, item.get("data"), dict(item["seen"].items())
            for n in seen.values():
                u64(n)
            row = self._one("SELECT * FROM sync_items WHERE id=?", id_)
            local, base, had = (row["local"], json.loads(row["base"]), json.loads(row["seen"])) if row else (None, {}, {})
            missed = lacks(seen, had)  # whoever sent this didn't know all that is in ours, whatever its version says: a backup was restored, or something was damaged or held back
            if missed and not lacks(had, seen) and row["state"] in ("here", "gone"):  # and there's nothing new in it. So ours goes there again
                return self._map(id_, kind, local, row["state"], version, mark, base, had, row["dirty"] | 2)
            every = {d: max(seen.get(d, 0), had.get(d, 0)) for d in seen | had}
            base = {} if missed else base
            if gone:
                mine = self.kept.read(kind, local) if local is not None and (row["dirty"] or missed) else None
                # Someone changed it here meanwhile: it stays, and goes back to the others. And who speaks in a recording stays with it: if that goes too, it takes this along.
                if mine and by_hand(kind, base, mine) or kind == "speakers" and local is not None and self.kept.recording(local):
                    return self._map(id_, kind, local, "here", version, mark, {}, every, 1)
                self._map(id_, kind, None, "gone", version, mark, {}, seen, 0)
                return self.kept.remove(kind, local) if local is not None else None
            if kind not in self.kinds:
                return self._map(id_, kind, None, "skipped", version, mark, {}, seen, 0)
            theirs = agreed(data)
            if row and row["state"] == "hidden":
                return self._map(id_, kind, None, "hidden", version, mark, theirs, seen, 0)
            if row and row["state"] == "gone" and row["dirty"] and not by_hand(kind, base, data):
                return self._map(id_, kind, None, "gone", version, mark, theirs, every, 1)  # deleted here, and only counted there
            if local is not None:
                mine = self.kept.read(kind, local) if row["dirty"] or missed else None
                merged, spare = merge(kind, base, mine, data) if mine else (data, None)
            elif (local := self.kept.find(kind, data)) is not None:
                # The same thing, added on two devices. If both are out there already, the lower id stays and the other one is deleted.
                other = self._one("SELECT * FROM sync_items WHERE kind=? AND local=?", kind, local)
                mine = self.kept.read(kind, local) or data
                merged, spare = merge(kind, {}, mine, data)
                if other and (other["version"] or other["sent"] is not None) and other["id"] < id_:
                    self.kept.write(kind, local, merged)
                    self.db.execute("UPDATE sync_items SET dirty=dirty|1 WHERE id=?", (other["id"],))
                    self._map(id_, kind, None, "gone", version, mark, theirs, seen, 1)
                    return self._keep_beside(kind, spare) if spare else None
                if other and (other["version"] or other["sent"] is not None):
                    self.db.execute("UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE id=?", (other["id"],))
            else:
                merged, spare = data, None
            local = self.kept.write(kind, local, merged)
            news = merged != data
            # Without news of our own, remember it as it reads back here. Otherwise two apps that write numbers differently would correct each other for ever.
            self._map(id_, kind, local, "here", version, mark, theirs if news else agreed(self.kept.read(kind, local) or data), every if news else seen, news)
            if spare:
                self._keep_beside(kind, spare)
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, sqlite3.IntegrityError, sqlite3.ProgrammingError) as e:  # what is in the envelope, not a fault of ours
            raise Broken(f"an item that this version can't read: {type(e).__name__}") from e

    # --- what goes out ------------------------------------------------------------------------------------------
    def waiting(self) -> bool:
        """Is there anything to send now? Cheap, and may say yes for things that turn out not to be."""
        self.scan({"style"})  # nothing points at changes in the settings
        counts = time.time() - float(self.get("counts_at", 0)) > QUIET_S
        return any(counts or r["dirty"] > 1 or r["kind"] != "word" or not r["version"] or r["state"] != "here" or changed(json.loads(r["base"]), self.kept.read("word", r["local"]) or {}) - QUIET
                   for r in self.db.execute("SELECT * FROM sync_items WHERE dirty LIMIT 200").fetchall())

    def outgoing(self, over: dict[bytes, int], most: int = 200, size: int = 2_500_000):
        """Batches of [(id, new version, version it replaces, item)]. Call `leaving` for every one of them, and then `arrived` or `returned`."""
        self.scan({"style"})
        after, quiet_too = 0, time.time() - float(self.get("counts_at", 0)) > QUIET_S
        while True:
            batch, weight = [], 0
            with self:
                rows = self.db.execute("SELECT rowid, * FROM sync_items WHERE dirty AND rowid>? ORDER BY rowid LIMIT 1000", (after,)).fetchall()
                done = len(rows) < 1000
                for r in rows:
                    if len(batch) == most or weight > size:
                        done = False
                        break
                    after, id_ = r["rowid"], r["id"]
                    clean = "UPDATE sync_items SET dirty=0 WHERE id=?"
                    if r["state"] == "gone":
                        item, news = {"kind": r["kind"], "gone": True}, r["base"] != "{}"
                        if not r["version"] and id_ not in over:  # it never got there
                            self.db.execute("DELETE FROM sync_items WHERE id=?", (id_,))
                            continue
                    elif r["state"] != "here" or r["kind"] not in self.kinds:
                        self.db.execute(clean, (id_,))
                        continue
                    elif self.kept.unfinished(r["kind"], r["local"]):
                        continue  # later, when it's finished
                    else:
                        data = self.kept.read(r["kind"], r["local"])
                        news = changed(json.loads(r["base"]), data) if data else set()
                        if not data or not news and r["dirty"] < 2:
                            self.db.execute(clean, (id_,))
                            continue
                        if r["kind"] == "word" and r["version"] and news <= QUIET and r["dirty"] < 2:
                            if not quiet_too:
                                continue
                            self.set("counts_at", time.time())
                        item = {"kind": r["kind"], "data": data}
                        weight += len(dumps(item))
                    seen, me = json.loads(r["seen"]), self.kept.me[:8]
                    item["seen"] = {**seen, me: seen.get(me, 0) + 1} if news else seen
                    replaces = over.get(id_, r["version"])
                    batch.append((id_, max(r["version"], replaces) + 1, replaces, item))
                    self.db.execute("UPDATE sync_items SET dirty=4 WHERE id=?", (id_,))  # until `leaving`, in case LibreWispr is killed before that
            if batch:
                yield batch
            if done:
                return

    def leaving(self, id_: bytes, mark: bytes | None, item: dict) -> None:
        """mark: None if it can't be sent at all."""
        self.db.execute("UPDATE sync_items SET dirty=dirty&~4, sent=?, sent_base=?, sent_seen=? WHERE id=?", (mark, json.dumps(agreed(item.get("data") or {})), json.dumps(item["seen"]), id_))

    def arrived(self, id_: bytes, version: int, mark: bytes) -> None:
        self.db.execute("UPDATE sync_items SET version=?, mark=?, base=sent_base, seen=sent_seen, sent=NULL, dirty=dirty&1 WHERE id=?", (version, mark, id_))

    def returned(self, ids: list[bytes], surely: bool = True) -> None:
        """surely: the server said no. Otherwise the answer got lost, and the envelope may have arrived all the same."""
        self.db.executemany(f"UPDATE sync_items SET dirty=dirty|2{', sent=NULL' if surely else ''} WHERE id=?", [(i,) for i in ids])

    def again(self, id_: bytes) -> bool:
        """The server lost this or has an older one: send ours once more. False if we don't have it."""
        return bool(self.db.execute("UPDATE sync_items SET dirty=dirty|2 WHERE id=? AND state IN ('here','gone')", (id_,)).rowcount)

    def known(self, id_: bytes) -> sqlite3.Row | None:
        return self._one("SELECT * FROM sync_items WHERE id=?", id_)

    def marks(self) -> dict[bytes, tuple[int, bytes]]:
        return {r["id"]: (r["version"], r["mark"]) for r in self.db.execute("SELECT id, version, mark FROM sync_items WHERE version>0")}
