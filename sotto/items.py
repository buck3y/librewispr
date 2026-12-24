"""What syncs, and what happens when two devices changed the same thing. The rules are listed in docs/sync-protocol.md.

Each word, snippet, style, dictation and recording is one item. The table sync_items says which item stands for which row here, which version of
it everyone has, and what both sides last agreed on (`base`), so that changes can be told apart. SQLite itself notes what changes, with triggers.
Those exist only while sync is on, and the rest of Sotto doesn't have to know about them."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .config import DEFAULTS, Config
from .sealed import Broken, H, b64, dumps

# What can be switched on by itself -> the kinds of items in it. The first is always on.
GROUPS = {"words": ("device", "word", "heard", "ignored", "snippet", "style"), "history": ("history",), "recordings": ("note",)}
KINDS = {  # kind -> its table, and what tells its rows apart. Styles are in the settings, not in a table
    "device": ("devices", "{}.id"), "word": ("dictionary", "{}.id"), "heard": ("confusions", "{0}.heard || char(10) || {0}.typed"), "ignored": ("ignored", "{}.word"),
    "snippet": ("snippets", "{}.id"), "history": ("history", "{}.id"), "note": ("notes", "{}.id")}
COUNTS = ("uses", "n")          # numbers that go up on several devices at once
QUIET = {"uses", "near"}        # changes with every dictation. Sending it every time would tell the server how many of your words you just used
QUIET_S = 3600
TRUST = ("used", "notes", "fixed", "you")
SCHEMA = """
-- state: here (row `local` stands for it), gone (deleted everywhere), hidden (too old for this device only), skipped (a kind that is off here).
-- version, mark: of the envelope that the server has, 0 if none. sent, sent_base: the mark and content of one that is on its way, or whose arrival nobody confirmed.
CREATE TABLE IF NOT EXISTS sync_items(id BLOB PRIMARY KEY, kind TEXT NOT NULL, local TEXT, state TEXT NOT NULL DEFAULT 'here', version INTEGER NOT NULL DEFAULT 0,
  mark BLOB NOT NULL DEFAULT x'', base TEXT NOT NULL DEFAULT '{}', dirty INTEGER NOT NULL DEFAULT 1, sent BLOB, sent_base TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS sync_items_local ON sync_items(kind, local) WHERE local IS NOT NULL;
CREATE INDEX IF NOT EXISTS sync_items_dirty ON sync_items(dirty) WHERE dirty;
CREATE TABLE IF NOT EXISTS sync_meta(key TEXT PRIMARY KEY, value);
"""


class Styles:
    """The style and wishes for each kind of app, and the wishes for written notes. `put` may be replaced, to change the settings from the thread that owns them."""

    def __init__(self, config: Config, put=None):
        self.config, self.put = config, put or config.update

    def names(self) -> list[str]:
        return [*self.config["styles"], "notes"]

    def read(self, name: str) -> dict:
        if name == "notes":
            return {"category": name, "style": "", "note": self.config["notes_style"]}
        return {"category": name, "style": self.config["styles"].get(name, ""), "note": self.config["style_notes"].get(name, "")}

    def plain(self, name: str) -> bool:
        s = self.read(name)
        return not s["note"] and s["style"] == DEFAULTS["styles"].get(name, "")

    def write(self, name: str, style: str, note: str) -> None:
        if name == "notes":
            self.put({"notes_style": note})
        elif name in DEFAULTS["styles"]:
            self.put({"styles": {**self.config["styles"], name: style}, "style_notes": {**self.config["style_notes"], name: note}})


def agreed(data: dict) -> dict:
    """What to remember of an item to see later which fields changed: a short hash of each, and counts as they are."""
    return {f: v if f in COUNTS else b64(H(dumps(v))[:9]) for f, v in data.items() if f != "device"}


def changed(base: dict, data: dict) -> set[str]:
    return {f for f, v in agreed(data).items() if f not in base or base[f] != v}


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
        elif f == "title":
            out[f] = f"{t} / {m}" if t and m else t or m
        elif f in ("parts", "slides"):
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
        self.styles, self.me, self.name = styles, "", ""
        self.busy = lambda: set()  # recordings that aren't finished
        self.touched: set[str] = set()  # kinds that changed here since someone last looked
        self.clashes: list[str] = []
        self.notes_gone: list[int] = []  # recordings that were deleted elsewhere: their sound has to go too

    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")
        return self

    def __exit__(self, kind, *_):
        self.db.execute("ROLLBACK" if kind else "COMMIT")

    def _one(self, q: str, *a) -> sqlite3.Row | None:
        return self.db.execute(q, a).fetchone()

    # --- on and off --------------------------------------------------------------------------------------
    def start(self, me: str, name: str, groups: list[str]) -> None:
        """me: this device's id. Sets up the tables if they aren't there, and watches the kinds in `groups` and no others."""
        self.me, self.name = me, name
        self.kinds = {k for g in groups for k in GROUPS[g]}
        self.db.executescript(SCHEMA)
        with self:
            self.db.execute("UPDATE sync_items SET dirty=1 WHERE sent IS NOT NULL")  # Sotto stopped while these were on their way
            for kind in KINDS:
                self._watch(kind, kind in self.kinds)
            for kind in {r["kind"] for r in self.db.execute("SELECT DISTINCT kind FROM sync_items WHERE state='here'")} - self.kinds:
                self.db.execute("DELETE FROM sync_items WHERE kind=? AND version=0 AND state='here'", (kind,))
                self.db.execute("UPDATE sync_items SET state='skipped', local=NULL, dirty=0 WHERE kind=? AND state='here'", (kind,))
            if self._one(f"SELECT 1 FROM sync_items WHERE state='skipped' AND kind IN ({','.join('?' * len(self.kinds))})", *self.kinds):
                self.set("cursor", 0)  # switched on now, or a newer Sotto that knows it: look at everything again

    def _watch(self, kind: str, on: bool) -> None:
        table, key = KINDS[kind]
        new, old = (f"CAST({key.format(r)} AS TEXT)" for r in ("NEW", "OLD"))
        known = f"SELECT 1 FROM sync_items WHERE kind='{kind}' AND local="
        rules = {
            f"{table}_add AFTER INSERT ON {table}": f"INSERT INTO sync_items(id, kind, local) SELECT randomblob(16), '{kind}', {new} WHERE NOT EXISTS ({known}{new});"
                                                    f"UPDATE sync_items SET dirty=1 WHERE kind='{kind}' AND local={new};",
            f"{table}_set AFTER UPDATE ON {table}": f"UPDATE sync_items SET dirty=1, local={new} WHERE kind='{kind}' AND local={old};",
            f"{table}_del AFTER DELETE ON {table}": f"DELETE FROM sync_items WHERE kind='{kind}' AND local={old} AND version=0 AND sent IS NULL;"
                                                    f"UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind='{kind}' AND local={old};"}
        if kind == "note":
            for t in ("parts", "slides"):
                for what, row in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
                    rules[f"{t}_{what.lower()} AFTER {what} ON {t}"] = f"UPDATE sync_items SET dirty=1 WHERE kind='note' AND local=CAST({row}.note AS TEXT);"
        for rule, do in rules.items():
            self.db.execute(f"DROP TRIGGER IF EXISTS sync_{rule.split()[0]}")
            if on:
                self.db.execute(f"CREATE TRIGGER sync_{rule} BEGIN {do} END")
        if on:
            it = f"CAST({key.format(table)} AS TEXT)"
            self.db.execute(f"INSERT INTO sync_items(id, kind, local) SELECT randomblob(16), '{kind}', {it} FROM {table} WHERE NOT EXISTS ({known}{it})")

    def stop(self) -> None:
        """Back to how it was before sync. Everything that came from other devices stays."""
        with self:
            for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'sync\\_%' ESCAPE '\\'").fetchall():
                self.db.execute(f"DROP TRIGGER {r['name']}")
            for t in ("sync_items", "sync_meta"):
                self.db.execute(f"DROP TABLE IF EXISTS {t}")
            if self.me:  # if this computer syncs again later, as a new device, this is still its own
                self.db.execute("INSERT OR REPLACE INTO devices VALUES(?, '')", (self.me,))

    def get(self, key: str, default=None):
        row = self._one("SELECT value FROM sync_meta WHERE key=?", key)
        return row["value"] if row else default

    def set(self, key: str, value) -> None:
        self.db.execute("INSERT OR REPLACE INTO sync_meta VALUES(?,?)", (key, value))

    # --- rows here, as items -------------------------------------------------------------------------------
    def read(self, kind: str, local: str) -> dict | None:
        """The row as it goes into an envelope. None if it isn't there, or not finished."""
        if kind == "style":
            return self.styles.read(local)
        if kind == "heard":
            heard, _, typed = local.partition("\n")
            row = self._one("SELECT * FROM confusions WHERE heard=? AND typed=?", heard, typed)
        elif kind == "ignored":
            row = self._one("SELECT * FROM ignored WHERE word=?", local)
        else:
            row = self._one(f"SELECT * FROM {KINDS[kind][0]} WHERE id=?", local)
        if row is None:
            return None
        d = dict(row)
        if kind == "word":
            return {"word": d["word"], "sounds": d["sounds"], "source": d["source"], "uses": d["uses"], "near": json.loads(d["near"])}
        if kind == "device":
            return {"id": d["id"], "name": d["name"]} if d["name"] else None
        if kind == "snippet":
            return {"trigger": d["trigger"], "text": d["text"]}
        if kind == "history":
            if not d["text"]:  # couldn't be transcribed yet
                return None
            return {**{f: d[f] for f in ("ts", "raw", "text", "app", "words", "speech_s", "latency_ms", "polished", "folder")}, "device": d["device"] or self.me}
        if kind == "note":
            if d["id"] in self.busy():
                return None
            parts = [list(p) for p in self.db.execute("SELECT n, start, raw, text FROM parts WHERE note=? ORDER BY n", (d["id"],))]
            slides = [list(p) for p in self.db.execute("SELECT n, start, text FROM slides WHERE note=? AND text<>'' ORDER BY n", (d["id"],))]
            return {**{f: d[f] for f in ("started", "title", "seconds", "kind", "written")}, "parts": parts, "slides": slides, "device": d["device"] or self.me} if parts else None
        return d

    def find(self, kind: str, data: dict) -> str | None:
        """A row here that is about the same thing."""
        if kind == "style":
            return data["category"] if data["category"] in self.styles.names() else None
        if kind == "heard":
            row = self._one("SELECT heard || char(10) || typed AS id FROM confusions WHERE heard=? AND typed=?", data["heard"], data["typed"])
        else:
            q, *a = {"word": ("SELECT id FROM dictionary WHERE word=?", data.get("word")), "ignored": ("SELECT word AS id FROM ignored WHERE word=?", data.get("word")),
                     "snippet": ("SELECT id FROM snippets WHERE trigger=?", data.get("trigger")), "device": ("SELECT id FROM devices WHERE id=?", data.get("id")),
                     "history": ("SELECT id FROM history WHERE ts=? AND raw=?", data.get("ts"), data.get("raw")), "note": ("SELECT id FROM notes WHERE started=?", data.get("started"))}[kind]
            row = self._one(q, *a)
        return str(row["id"]) if row else None

    def _set(self, table: str, local: str | None, row: dict) -> str:
        if local is None:
            return str(self.db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values())).lastrowid)
        self.db.execute(f"UPDATE {table} SET {','.join(f'{f}=?' for f in row)} WHERE id=?", [*row.values(), local])
        return local

    def write(self, kind: str, local: str | None, d: dict) -> str:
        self.touched.add(kind)
        if kind == "style":
            self.styles.write(d["category"], str(d["style"]), str(d["note"]))
            return d["category"]
        if kind == "device":
            # No name: that was this computer itself, before it was set up again.
            self.db.execute("INSERT INTO devices VALUES(?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name WHERE devices.name<>''", (str(d["id"]), str(d["name"])[:60]))
            return d["id"]
        if kind == "heard":
            self.db.execute("INSERT INTO confusions VALUES(?,?,?) ON CONFLICT(heard,typed) DO UPDATE SET n=excluded.n", (str(d["heard"]), str(d["typed"]), int(d["n"])))
            return f"{d['heard']}\n{d['typed']}"
        if kind == "ignored":
            self.db.execute("INSERT INTO ignored VALUES(?) ON CONFLICT DO NOTHING", (str(d["word"]),))
            return d["word"]
        if kind == "word":
            near = {str(w): int(n) for w, n in d["near"].items()}
            if local is not None and self._one("SELECT 1 FROM dictionary WHERE word=? AND id<>?", d["word"], local):
                self.db.execute("DELETE FROM dictionary WHERE word=? AND id<>?", (d["word"], local))  # its spelling became that of another one
            return self._set("dictionary", local, {"word": str(d["word"]), "sounds": str(d["sounds"]), "source": str(d["source"]), "uses": int(d["uses"]), "near": json.dumps(near)})
        if kind == "snippet":
            self.db.execute("UPDATE snippets SET trigger=? WHERE trigger=? AND id IS NOT ?", (self._free_name(d["trigger"]), str(d["trigger"]), local))
            return self._set("snippets", local, {"trigger": str(d["trigger"]), "text": str(d["text"])})
        origin = "" if d["device"] == self.me or self._one("SELECT 1 FROM devices WHERE id=? AND name=''", d["device"]) else str(d["device"])
        if kind == "history":
            return self._set("history", local, {"ts": float(d["ts"]), "raw": str(d["raw"]), "text": str(d["text"]), "app": str(d["app"]), "words": int(d["words"]), "speech_s": float(d["speech_s"]),
                                                "latency_ms": int(d["latency_ms"]), "polished": int(d["polished"]), "folder": str(d["folder"]), "device": origin})
        local = self._set("notes", local, {"started": float(d["started"]), "title": str(d["title"]), "seconds": float(d["seconds"]), "kind": str(d["kind"]), "written": str(d["written"]), "device": origin})
        self.db.execute("DELETE FROM parts WHERE note=?", (local,))
        self.db.executemany("INSERT INTO parts VALUES(?,?,?,?,?)", [(local, int(n), float(at), str(raw), str(text)) for n, at, raw, text in d["parts"]])
        for n, at, text in d["slides"]:  # the pictures stay on the device that took them
            self.db.execute("INSERT INTO slides VALUES(?,?,?,'',?) ON CONFLICT(note,n) DO UPDATE SET start=excluded.start, text=excluded.text", (local, int(n), float(at), str(text)))
        return local

    def _remove(self, kind: str, local: str) -> None:
        self.touched.add(kind)
        if kind == "style":
            self.styles.write(local, DEFAULTS["styles"].get(local, ""), "")
        elif kind == "heard":
            self.db.execute("DELETE FROM confusions WHERE heard=? AND typed=?", local.split("\n", 1))
        elif kind == "ignored":
            self.db.execute("DELETE FROM ignored WHERE word=?", (local,))
        else:
            self.db.execute(f"DELETE FROM {KINDS[kind][0]} WHERE id=?", (local,))
            if kind == "note":
                self.notes_gone.append(int(local))

    def _free_name(self, trigger: str) -> str:
        name, n = f"{trigger} ({self.name})", 1
        while self._one("SELECT 1 FROM snippets WHERE trigger=?", name):
            n += 1
            name = f"{trigger} ({self.name} {n})"
        return name

    def _keep_beside(self, kind: str, mine: dict) -> None:
        """Both devices rewrote the same text. Mine becomes one of its own."""
        if kind == "snippet":
            self.write(kind, None, {**mine, "trigger": self._free_name(mine["trigger"])})
            self.clashes.append(f"The snippet \"{mine['trigger']}\" was changed on two devices. Both are kept")
        else:
            self.write(kind, None, {**mine, "ts": mine["ts"] + 0.001})
            self.clashes.append("A dictation was corrected differently on two devices. Both are kept")

    # --- what came in ------------------------------------------------------------------------------------------
    def _map(self, id_: bytes, kind: str, local: str | None, state: str, version: int, mark: bytes, base: dict, dirty: bool) -> None:
        if local is not None:
            self.db.execute("DELETE FROM sync_items WHERE kind=? AND local=? AND id<>?", (kind, local, id_))
        self.db.execute("INSERT OR REPLACE INTO sync_items(id, kind, local, state, version, mark, base, dirty) VALUES(?,?,?,?,?,?,?,?)",
                        (id_, kind, local, state, version, mark, json.dumps(base), int(dirty)))

    def take(self, id_: bytes, version: int, mark: bytes, item: dict, unknown_base: bool = False) -> None:
        """An envelope was opened, and it's newer than what we have. Goes into one transaction together with moving the cursor."""
        try:
            kind, gone, data = str(item["kind"]), item.get("gone") is True, item.get("data")
            row = self._one("SELECT * FROM sync_items WHERE id=?", id_)
            local, base = row["local"] if row else None, {} if not row or unknown_base else json.loads(row["base"])
            if gone:
                mine = self.read(kind, local) if local is not None and (row["dirty"] or unknown_base) else None
                if mine and changed(base, mine) - QUIET:  # someone changed it here meanwhile: it stays, and goes back to the others
                    return self._map(id_, kind, local, "here", version, mark, {}, True)
                self._map(id_, kind, None, "gone", version, mark, {}, False)
                return self._remove(kind, local) if local is not None else None
            if kind not in self.kinds:
                return self._map(id_, kind, None, "skipped", version, mark, {}, False)
            theirs = agreed(data)
            if row and row["state"] == "hidden":
                return self._map(id_, kind, None, "hidden", version, mark, theirs, False)
            if row and row["state"] == "gone" and row["dirty"] and not changed(base, data) - QUIET:
                return self._map(id_, kind, None, "gone", version, mark, theirs, True)  # deleted here, and only counted there
            if local is not None:
                mine = self.read(kind, local) if row["dirty"] or unknown_base else None
                merged, spare = merge(kind, base, mine, data) if mine else (data, None)
            elif (local := self.find(kind, data)) is not None:
                # The same thing, added on two devices. If both are out there already, the lower id stays and the other one is deleted.
                other = self._one("SELECT * FROM sync_items WHERE kind=? AND local=?", kind, local)
                mine = self.read(kind, local) or data
                if kind == "style" and not other and self.styles.plain(local):
                    mine = data
                merged, spare = merge(kind, {}, mine, data)
                if other and (other["version"] or other["sent"] is not None) and other["id"] < id_:
                    self.write(kind, local, merged)
                    self.db.execute("UPDATE sync_items SET dirty=1 WHERE id=?", (other["id"],))
                    self._map(id_, kind, None, "gone", version, mark, theirs, True)
                    return self._keep_beside(kind, spare) if spare else None
                if other and (other["version"] or other["sent"] is not None):
                    self.db.execute("UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE id=?", (other["id"],))
            else:
                merged, spare = data, None
            local = self.write(kind, local, merged)
            news = merged != data
            # Without news of our own, remember it as it reads back here. Otherwise two apps that write numbers differently would correct each other for ever.
            self._map(id_, kind, local, "here", version, mark, theirs if news else agreed(self.read(kind, local) or data), news)
            if spare:
                self._keep_beside(kind, spare)
        except (KeyError, TypeError, ValueError, AttributeError, sqlite3.Error) as e:
            raise Broken(f"an item that this version can't read: {type(e).__name__}") from e

    # --- what goes out ------------------------------------------------------------------------------------------
    def _look_at_styles(self) -> None:
        for name in self.styles.names() if "style" in self.kinds else []:
            row = self._one("SELECT id, base FROM sync_items WHERE kind='style' AND local=?", name)
            if row and changed(json.loads(row["base"]), self.styles.read(name)):
                self.db.execute("UPDATE sync_items SET dirty=1 WHERE id=?", (row["id"],))
            elif not row and not self.styles.plain(name):
                self.db.execute("INSERT INTO sync_items(id, kind, local) VALUES(randomblob(16),'style',?)", (name,))

    def waiting(self) -> bool:
        """Is there anything to send now? Cheap, and may say yes for things that turn out not to be."""
        with self:
            self._look_at_styles()
        counts = time.time() - float(self.get("counts_at", 0)) > QUIET_S
        return any(counts or r["kind"] != "word" or not r["version"] or r["state"] != "here" or changed(json.loads(r["base"]), self.read("word", r["local"]) or {}) - QUIET
                   for r in self.db.execute("SELECT * FROM sync_items WHERE dirty LIMIT 200").fetchall())

    def outgoing(self, over: dict[bytes, int], most: int = 200, size: int = 2_500_000):
        """Batches of [(id, new version, version it replaces, item)]. They count as sent, so call `arrived` or `returned` for every one of them."""
        after, quiet_too = 0, time.time() - float(self.get("counts_at", 0)) > QUIET_S
        while True:
            batch, weight = [], 0
            with self:
                self._look_at_styles()
                rows = self.db.execute("SELECT rowid, * FROM sync_items WHERE dirty AND rowid>? ORDER BY rowid LIMIT 1000", (after,)).fetchall()
                done = len(rows) < 1000
                for r in rows:
                    if len(batch) == most or weight > size:
                        done = False
                        break
                    after, id_ = r["rowid"], r["id"]
                    clean = "UPDATE sync_items SET dirty=0 WHERE id=?"
                    if r["state"] == "gone":
                        item = {"kind": r["kind"], "gone": True}
                        if not r["version"] and id_ not in over:  # it never got there
                            self.db.execute("DELETE FROM sync_items WHERE id=?", (id_,))
                            continue
                    elif r["state"] != "here" or r["kind"] not in self.kinds:
                        self.db.execute(clean, (id_,))
                        continue
                    else:
                        data = self.read(r["kind"], r["local"])
                        if data is None and r["kind"] == "note" and int(r["local"]) in self.busy():
                            continue  # later, when it's finished
                        news = changed(json.loads(r["base"]), data) if data else set()
                        if not news:
                            self.db.execute(clean, (id_,))
                            continue
                        if r["kind"] == "word" and r["version"] and news <= QUIET:
                            if not quiet_too:
                                continue
                            self.set("counts_at", time.time())
                        item = {"kind": r["kind"], "data": data}
                        weight += len(dumps(item))
                    replaces = over.get(id_, r["version"])
                    batch.append((id_, max(r["version"], replaces) + 1, replaces, item))
                    self.db.execute(clean, (id_,))
            if batch:
                yield batch
            if done:
                return

    def leaving(self, id_: bytes, mark: bytes, item: dict) -> None:
        self.db.execute("UPDATE sync_items SET sent=?, sent_base=? WHERE id=?", (mark, json.dumps(agreed(item.get("data") or {})), id_))

    def arrived(self, id_: bytes, version: int, mark: bytes) -> None:
        self.db.execute("UPDATE sync_items SET version=?, mark=?, base=sent_base, sent=NULL WHERE id=?", (version, mark, id_))

    def returned(self, ids: list[bytes], surely: bool = True) -> None:
        """surely: the server said no. Otherwise the answer got lost, and the envelope may have arrived all the same."""
        self.db.executemany(f"UPDATE sync_items SET dirty=1{', sent=NULL' if surely else ''} WHERE id=?", [(i,) for i in ids])

    def again(self, id_: bytes) -> bool:
        """The server lost this or has an older one: send ours as if it were new. False if we don't have it."""
        return bool(self.db.execute("UPDATE sync_items SET dirty=1, base='{}' WHERE id=? AND state IN ('here','gone')", (id_,)).rowcount)

    def known(self, id_: bytes) -> sqlite3.Row | None:
        return self._one("SELECT * FROM sync_items WHERE id=?", id_)

    def marks(self) -> dict[bytes, tuple[int, bytes]]:
        return {r["id"]: (r["version"], r["mark"]) for r in self.db.execute("SELECT id, version, mark FROM sync_items WHERE version>0")}
