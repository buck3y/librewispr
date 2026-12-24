"""Where the things that sync are kept: today that's LibreWispr's database, and the settings for the styles.

This is the only part of sync that knows. Everything else sees kinds of things, and for each kind some names (`local`) with content behind them. To
keep them somewhere else, for example in readable files, replace this file."""
from __future__ import annotations

import json
import sqlite3

from .config import DEFAULTS, Config
from .store import NEXT_NOTE

KINDS = {  # kind -> its table, and what tells its rows apart. Styles are in the settings, not in a table
    "device": ("devices", "{}.id"), "word": ("dictionary", "{}.id"), "heard": ("confusions", "{0}.heard || char(10) || {0}.typed"), "ignored": ("ignored", "{}.word"),
    "habit": ("habits", "{}.id"), "unwanted": ("unwanted", "{0}.said || char(10) || {0}.typed"),
    "snippet": ("snippets", "{}.id"), "history": ("history", "{}.id"), "note": ("notes", "{}.id"), "speakers": ("speakers", "{}.id")}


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


class Kept:
    """me: the id of this device. busy: tells which recordings aren't finished."""

    def __init__(self, db: sqlite3.Connection, styles: Styles):
        self.db, self.styles, self.me, self.name, self.busy = db, styles, "", "", lambda: set()
        self.touched: set[str] = set()  # kinds that were changed from outside since someone last looked
        self.notes_gone: list[int] = []  # recordings that were deleted elsewhere: their sound has to go too
        self.said_gone = False  # and so do the words of whatever was said, from the files of the database

    def _one(self, q: str, *a) -> sqlite3.Row | None:
        return self.db.execute(q, a).fetchone()

    def all(self, kind: str) -> list[str]:
        """The names of everything of this kind that's here."""
        if kind == "style":
            return [n for n in self.styles.names() if not self.styles.plain(n)]
        table, key = KINDS[kind]
        return [r[0] for r in self.db.execute(f"SELECT CAST({key.format(table)} AS TEXT) FROM {table}")]

    def watch(self, kind: str, on: bool) -> None:
        """Has the database note what changes, in sync_items. Only a shortcut: `Items.scan` finds the same by comparing."""
        if kind == "style":
            return
        table, key = KINDS[kind]
        new, old = (f"CAST({key.format(r)} AS TEXT)" for r in ("NEW", "OLD"))
        known = f"SELECT 1 FROM sync_items WHERE kind='{kind}' AND local="
        rules = {
            f"{table}_add AFTER INSERT ON {table}": f"INSERT INTO sync_items(id, kind, local) SELECT randomblob(16), '{kind}', {new} WHERE NOT EXISTS ({known}{new});"
                                                    f"UPDATE sync_items SET dirty=dirty|1 WHERE kind='{kind}' AND local={new};",
            f"{table}_set AFTER UPDATE ON {table}": f"UPDATE sync_items SET dirty=dirty|1, local={new} WHERE kind='{kind}' AND local={old};",
            # What came from another device is only hidden on this one: something tidied up here, perhaps an earlier LibreWispr that knows nothing of sync. When the user deletes it, Store says so first.
            f"{table}_del AFTER DELETE ON {table}": f"DELETE FROM sync_items WHERE kind='{kind}' AND local={old} AND version=0 AND sent IS NULL;"
                                                    + f"UPDATE sync_items SET state='hidden', local=NULL, dirty=0 WHERE kind='{kind}' AND local={old} AND OLD.device<>'';" * (kind in ("history", "note", "speakers"))
                                                    + f"UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind='{kind}' AND local={old};"}
        if kind == "note":
            for t in ("parts", "slides"):
                for what, row in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
                    rules[f"{t}_{what.lower()} AFTER {what} ON {t}"] = f"UPDATE sync_items SET dirty=dirty|1 WHERE kind='note' AND local=CAST({row}.note AS TEXT);"
        for rule, do in rules.items():
            self.db.execute(f"DROP TRIGGER IF EXISTS sync_{rule.split()[0]}")
            if on:
                self.db.execute(f"CREATE TRIGGER sync_{rule} BEGIN {do} END")

    def read(self, kind: str, local: str) -> dict | None:
        """The row as it goes into an envelope. None if it isn't there, or there's nothing to send of it yet. See also `unfinished`."""
        if kind == "style":
            return self.styles.read(local)
        if kind == "heard":
            heard, _, typed = local.partition("\n")
            row = self._one("SELECT * FROM confusions WHERE heard=? AND typed=?", heard, typed)
        elif kind == "ignored":
            row = self._one("SELECT * FROM ignored WHERE word=?", local)
        elif kind == "unwanted":
            row = self._one("SELECT * FROM unwanted WHERE said=? AND typed=?", *local.split("\n", 1))
        else:
            row = self._one(f"SELECT * FROM {KINDS[kind][0]} WHERE id=?", local)
        if row is None:
            return None
        d = dict(row)
        if kind == "word":
            return {"word": d["word"], "sounds": d["sounds"], "source": d["source"], "uses": d["uses"], "near": json.loads(d["near"])}
        if kind == "habit":
            return {"said": d["said"], "typed": d["typed"], "kinds": sorted(json.loads(d["kinds"])), "fixed": d["fixed"]}
        if kind == "device":
            return {"id": d["id"], "name": d["name"]} if d["name"] else None
        if kind == "snippet":
            return {"trigger": d["trigger"], "text": d["text"]}
        if kind == "history":
            if not d["text"]:  # couldn't be transcribed yet
                return None
            return {**{f: d[f] for f in ("ts", "raw", "text", "app", "words", "speech_s", "latency_ms", "polished", "folder")}, "device": d["device"] or self.me}
        if kind == "note":
            parts = [list(p) for p in self.db.execute("SELECT n, start, raw, text, COALESCE((SELECT at FROM clocks c WHERE c.kind='part' AND c.note=p.note AND c.n=p.n), 0) FROM parts p WHERE note=? ORDER BY n", (d["id"],))]
            slides = [list(p) for p in self.db.execute("SELECT n, start, text, COALESCE((SELECT at FROM clocks c WHERE c.kind='slide' AND c.note=s.note AND c.n=s.n), 0) FROM slides s WHERE note=? AND text<>'' ORDER BY n", (d["id"],))]
            return {**{f: d[f] for f in ("started", "title", "seconds", "kind", "written", "private")}, "parts": parts, "slides": slides, "device": d["device"] or self.me} if parts else None
        if kind == "speakers":
            voices = sorted([int(n), who] for n, who in json.loads(d["voices"]).items())
            if len({who for _, who in voices}) < 2:
                return None
            return {"started": d["started"], "voices": voices, "names": json.loads(d["names"]), "device": d["device"] or self.me}
        return d

    def unfinished(self, kind: str, local: str) -> bool:
        """A recording that is still growing is sent when it's done, and so is who speaks in it."""
        return kind in ("note", "speakers") and (int(local) if kind == "note" else self.recording(local)) in self.busy()

    def recording(self, speakers: str) -> int:
        """The recording that they speak in. 0 if it isn't here."""
        row = self._one("SELECT n.id FROM notes n JOIN speakers s USING(started) WHERE s.id=?", speakers)
        return row["id"] if row else 0

    def find(self, kind: str, data: dict) -> str | None:
        """A row here that is about the same thing."""
        if kind == "style":
            return data["category"] if data["category"] in self.all("style") else None
        if kind == "heard":
            row = self._one("SELECT heard || char(10) || typed AS id FROM confusions WHERE heard=? AND typed=?", data["heard"], data["typed"])
        elif kind in ("habit", "unwanted"):
            row = self._one(f"SELECT CAST({KINDS[kind][1].format(KINDS[kind][0])} AS TEXT) AS id FROM {KINDS[kind][0]} WHERE said=? AND typed=?", data["said"], data["typed"])
        else:
            q, *a = {"word": ("SELECT id FROM dictionary WHERE word=?", data.get("word")), "ignored": ("SELECT word AS id FROM ignored WHERE word=?", data.get("word")),
                     "snippet": ("SELECT id FROM snippets WHERE trigger=?", data.get("trigger")), "device": ("SELECT id FROM devices WHERE id=?", data.get("id")),
                     "history": ("SELECT id FROM history WHERE ts=? AND raw=?", data.get("ts"), data.get("raw")), "note": ("SELECT id FROM notes WHERE started=?", data.get("started")), "speakers": ("SELECT id FROM speakers WHERE started=?", data.get("started"))}[kind]
            row = self._one(q, *a)
        return str(row["id"]) if row else None

    def _set(self, table: str, local: str | None, row: dict) -> str:
        if local is None:
            id_ = NEXT_NOTE if table == "notes" else "NULL"
            return str(self.db.execute(f"INSERT INTO {table}(id,{','.join(row)}) VALUES({id_},{','.join('?' * len(row))})", list(row.values())).lastrowid)
        self.db.execute(f"UPDATE {table} SET {','.join(f'{f}=?' for f in row)} WHERE id=?", [*row.values(), local])
        return local

    def write(self, kind: str, local: str | None, d: dict) -> str:
        self.touched.add(kind)
        if kind == "style":
            self.styles.write(d["category"], str(d["style"]), str(d["note"]))
            return d["category"]
        if kind == "device":
            # No name: that was this computer itself, before it was set up again.
            self.db.execute("INSERT INTO devices(id, name) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name WHERE devices.name<>''", (str(d["id"]), str(d["name"])[:60]))
            return d["id"]
        if kind == "heard":
            self.db.execute("INSERT INTO confusions(heard, typed, n) VALUES(?,?,?) ON CONFLICT(heard,typed) DO UPDATE SET n=excluded.n", (str(d["heard"]), str(d["typed"]), int(d["n"])))
            return f"{d['heard']}\n{d['typed']}"
        if kind == "ignored":
            self.db.execute("INSERT INTO ignored(word) VALUES(?) ON CONFLICT DO NOTHING", (str(d["word"]),))
            return d["word"]
        if kind == "unwanted":
            self.db.execute("INSERT INTO unwanted(said, typed) VALUES(?,?) ON CONFLICT DO NOTHING", (str(d["said"]), str(d["typed"])))
            return f"{d['said']}\n{d['typed']}"
        if kind == "habit":
            return self._set("habits", local, {"said": str(d["said"]), "typed": str(d["typed"]), "kinds": json.dumps(sorted({str(k) for k in d["kinds"]})), "fixed": int(d["fixed"])})
        if kind == "word":
            near = {str(w): int(n) for w, n in d["near"].items()}
            if local is not None and self._one("SELECT 1 FROM dictionary WHERE word=? AND id<>?", d["word"], local):
                self.db.execute("DELETE FROM dictionary WHERE word=? AND id<>?", (d["word"], local))  # its spelling became that of another one
            return self._set("dictionary", local, {"word": str(d["word"]), "sounds": str(d["sounds"]), "source": str(d["source"]), "uses": int(d["uses"]), "near": json.dumps(near)})
        if kind == "snippet":
            self.db.execute("UPDATE snippets SET trigger=? WHERE trigger=? AND id IS NOT ?", (self.free_name(d["trigger"]), str(d["trigger"]), local))
            return self._set("snippets", local, {"trigger": str(d["trigger"]), "text": str(d["text"])})
        origin = "" if d["device"] == self.me or self._one("SELECT 1 FROM devices WHERE id=? AND name=''", d["device"]) else str(d["device"])
        if kind == "history":
            return self._set("history", local, {"ts": float(d["ts"]), "raw": str(d["raw"]), "text": str(d["text"]), "app": str(d["app"]), "words": int(d["words"]), "speech_s": float(d["speech_s"]),
                                                "latency_ms": int(d["latency_ms"]), "polished": int(d["polished"]), "folder": str(d["folder"]), "device": origin})
        if kind == "speakers":
            return self._set("speakers", local, {"started": float(d["started"]), "voices": json.dumps({str(int(n)): str(who) for n, who in d["voices"]}),
                                                 "names": json.dumps({str(who): str(name)[:60] for who, name in d["names"].items()}, ensure_ascii=False), "device": origin})
        local = self._set("notes", local, {"started": float(d["started"]), "title": str(d["title"]), "seconds": float(d["seconds"]), "kind": str(d["kind"]), "written": str(d["written"]),
                                           "private": int(bool(d["private"])), "device": origin})
        self.db.execute("DELETE FROM parts WHERE note=?", (local,))
        self.db.executemany("INSERT INTO parts(note, n, start, raw, text) VALUES(?,?,?,?,?)", [(local, int(n), float(at), str(raw), str(text)) for n, at, raw, text, _ in d["parts"]])
        self.db.executemany("INSERT OR REPLACE INTO clocks VALUES(?,?,?,?)", [(kind, local, int(p[0]), float(p[-1])) for kind, ps in (("part", d["parts"]), ("slide", d["slides"])) for p in ps if float(p[-1])])
        for n, at, text, _ in d["slides"]:  # the pictures stay on the device that took them
            self.db.execute("INSERT INTO slides(note, n, start, picture, text) VALUES(?,?,?,'',?) ON CONFLICT(note,n) DO UPDATE SET start=excluded.start, text=excluded.text", (local, int(n), float(at), str(text)))
        return local

    def remove(self, kind: str, local: str) -> None:
        self.touched.add(kind)
        if kind == "style":
            self.styles.write(local, DEFAULTS["styles"].get(local, ""), "")
        elif kind == "heard":
            self.db.execute("DELETE FROM confusions WHERE heard=? AND typed=?", local.split("\n", 1))
        elif kind == "ignored":
            self.db.execute("DELETE FROM ignored WHERE word=?", (local,))
        elif kind == "unwanted":
            self.db.execute("DELETE FROM unwanted WHERE said=? AND typed=?", local.split("\n", 1))
        else:
            self.said_gone |= kind in ("history", "note")
            if kind == "note":  # who speaks in it goes with it, by a trigger in store.py, and that counts for all devices
                self.db.execute("UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind='speakers' AND local=CAST((SELECT s.id FROM speakers s JOIN notes n USING(started) WHERE n.id=?) AS TEXT)", (local,))
                self.notes_gone.append(int(local))
            self.db.execute(f"DELETE FROM {KINDS[kind][0]} WHERE id=?", (local,))

    def free_name(self, trigger: str) -> str:
        name, n = f"{trigger} ({self.name})", 1
        while self._one("SELECT 1 FROM snippets WHERE trigger=?", name):
            n += 1
            name = f"{trigger} ({self.name} {n})"
        return name
