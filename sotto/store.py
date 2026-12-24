"""History, long recordings, dictionary and snippets in a local SQLite file."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from . import bring, memory
from .config import DATA_DIR
from .learn import WORD, Personal, Term, alike, common, corrections, ordinary, sound, unusual

SCHEMA = """
CREATE TABLE IF NOT EXISTS history(
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, raw TEXT NOT NULL, text TEXT NOT NULL,
  app TEXT NOT NULL DEFAULT '', words INTEGER NOT NULL, speech_s REAL NOT NULL, latency_ms INTEGER NOT NULL,
  polished INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS history_ts ON history(ts);
CREATE TABLE IF NOT EXISTS dictionary(id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE, sounds TEXT NOT NULL DEFAULT '');
-- What was heard, what it should have been, and how often. Negative: the user undid our correction.
CREATE TABLE IF NOT EXISTS confusions(heard TEXT NOT NULL, typed TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(heard, typed));
CREATE TABLE IF NOT EXISTS seen(word TEXT PRIMARY KEY, n INTEGER NOT NULL);  -- unusual words, on their way to being learned
CREATE TABLE IF NOT EXISTS ignored(word TEXT PRIMARY KEY);                   -- deleted by the user: don't learn these again
CREATE TABLE IF NOT EXISTS snippets(id INTEGER PRIMARY KEY, trigger TEXT NOT NULL UNIQUE, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, started REAL NOT NULL, title TEXT NOT NULL DEFAULT '', seconds REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS parts(note INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE, n INTEGER NOT NULL, start REAL NOT NULL,
  raw TEXT NOT NULL, text TEXT NOT NULL, PRIMARY KEY(note, n));
CREATE TABLE IF NOT EXISTS slides(note INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE, n INTEGER NOT NULL, start REAL NOT NULL,
  picture TEXT NOT NULL, text TEXT NOT NULL DEFAULT '', PRIMARY KEY(note, n));
-- When something in a recording was said or shown, by the clock. A table of its own, so that an earlier Sotto can still write to the others.
CREATE TABLE IF NOT EXISTS clocks(kind TEXT NOT NULL, note INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE, n INTEGER NOT NULL, at REAL NOT NULL, PRIMARY KEY(kind, note, n));
-- Who speaks in a recording: {"part": "you", "call" or "s1"}, what they are called, and what they may be called. It can arrive from another device before the recording does.
CREATE TABLE IF NOT EXISTS speakers(id INTEGER PRIMARY KEY, started REAL NOT NULL UNIQUE, voices TEXT NOT NULL DEFAULT '{}', names TEXT NOT NULL DEFAULT '{}',
  maybe TEXT NOT NULL DEFAULT '{}', device TEXT NOT NULL DEFAULT '');
CREATE TRIGGER IF NOT EXISTS speakers_gone AFTER DELETE ON notes BEGIN DELETE FROM speakers WHERE started=OLD.started; END;
-- The highest number that a deleted recording had. SQLite would give it to the next one, and what is still being worked out for the old one would end up there.
CREATE TABLE IF NOT EXISTS last_note(one INTEGER PRIMARY KEY CHECK(one=1), id INTEGER NOT NULL);
CREATE TRIGGER IF NOT EXISTS notes_number AFTER DELETE ON notes BEGIN
  INSERT INTO last_note VALUES(1, OLD.id) ON CONFLICT(one) DO UPDATE SET id=max(id, excluded.id); END;
CREATE TABLE IF NOT EXISTS inbox(path TEXT PRIMARY KEY, size INTEGER NOT NULL);  -- files in the watched folder that need nothing more
-- Totals survive deleting history, and work when history is switched off.
CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY, words INTEGER NOT NULL, speech_s REAL NOT NULL, count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, name TEXT NOT NULL);  -- the names of synced devices, see sync.py
"""


def label(who: str) -> str:
    return {"you": "You", "call": "Call"}.get(who) or f"Speaker {who[1:]}"


def _named(note: dict) -> dict:
    """Notes are written, and kept, with "Speaker 2" in them. The names are only filled in here, so they can change at any time."""
    names = json.loads(note["names"])
    return {**note, **{k: re.sub(r"\bSpeaker (\d+)\b", lambda m: names.get(f"s{m[1]}", m[0]), note[k]) for k in ("title", "written")}} if names else note


def day_name(day: date, today: date) -> str:
    if day in (today, today - timedelta(days=1)):
        return "Today" if day == today else "Yesterday"
    return f"{day:%B} {day.day}" + ("" if day.year == today.year else f", {day.year}")


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def folder_name(folder: str) -> str:
    """The last part of a path, which may be from a computer with another system."""
    return re.split(r"[\\/]", folder.rstrip("\\/"))[-1]


def time_of_day(at: float) -> str:
    return time.strftime("%I:%M %p", time.localtime(at)).lstrip("0")


def opening(text: str) -> tuple[str, str]:
    """A name for something nobody has named: its first sentence, or its first seven words and "…". And the text after that."""
    words = [m.end() for m in re.finditer(r"\S+", text)]
    for n, end in enumerate(words[:7], 1):
        if n > 1 and re.search(r"[.!?\u3002\uff01\uff1f][\"')\u201d]*$", text[:end]):
            return text[:end].strip().rstrip(".\u3002"), text[end:].strip()
    if len(words) <= 7:
        return text.strip(), ""
    return text[:words[6]].strip().rstrip(",;:") + "\u2026", text[words[6]:].strip()


NEXT_NOTE = "(SELECT max(coalesce((SELECT max(id) FROM notes), 0), coalesce((SELECT id FROM last_note), 0)) + 1)"  # a number that no recording has had
SESSION_GAP_S = 90 * 60
FEW_LETTERS = 40  # somebody who said less than this in a whole recording doesn't make it a conversation
_NAMES = "COALESCE((SELECT names FROM speakers WHERE started=n.started), '{}') AS names"


class Store:
    """Use from one thread (the UI thread)."""

    def __init__(self, path: Path | str | None = None):
        if path is None:
            DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = DATA_DIR / "sotto.db"
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.by_the_clock = False  # recordings show the time of day instead of the time since they began
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(dictionary)")}
        for col, kind in (("source", "TEXT NOT NULL DEFAULT 'you'"), ("uses", "INTEGER NOT NULL DEFAULT 0"), ("near", "TEXT NOT NULL DEFAULT '{}'")):
            if col not in have:
                self.db.execute(f"ALTER TABLE dictionary ADD COLUMN {col} {kind}")
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(history)")}
        # Why it couldn't be transcribed, where its sound is kept until it can, the project folder it was said in, the device it came from (empty: this one), and what
        # an agent had asked, when this is the answer.
        for col in ("failed", "audio", "folder", "device", "about"):
            if col not in have:
                self.db.execute(f"ALTER TABLE history ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(notes)")}
        # What it is, the notes written from it, the Markdown file it goes to, the last part that is in there, whether agents may never have it, the device it came from, and
        # what was in that file before: "new" if it wasn't there, otherwise its size and a hash.
        for col, kind in (("kind", "TEXT NOT NULL DEFAULT 'lecture'"), ("written", "TEXT NOT NULL DEFAULT ''"), ("file", "TEXT NOT NULL DEFAULT ''"), ("filed", "INTEGER NOT NULL DEFAULT -1"),
                          ("private", "INTEGER NOT NULL DEFAULT 0"), ("device", "TEXT NOT NULL DEFAULT ''"), ("before", "TEXT NOT NULL DEFAULT ''")):
            if col not in have:
                self.db.execute(f"ALTER TABLE notes ADD COLUMN {col} {kind}")
        self.db.execute("PRAGMA secure_delete=ON")  # what is deleted is overwritten, not only unlinked
        memory.prepare(self.db)  # its triggers tell the index what is new, and take out what is deleted
        self._personal: Personal | None = None
        if str(path) != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
            Path(path).chmod(0o600)

    @classmethod
    def reading(cls, db: sqlite3.Connection) -> Store:
        """The same functions over another connection, for whoever only wants to read."""
        store = cls.__new__(cls)
        store.db, store.by_the_clock = db, False
        return store

    def _all(self, q: str, *a) -> list[dict]:
        return [dict(r) for r in self.db.execute(q, a)]

    def _device_names(self) -> dict[str, str]:
        return {r["id"]: r["name"] for r in self._all("SELECT * FROM devices")}

    # history -----------------------------------------------------------------
    def add(self, raw: str, text: str, app: str, speech_s: float, latency_ms: int, polished: bool, keep: bool, folder: str = "", about: str = "") -> None:
        words = len(text.split())
        day = date.today().isoformat()
        with self.db:
            self.db.execute(
                "INSERT INTO daily VALUES(?,?,?,1) ON CONFLICT(day) DO UPDATE SET words=words+excluded.words,"
                " speech_s=speech_s+excluded.speech_s, count=count+1", (day, words, speech_s))
            if keep:
                self.db.execute(
                    "INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms,polished,folder,about) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (time.time(), raw, text, app, words, speech_s, latency_ms, int(polished), folder, about))

    def sessions(self, folder: str = "", limit: int = 40, query: str = "") -> list[dict]:
        """What was dictated into one project without a long break, newest first: the prompts of a working session.
        With a query, only those that mention it, starting with where they do.

        On another device the project is in another folder, so what came from there belongs to it if the folder has the same name."""
        rows = self._all("SELECT ts, text, folder, device FROM history WHERE folder<>'' AND text<>'' ORDER BY ts")
        out: list[dict] = []
        latest: dict[tuple, dict] = {}
        names = self._device_names()
        for r in rows:
            name, where = folder_name(r["folder"]), (r["device"], r["folder"])
            if folder and r["folder"] != folder and not (r["device"] and name == folder_name(folder)):
                continue
            s = latest.get(where)
            if not s or r["ts"] - s["until"] > SESSION_GAP_S:
                s = latest[where] = {"id": r["ts"], "folder": r["folder"], "name": name, "device": names.get(r["device"], ""), "since": r["ts"], "said": []}
                out.append(s)
            s["until"] = r["ts"]
            s["said"].append({"time": datetime.fromtimestamp(r["ts"]).strftime("%I:%M %p").lstrip("0"), "text": r["text"]})
        today, wanted = date.today(), query.strip().lower()
        out = [s for s in out if wanted in s["name"].lower() or any(wanted in x["text"].lower() for x in s["said"])]
        for s in out:
            s["when"] = f"{day_name(datetime.fromtimestamp(s['since']).date(), today)}, {s['said'][0]['time']}" + (f" to {s['said'][-1]['time']}" if len(s["said"]) > 1 else "") + (f" on {s['device']}" if s["device"] else "")
            first = next((x for x in s["said"] if wanted in x["text"].lower()), s["said"][0])
            s["count"], s["preview"] = len(s["said"]), first["text"][:160]
        return sorted(out, key=lambda s: -s["until"])[:limit]

    def has_sessions(self) -> bool:
        return bool(self.db.execute("SELECT 1 FROM history WHERE folder<>'' AND text<>'' LIMIT 1").fetchone())

    def recap(self, session: dict) -> str:
        """A session's dictations as a prompt for a new one."""
        said = "\n".join(f"{i}. ({s['time']}) {s['text']}" for i, s in enumerate(session["said"], 1))
        there = f" on another device, {session['device']}," if session["device"] else ""
        elsewhere = " The files on this computer may not have what was done there." if session["device"] else ""
        return (f"I was working on this project in an earlier session{there} that has closed. Below is everything I said in it, in order. Use it to understand what I want and where I got to. "
                f"Check the current state of the files before doing anything, because some of it may be done already.{elsewhere}\n\n{said}")

    def add_failed(self, app: str, speech_s: float, why: str, audio: str) -> int:
        with self.db:
            return self.db.execute("INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms,polished,failed,audio) VALUES(?,'','',?,0,?,0,0,?,?)",
                                   (time.time(), app, speech_s, why, audio)).lastrowid

    def entry(self, id_: int) -> dict | None:
        return next(iter(self._all("SELECT * FROM history WHERE id=?", id_)), None)

    def recovered(self, id_: int, raw: str, text: str) -> None:
        with self.db:
            self.db.execute("UPDATE history SET raw=?, text=?, words=?, failed='', audio='' WHERE id=?", (raw, text, len(text.split()), id_))

    def kept_audio(self) -> set[str]:
        return {r["audio"] for r in self._all("SELECT audio FROM history WHERE audio<>''")}

    def history(self, query: str = "", limit: int = 300, around: int = 0) -> list[dict]:
        """The latest entries with these words in them, or everything from the day on which entry `around` was said."""
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        rows = self._all("SELECT * FROM history WHERE text LIKE ? ESCAPE '\\' ORDER BY ts DESC LIMIT ?", like, limit) if not around else \
            self._all("SELECT * FROM history WHERE date(ts, 'unixepoch', 'localtime')=(SELECT date(ts, 'unixepoch', 'localtime') FROM history WHERE id=?) ORDER BY ts DESC", around)
        today, names = date.today(), self._device_names()
        prev = None
        for r in rows:
            d = datetime.fromtimestamp(r["ts"])
            r["time"] = d.strftime("%I:%M %p").lstrip("0")
            day = d.date()
            r["day"] = day_name(day, today)
            r["first"] = r["day"] != prev
            r["from"] = names.get(r["device"], "")
            prev = r["day"]
        return rows

    def _everywhere(self, kind: str, table: str, which: str, *a) -> None:
        """The user is about to delete these, so they go from the other devices as well. Anything else that takes them away here only hides what came from another device, see Kept.watch."""
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='sync_items'").fetchone():
            self.db.execute(f"UPDATE sync_items SET state='gone', local=NULL, dirty=1 WHERE kind=? AND local IN (SELECT CAST(id AS TEXT) FROM {table} WHERE {which})", (kind, *a))

    def delete_history(self, id_: int | None = None) -> None:
        with self.db:
            memory.alone(self.db)
            self._everywhere("history", "history", "1" if id_ is None else "id=?", *([] if id_ is None else [id_]))
            if id_ is None:
                memory.delete(self.db, "DELETE FROM history")
            else:
                memory.delete(self.db, "DELETE FROM history WHERE id=?", id_)
        memory.wipe(self.db)

    def words_said(self) -> int:
        return self._all("SELECT COALESCE(SUM(words),0) w FROM daily")[0]["w"]

    # long recordings ------------------------------------------------------------
    def new_note(self, kind: str = "lecture") -> int:
        at = time.time()
        while self._all("SELECT 1 FROM notes WHERE started=?", at):  # it tells recordings apart
            at += 0.001
        with self.db:
            return self.db.execute(f"INSERT INTO notes(id, started, kind) VALUES({NEXT_NOTE},?,?)", (at, kind)).lastrowid

    def note(self, note: int) -> dict | None:
        return next((_named(r) for r in self._all(f"SELECT n.*, {_NAMES} FROM notes n WHERE id=?", note)), None)

    def add_part(self, note: int, n: int, start: float, raw: str, text: str, clock: float = 0, who: str = "") -> None:
        with self.db:
            if self.db.execute("SELECT 1 FROM notes WHERE id=?", (note,)).fetchone():  # it may have been deleted meanwhile
                self.db.execute("INSERT OR REPLACE INTO parts(note, n, start, raw, text) VALUES(?,?,?,?,?)", (note, n, start, raw, text))
                if clock:
                    self.db.execute("INSERT OR REPLACE INTO clocks VALUES('part',?,?,?)", (note, n, clock))
                if who:
                    self._set_speakers(note, voices={**self._speakers(note)["voices"], str(n): who})

    # Who said which part, and what they are called. It hangs on the time the recording began, because it also comes from other devices, perhaps before the recording itself.
    def _speakers(self, note: int) -> dict[str, dict]:
        row = next(iter(self._all("SELECT s.* FROM speakers s JOIN notes n ON n.started=s.started WHERE n.id=?", note)), None)
        return {k: json.loads(row[k]) if row else {} for k in ("voices", "names", "maybe")}

    def _set_speakers(self, note: int, **values: dict) -> None:
        with self.db:
            self.db.execute("INSERT INTO speakers(started) SELECT started FROM notes WHERE id=? ON CONFLICT DO NOTHING", (note,))
            for k, v in values.items():
                assert k in ("voices", "names", "maybe")
                self.db.execute(f"UPDATE speakers SET {k}=? WHERE started=(SELECT started FROM notes WHERE id=?)", (json.dumps(v), note))

    def speakers(self, note: int) -> dict[str, str]:
        """Everybody who speaks in it and what to call them, or nobody if it's all one voice."""
        s = self._speakers(note)
        said = Counter()
        for r in self._all("SELECT n, LENGTH(text) AS long FROM parts WHERE note=? AND text<>'' ORDER BY start, n", note):
            who = s["voices"].get(str(r["n"]), "")
            said[who] += r["long"] if who not in ("you", "call") else FEW_LETTERS  # those are known, and not a guess
        if sum(n >= FEW_LETTERS for who, n in said.items() if who or "you" in said) < 2:
            return {}
        return {who: s["names"].get(who) or label(who) for who in said if who}

    def name_speaker(self, note: int, who: str, name: str) -> None:
        """What to call somebody in this recording. Empty goes back to "Speaker 1"."""
        s, name = self._speakers(note), " ".join(name.split())[:60]
        s["maybe"].pop(who, None)
        s["names"].pop(who, None)
        self._set_speakers(note, maybe=s["maybe"], names={**s["names"], **({who: name} if name and name != label(who) else {})})

    def suggest_names(self, note: int, names: dict[str, str]) -> None:
        if names or self.maybe(note):
            self._set_speakers(note, maybe=names)

    def maybe(self, note: int) -> dict[str, str]:
        """Names that somebody was called by, for the user to say yes or no to."""
        return self._speakers(note)["maybe"]

    def was_seen(self, path: str, size: int) -> bool:
        return bool(self.db.execute("SELECT 1 FROM inbox WHERE path=? AND size=?", (path, size)).fetchone())

    def mark_seen(self, path: str, size: int) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO inbox VALUES(?,?)", (path, size))

    def set_note(self, note: int, **values) -> None:
        with self.db:
            for k, v in values.items():
                assert k in ("title", "seconds", "kind", "written", "file", "filed", "private", "before")
                self.db.execute(f"UPDATE notes SET {k}=? WHERE id=?", (v, note))

    def notes(self) -> list[dict]:
        rows = [_named(r) for r in self._all("SELECT n.*, (SELECT text FROM parts WHERE note=n.id AND text<>'' ORDER BY n LIMIT 1) AS preview,"
                                             f" (SELECT COUNT(*) FROM parts WHERE note=n.id AND text<>'') AS parts, {_NAMES} FROM notes n ORDER BY started DESC")]
        today, names = date.today(), self._device_names()
        for r in rows:
            d = datetime.fromtimestamp(r["started"])
            r["when"] = f"{day_name(d.date(), today)}, " + d.strftime("%I:%M %p").lstrip("0") + (f", from {names[r['device']]}" if names.get(r["device"]) else "")
            r["length"] = clock(r["seconds"])
            topic = re.search(r"^#+ (.+?)(?: \([\d:]+\))?$", r["written"], re.M)  # the notes' first heading, without its time
            begins = (r["preview"] or "")[:400]
            name, rest = opening(begins)
            r["name"] = r["title"] or topic and topic[1] or name or "Recording"
            r["preview"] = (rest if r["name"] == name else begins)[:200]
        return rows

    def parts(self, note: int, names: bool = True) -> list[dict]:
        """`who` is what to call the speaker, `voice` whose voice it is, and `said` the text with that before it. Without `names`, it's "Speaker 1" whatever
        they are called. Empty where there's only one voice."""
        voices, called = self._speakers(note)["voices"], self.speakers(note)
        rows = self._timed(note, "part", self._all("SELECT n, start, text FROM parts WHERE note=? AND text<>'' ORDER BY start, n", note))
        for r in rows:
            r["voice"] = voices.get(str(r["n"]), "")
            r["who"] = (called[r["voice"]] if names else label(r["voice"])) if r["voice"] in called else ""
            r["said"] = f"{r['who']}: {r['text']}" if r["who"] else r["text"]
        return rows

    def _timed(self, note: int, kind: str, rows: list[dict]) -> list[dict]:
        at = {r["n"]: r["at"] for r in self._all("SELECT n, at FROM clocks WHERE kind=? AND note=?", kind, note)} if self.by_the_clock else {}
        return [{**r, "at": time_of_day(at[r["n"]]) if r["n"] in at else clock(r["start"])} for r in rows]

    def set_part(self, note: int, n: int, text: str) -> None:
        with self.db:
            self.db.execute("UPDATE parts SET text=? WHERE note=? AND n=?", (text, note, n))

    def set_slide(self, note: int, n: int, start: float, picture: str, text: str = "") -> None:
        with self.db:
            if self.has_note(note):
                self.db.execute("INSERT OR REPLACE INTO slides(note, n, start, picture, text) VALUES(?,?,?,?,?)", (note, n, start, picture, text))
                self.db.execute("INSERT OR IGNORE INTO clocks VALUES('slide',?,?,?)", (note, n, time.time()))

    def drop_slide(self, note: int, n: int) -> None:
        with self.db:
            memory.delete(self.db, "DELETE FROM slides WHERE note=? AND n=?", note, n)

    def slides(self, note: int) -> list[dict]:
        return self._timed(note, "slide", self._all("SELECT n, start, picture, text FROM slides WHERE note=? ORDER BY start", note))

    def has_note(self, note: int) -> bool:
        return bool(self.db.execute("SELECT 1 FROM notes WHERE id=?", (note,)).fetchone())

    def delete_note(self, note: int) -> None:
        with self.db:
            memory.alone(self.db)
            self._everywhere("note", "notes", "id=?", note)
            self._everywhere("speakers", "speakers", "started=(SELECT started FROM notes WHERE id=?)", note)
            memory.delete(self.db, "DELETE FROM notes WHERE id=?", note)
        memory.wipe(self.db)

    def prune(self, days: int, skip: int = 0) -> list[int]:
        """Delete everything older than `days` (0 = keep forever). Returns the recordings that went."""
        if days <= 0:
            return []
        before = time.time() - days * 86400
        gone = [r["id"] for r in self._all("SELECT id FROM notes WHERE started<? AND id<>?", before, skip)]
        with self.db:  # what came from another device is only too old for this one: that device has its own rule
            old = memory.delete(self.db, "DELETE FROM history WHERE ts<?", before)
            self.db.executemany("DELETE FROM notes WHERE id=?", [(g,) for g in gone])
        if old or gone:
            memory.wipe(self.db)
        return gone

    # dictionary and snippets --------------------------------------------------
    def words(self) -> list[dict]:
        return self._all("SELECT id, word, sounds, source, uses FROM dictionary ORDER BY word COLLATE NOCASE")

    def add_word(self, word: str, sounds: str = "") -> None:
        if word.strip():
            with self.db:
                self.db.execute("INSERT INTO dictionary(word,sounds) VALUES(?,?) ON CONFLICT(word) DO UPDATE SET sounds=excluded.sounds, source='you'",
                                (word.strip(), sounds.strip()))
                self.db.execute("DELETE FROM ignored WHERE word=?", (word.strip().lower(),))
            self._personal = None

    def delete_word(self, id_: int) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO ignored SELECT lower(word) FROM dictionary WHERE id=?", (id_,))
            self.db.execute("DELETE FROM confusions WHERE typed=(SELECT word FROM dictionary WHERE id=?)", (id_,))
            self.db.execute("DELETE FROM dictionary WHERE id=?", (id_,))
        self._personal = None

    # learning ---------------------------------------------------------------------
    def personal(self) -> Personal:
        """Everything known about how this person talks, as a snapshot for the worker threads."""
        if self._personal is None:
            self._personal = Personal(
                [Term(r["word"], [s.strip() for s in r["sounds"].split(",") if s.strip()], r["uses"], json.loads(r["near"]), r["source"] != "used")
                 for r in self._all("SELECT * FROM dictionary")],
                {(r["heard"], r["typed"]): r["n"] for r in self._all("SELECT * FROM confusions")})
        return self._personal

    def _learn_word(self, word: str, source: str, uses: int = 0) -> bool:
        if self.db.execute("SELECT 1 FROM ignored WHERE word=?", (word.lower(),)).fetchone():
            return False
        if self.db.execute("SELECT 1 FROM dictionary WHERE word=? COLLATE NOCASE", (word,)).fetchone():
            return False
        self.db.execute("INSERT INTO dictionary(word,source,uses) VALUES(?,?,?)", (word, source, uses))
        return True

    def learn_use(self, text: str) -> None:
        """After a dictation: which of their words did they use, near what, and is there a new one?"""
        words = WORD.findall(text)
        low = [w.lower() for w in words]
        with self.db:
            for t in self.personal().terms:
                n = len(t.word.split())
                at = [i for i in range(len(words) - n + 1) if " ".join(words[i:i + n]) == t.word]
                if not at:
                    continue
                near = Counter(t.near)
                for i in at:
                    near.update({w for w in low[max(0, i - 8):i] + low[i + n:i + n + 8] if 100 < common().get(w, 0)})
                self.db.execute("UPDATE dictionary SET uses=uses+?, near=? WHERE word=?", (len(at), json.dumps(dict(near.most_common(30))), t.word))
            known = [t.sound for t in self.personal().terms]
            for w in set(unusual(text)):
                self.db.execute("INSERT INTO seen VALUES(?,1) ON CONFLICT(word) DO UPDATE SET n=n+1", (w,))
                n = self.db.execute("SELECT n FROM seen WHERE word=?", (w,)).fetchone()[0]
                # Something that sounds like a word we know is more likely that word, misheard again.
                if n >= 3 and not any(alike(sound(w), k) > 0.8 for k in known):
                    self._learn_word(w, "used", n)
        self._personal = None

    def learn_correction(self, before: str, after: str) -> list[str]:
        """The user edited a transcript. Returns the words learned from it."""
        learned = []
        mine = {t.word.lower(): t.word for t in self.personal().terms}
        with self.db:
            for heard, typed in corrections(before, after):
                if heard in mine and all(ordinary(w) for w in typed.split()):  # they undid a correction of ours
                    self.db.execute("INSERT INTO confusions VALUES(?,?,-1) ON CONFLICT(heard,typed) DO UPDATE SET n=n-1", (typed.lower(), mine[heard]))
                    continue
                if re.search(r"\d", typed) and (not re.search(r"[^\W\d_]", typed) or re.sub(r"[\W_]", "", typed.lower()) == re.sub(r"[\W_]", "", heard)):
                    continue  # "14 30", or "1GB" written "1 GB": an amount, not a word of theirs
                if all(ordinary(w) and w in (w.lower(), w.capitalize()) for w in typed.split()) and not (" " in typed and typed == typed.title()):
                    continue  # there/their: ordinary words, nothing personal
                self.db.execute("INSERT INTO confusions VALUES(?,?,1) ON CONFLICT(heard,typed) DO UPDATE SET n=max(n,0)+1", (heard, typed))
                self.db.execute("DELETE FROM dictionary WHERE source='used' AND lower(word)=?", (heard,))  # we had learned the mistake
                self.db.execute("DELETE FROM ignored WHERE word=?", (typed.lower(),))
                if not self._learn_word(typed, "fixed", 1):
                    self.db.execute("UPDATE dictionary SET word=?, source=CASE source WHEN 'used' THEN 'fixed' ELSE source END WHERE word=? COLLATE NOCASE", (typed, typed))
                learned.append(typed)
        self._personal = None
        return learned

    def learn_words(self, found: list[tuple[str, int]]) -> int:
        """Words found in the user's own writing."""
        with self.db:
            n = sum(self._learn_word(w, "notes", min(20, n)) for w, n in found)
        self._personal = None
        return n

    def forget_learned(self) -> None:
        with self.db:
            self.db.execute("DELETE FROM dictionary WHERE source<>'you'")
            for t in ("confusions", "seen", "ignored"):
                self.db.execute(f"DELETE FROM {t}")
        self._personal = None

    def edit_history(self, id_: int, text: str, learn: bool = True) -> list[str]:
        row = self.db.execute("SELECT text FROM history WHERE id=?", (id_,)).fetchone()
        if not row or not text.strip() or row["text"] == text:
            return []
        with self.db:
            self.db.execute("UPDATE history SET text=? WHERE id=?", (text, id_))
        return self.learn_correction(row["text"], text) if learn else []

    def snippets(self) -> list[dict]:
        return self._all("SELECT * FROM snippets ORDER BY trigger COLLATE NOCASE")

    def add_snippet(self, trigger: str, text: str) -> None:
        if trigger.strip() and text.strip():
            with self.db:
                self.db.execute("INSERT INTO snippets(trigger,text) VALUES(?,?) ON CONFLICT(trigger) DO UPDATE SET text=excluded.text",
                                (trigger.strip(), text))

    def reread(self) -> None:
        self._personal = None

    def bring(self, text: str) -> bring.Found:
        """Words and snippets from a list out of another app. What is there already stays, and gains what the list adds."""
        got = bring.read(text)
        have = {w["word"].lower(): w for w in self.words()}
        for word, sounds in got.words:
            old = have.get(word.lower())
            known = [s.strip() for s in old["sounds"].split(",") if s.strip()] if old else []
            new = [s.strip() for s in sounds.split(",") if s.strip() and s.strip().lower() not in {k.lower() for k in known}]
            if not old or new or old["source"] != "you":
                self.add_word(old["word"] if old else word, ", ".join([*known, *new]))
        there = {s["trigger"].lower() for s in self.snippets()}
        for trigger, value in got.snippets:
            if trigger.lower() not in there:
                self.add_snippet(trigger, value)
        return got

    def delete_snippet(self, id_: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM snippets WHERE id=?", (id_,))
