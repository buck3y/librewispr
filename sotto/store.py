"""History, long recordings, dictionary and snippets in a local SQLite file."""
from __future__ import annotations

import json
import re
import sqlite3
import time
import unicodedata
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from . import bring, memory
from .config import DATA_DIR
from .habits import Earlier, Example, Habit, Habits
from .learn import WORD, Personal, Term, alike, changes, common, english, ordinary, sound, unusual, worth_asking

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
CREATE TABLE IF NOT EXISTS refused(heard TEXT NOT NULL, typed TEXT NOT NULL, PRIMARY KEY(heard, typed));  -- a word that was put right, and a no to keeping it
CREATE TABLE IF NOT EXISTS ignored(word TEXT PRIMARY KEY);                   -- deleted by the user: don't learn these again
CREATE TABLE IF NOT EXISTS snippets(id INTEGER PRIMARY KEY, trigger TEXT NOT NULL UNIQUE, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, started REAL NOT NULL, title TEXT NOT NULL DEFAULT '', seconds REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS parts(note INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE, n INTEGER NOT NULL, start REAL NOT NULL,
  raw TEXT NOT NULL, text TEXT NOT NULL, PRIMARY KEY(note, n));
CREATE TABLE IF NOT EXISTS slides(note INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE, n INTEGER NOT NULL, start REAL NOT NULL,
  picture TEXT NOT NULL, text TEXT NOT NULL DEFAULT '', PRIMARY KEY(note, n));
-- When something in a recording was said or shown, by the clock. A table of its own, so that an earlier LibreWispr can still write to the others.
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
-- How this person likes things written: what they say, what they want instead, and in which kinds of text. See habits.py.
CREATE TABLE IF NOT EXISTS habits(id INTEGER PRIMARY KEY, said TEXT NOT NULL, typed TEXT NOT NULL, kinds TEXT NOT NULL, fixed INTEGER NOT NULL DEFAULT 0, night INTEGER NOT NULL DEFAULT 0, UNIQUE(said, typed));
CREATE TABLE IF NOT EXISTS unwanted(said TEXT NOT NULL, typed TEXT NOT NULL, PRIMARY KEY(said, typed));  -- habits the user deleted: don't learn these again
-- Each night that changed something here. was: the habits it changed or dropped, to undo it. upto: the newest dictation it had seen. shown: the clean-up model sees earlier corrections.
CREATE TABLE IF NOT EXISTS nights(id INTEGER PRIMARY KEY, ts REAL NOT NULL, was TEXT NOT NULL, tested INTEGER NOT NULL, before INTEGER NOT NULL, after INTEGER NOT NULL, upto REAL NOT NULL, shown INTEGER NOT NULL);
-- Totals survive deleting history, and work when history is switched off.
CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY, words INTEGER NOT NULL, speech_s REAL NOT NULL, count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, name TEXT NOT NULL);  -- the names of synced devices, see sync.py
"""


def _around(text: str, query: str, wide: int = 70) -> str:
    """The words with a little of what stands before and after them, on one line."""
    text = " ".join(text.split())
    at = max(0, text.lower().find(query.lower()))
    begin, end = max(0, at - wide), at + len(query) + wide
    begin = begin and text.find(" ", begin, at) + 1 or begin
    return ("\u2026 " if begin else "") + text[begin:end].strip() + (" \u2026" if end < len(text) else "")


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


def typable(word: str) -> str:
    """On one line and without control characters, which would do something in a terminal."""
    return " ".join("".join(c for c in word if c.isspace() or unicodedata.category(c) != "Cc").split())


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
NO_SHOWING = ("(earlier dictations)", "")  # among the unwanted habits: don't show earlier corrections to the clean-up model


class Store:
    """Use from one thread (the UI thread)."""

    def __init__(self, path: Path | str | None = None):
        if path is None:
            DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = DATA_DIR / "sotto.db"
        self.db = sqlite3.connect(str(path))
        try:
            self._open(str(path))
        except BaseException:  # it's damaged, for example. As long as it's open, Windows doesn't let anybody put it aside
            self.db.close()
            raise

    def _open(self, path: str) -> None:
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.by_the_clock = False  # recordings show the time of day instead of the time since they began
        if self._missing():
            self.db.execute("BEGIN IMMEDIATE")  # another copy may be adding the same at this moment
            for table, col, kind in self._missing():
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
            self.db.commit()
        self.db.execute("PRAGMA secure_delete=ON")  # what is deleted is overwritten, not only unlinked
        memory.prepare(self.db)  # its triggers tell the index what is new, and take out what is deleted
        self._personal: Personal | None = None
        self._habits: Habits | None = None
        self._earlier: Earlier | None = None
        if str(path) != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")  # no waiting for the disk at each dictation. The file is always whole; a power cut can cost the last few
            Path(path).chmod(0o600)

    def _missing(self) -> list[tuple[str, str, str]]:
        """The columns that came after the first version, and aren't there yet."""
        text, number = "TEXT NOT NULL DEFAULT ''", "INTEGER NOT NULL DEFAULT 0"
        later = {"dictionary": {"source": "TEXT NOT NULL DEFAULT 'you'", "uses": number, "near": "TEXT NOT NULL DEFAULT '{}'"},
                 # Why it couldn't be transcribed, where its sound is kept until it can, the project folder it was said in, the device it came from (empty: this one), and what
                 # an agent had asked, when this is the answer.
                 # And for learning overnight: the kind of text, what the clean-up made of it before any habits, and whether the user changed it afterwards.
                 "history": dict.fromkeys(("failed", "audio", "folder", "device", "about", "kind", "plain", "edited"), text),
                 # What it is, the notes written from it, the Markdown file it goes to, the last part that is in there, whether agents may never have it, the device it came
                 # from, and what was in that file before: "new" if it wasn't there, otherwise its size and a hash.
                 "notes": {"kind": "TEXT NOT NULL DEFAULT 'lecture'", "written": text, "file": text, "filed": "INTEGER NOT NULL DEFAULT -1", "private": number, "device": text, "before": text}}
        have = {table: {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")} for table in later}
        return [(table, col, kind) for table, cols in later.items() for col, kind in cols.items() if col not in have[table]]

    @contextmanager
    def in_a_hurry(self):
        """Don't wait for somebody else who is writing at this moment. It fails then, and can be tried again."""
        self.db.execute("PRAGMA busy_timeout=20")
        try:
            yield
        finally:
            self.db.execute("PRAGMA busy_timeout=5000")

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
    def add(self, raw: str, text: str, app: str, speech_s: float, latency_ms: int, polished: bool, keep: bool, folder: str = "", kind: str = "", plain: str = "", about: str = "") -> int:
        """Counts what was said and, with `keep`, puts it into the history. Its number there, or 0."""
        words = len(text.split())
        day = date.today().isoformat()
        with self.db:
            self.db.execute(
                "INSERT INTO daily VALUES(?,?,?,1) ON CONFLICT(day) DO UPDATE SET words=words+excluded.words,"
                " speech_s=speech_s+excluded.speech_s, count=count+1", (day, words, speech_s))
            return self.db.execute(
                "INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms,polished,folder,kind,plain,about) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (time.time(), raw, text, app, words, speech_s, latency_ms, int(polished), folder, kind, plain, about)).lastrowid if keep else 0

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

    def come_home(self, folder: Path) -> None:
        """The data folder was moved, to another computer for example. Sound that waits for another try and slides are known by their whole path, so write down where they are now."""
        with self.db:
            for table, column, inside in (("history", "audio", "untranscribed"), ("slides", "picture", "recordings")):
                for r in self._all(f"SELECT DISTINCT {column} AS path FROM {table} WHERE {column}<>''"):
                    old = re.split(r"[\\/]", r["path"])
                    here = folder.joinpath(*old[max(i for i, p in enumerate(old) if p == inside):]) if inside in old else None
                    if here and str(here) != r["path"] and here.is_file():
                        self.db.execute(f"UPDATE {table} SET {column}=? WHERE {column}=?", (str(here), r["path"]))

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

    def in_recordings(self, query: str, limit: int = 20) -> tuple[int, list[dict]]:
        """In how many recordings these words were said, shown or noted, and the newest of them, each with the first place where they are."""
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        found: dict[int, dict] = {}
        for source, of in (("parts", "parts"), ("slides", "slides")):
            for r in self._all(f"SELECT note, MIN(n) AS n, COUNT(*) AS times FROM {of} WHERE text LIKE ? ESCAPE '\\' GROUP BY note", like):
                found.setdefault(r["note"], {"source": source, "n": r["n"], "text": "", "times": 0})["times"] += r["times"]
        for r in self._all("SELECT id, written, started FROM notes WHERE written LIKE ? ESCAPE '\\'", like):
            if r["id"] not in found:
                parts = memory.sections(r["written"], r["started"])
                n = next((i for i, part in enumerate(parts) if query.lower() in f"{part[0]} {part[2]}".lower()), 0)
                found[r["id"]] = {"source": "notes", "n": n, "text": parts[n][2] if parts else "", "times": 1}
        newest = [r for r in self.notes() if r["id"] in found]
        out = []
        for r in newest[:limit]:
            hit = found[r["id"]]
            text = hit["text"] or next((x["text"] for x in self._all(f"SELECT text FROM {hit['source']} WHERE note=? AND n=?", r["id"], hit["n"])), "")
            out.append({"note": r["id"], "source": hit["source"], "n": hit["n"], "times": hit["times"], "title": r["title"], "when": r["when"], "private": bool(r["private"]), "text": _around(text, query)})
        return len(newest), out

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
                self.db.execute("DELETE FROM seen")  # names from it, on their way to being learned
            else:
                memory.delete(self.db, "DELETE FROM history WHERE id=?", id_)
        memory.wipe(self.db)
        self._earlier = None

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

    def older_than(self, days: int) -> tuple[int, int]:
        """How many dictations and recordings that would delete now."""
        before = time.time() - days * 86400
        return tuple(self._all(f"SELECT COUNT(*) n FROM {table} WHERE {at}<?", before)[0]["n"] for table, at in (("history", "ts"), ("notes", "started")))

    # dictionary and snippets --------------------------------------------------
    def words(self) -> list[dict]:
        return self._all("SELECT id, word, sounds, source, uses FROM dictionary ORDER BY word COLLATE NOCASE, word")

    def add_word(self, word: str, sounds: str = "") -> None:
        """`sounds` takes the place of what it was known to be misheard as. Without any, that stays: to take it away, use change_word."""
        self._add_words([(word, sounds)])

    def _add_words(self, words: list[tuple[str, str]]) -> None:
        words = [(word, sounds) for w, sounds in words if (word := typable(w))]
        with self.db:
            for word, sounds in words:
                self._keep_as(word, "you", sounds)
                self._allow(word)
            self._drop_misheard(words)
        self._personal = None

    def change_word(self, id_: int, word: str, sounds: str) -> None:
        """Another spelling, or other things it's misheard as. What was learned for it stays with it."""
        word, sounds = typable(word), sounds.strip()
        old = next(iter(self._all("SELECT word FROM dictionary WHERE id=?", id_)), None)
        if not old or not word:
            return self.add_word(word, sounds)
        with self.db:
            for f in self._forms(word):
                if f["id"] != id_ and (f["word"] == word or f["source"] == "used"):
                    self.db.execute("DELETE FROM dictionary WHERE id=?", (f["id"],))
                    self._move(f["word"], word)
            self.db.execute("UPDATE dictionary SET word=?, sounds=?, source='you' WHERE id=?", (word, sounds, id_))
            self._move(old["word"], word)
            self._allow(word)
            self._drop_misheard([(word, sounds)])
        self._personal = None

    def delete_word(self, id_: int) -> None:
        word = next((r["word"] for r in self._all("SELECT word FROM dictionary WHERE id=?", id_)), "")
        with self.db:
            forms = self._forms(word)
            self.db.executemany("DELETE FROM dictionary WHERE id=?", [(f["id"],) for f in forms if f["id"] == id_ or f["source"] == "used"])
            stay = {f["word"] for f in self._forms(word)}  # they have "US" and "us", and only want one of them
            self.db.executemany("DELETE FROM confusions WHERE typed=?", [(c["typed"],) for c in self._all("SELECT DISTINCT typed FROM confusions") if c["typed"].lower() == word.lower() and c["typed"] not in stay])
            if word:
                self.db.execute("INSERT OR IGNORE INTO ignored VALUES(?)", (word.lower(),))
        memory.wipe(self.db)
        self._personal = None

    # One word in several capitals: "kaspian" was picked up, and "Kaspian" is what they add. All of these compare in Python, because SQLite's lower() only knows A to Z.
    def _forms(self, word: str) -> list[dict]:
        """This word in the dictionary, whatever its capitals. The person's own come first."""
        return [r for r in self._all("SELECT * FROM dictionary WHERE word=? COLLATE NOCASE OR length(word)=length(?) AND word GLOB '*[^ -~]*' ORDER BY source='used', id", word, word) if r["word"].lower() == word.lower()]

    def _keep_as(self, word: str, source: str, sounds: str = "") -> None:
        """It's in the dictionary, written like this. What was only picked up in other capitals becomes this one, and what a person has added in other capitals stays ("US", "us")
        unless it's put right just now (`source` "fixed")."""
        forms = self._forms(word)
        mine = next((f for f in forms if f["word"] == word), None) or next((f for f in forms if source == "fixed" or f["source"] == "used"), None)
        if not mine:
            self.db.execute("INSERT INTO dictionary(word, sounds, source, uses) VALUES(?,?,?,?)", (word, sounds.strip(), source, int(source == "fixed")))
            return
        same = [mine, *(f for f in forms if f is not mine and f["source"] == "used")]
        sounds = sounds.strip() or ", ".join(dict.fromkeys(x.strip() for f in same for x in f["sounds"].split(",") if x.strip()))
        near = sum((Counter(json.loads(f["near"])) for f in same), Counter())
        source = source if source == "you" or mine["source"] == "used" else mine["source"]
        self.db.executemany("DELETE FROM dictionary WHERE id=?", [(f["id"],) for f in same[1:]])
        self.db.execute("UPDATE dictionary SET word=?, sounds=?, source=?, uses=?, near=? WHERE id=?",
                        (word, sounds, source, sum(f["uses"] for f in same), json.dumps(dict(near.most_common(30))), mine["id"]))
        for f in same:
            self._move(f["word"], word)

    def _move(self, old: str, new: str) -> None:
        """What the one was misheard as, the other is now."""
        if old != new:
            for c in self._all("SELECT heard, n FROM confusions WHERE typed=?", old):
                self.db.execute("INSERT INTO confusions VALUES(?,?,?) ON CONFLICT(heard,typed) DO UPDATE SET n=n+excluded.n", (c["heard"], new, c["n"]))
            self.db.execute("DELETE FROM confusions WHERE typed=?", (old,))

    def _drop_misheard(self, words: list[tuple[str, str]]) -> None:
        """Something that was only picked up and would be put right now was one of these all along, misheard: "Keera", for Kyra."""
        new = Personal([Term(word, sounds.split(",")) for word, sounds in words])
        self.db.executemany("DELETE FROM dictionary WHERE id=?", [(r["id"],) for r in self._all("SELECT id, word FROM dictionary WHERE source='used'") if new.fix(r["word"])[0] != r["word"]])

    def _ignored(self, word: str) -> list[tuple[str]]:
        return [(r["word"],) for r in self._all("SELECT word FROM ignored") if r["word"].lower() == word.lower()]

    def _allow(self, word: str) -> None:
        self.db.executemany("DELETE FROM ignored WHERE word=?", self._ignored(word))

    # learning ---------------------------------------------------------------------
    def personal(self) -> Personal:
        """Everything known about how this person talks, as a snapshot for the worker threads."""
        if self._personal is None:
            self._personal = Personal(
                [Term(r["word"], [s.strip() for s in r["sounds"].split(",") if s.strip()], r["uses"], json.loads(r["near"]), r["source"] != "used")
                 for r in self._all("SELECT * FROM dictionary")],
                {(r["heard"], r["typed"]): r["n"] for r in self._all("SELECT * FROM confusions")},
                [(h.said, h.typed) for h in self.habits().all if "<" not in h.said])
        return self._personal

    def _learn_word(self, word: str, source: str, uses: int = 0) -> bool:
        if self._forms(word) or self._ignored(word):
            return False
        self.db.execute("INSERT INTO dictionary(word,source,uses) VALUES(?,?,?)", (word, source, uses))
        return True

    def learn_use(self, text: str) -> None:
        """After a dictation: which of their words did they use, near what, and is there a new one?"""
        words = WORD.findall(text)
        low = [w.lower() for w in words]
        spots: dict[str, list[int]] = {}
        for i in range(len(words)):
            for n in range(1, 7):
                spots.setdefault(" ".join(words[i:i + n]), []).append(i)
        with self.db:
            for t in self.personal().terms:
                n, at = len(t.word.split()), sorted(set(spots.get(t.word, ())))
                if not at:
                    continue
                near = Counter(t.near)
                for i in at:
                    near.update({w for w in low[max(0, i - 8):i] + low[i + n:i + n + 8] if 100 < common().get(w, 0)})
                self.db.execute("UPDATE dictionary SET uses=uses+?, near=? WHERE word=?", (len(at), json.dumps(dict(near.most_common(30))), t.word))
            known = [t.sound for t in self.personal().terms]
            for w in set(unusual(text)) if english(text) else ():  # elsewhere, "Bitte" would be one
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
            for written, typed in changes(before, after):
                heard = written.lower()
                if heard in mine and all(ordinary(w) for w in typed.split()):  # they undid a correction of ours
                    self._unlearn(typed, mine[heard])
                    continue
                if not worth_asking(written, typed, after):
                    continue
                if re.search(r"\d", typed) and (not re.search(r"[^\W\d_]", typed) or re.sub(r"[\W_]", "", typed.lower()) == re.sub(r"[\W_]", "", heard)):
                    continue  # "14 30", or "1GB" written "1 GB": an amount, not a word of theirs
                if all(ordinary(w) and w in (w.lower(), w.capitalize()) for w in typed.split()) and not (" " in typed and typed == typed.title()):
                    continue  # there/their: ordinary words, nothing personal
                there = mine.get(typed.lower(), typed)
                if sum(map(str.isupper, there)) > sum(map(str.isupper, typed)):  # small letters are quickly typed, and mean nothing
                    typed = there
                self._put_right(heard, typed)
                learned.append(typed)
        self._personal = None
        return learned

    def add_fix(self, heard: str, typed: str) -> None:
        """They put a word right and said yes to keeping it, so it counts even if it's an ordinary one, such as John for Jon."""
        with self.db:
            self.db.execute("DELETE FROM refused WHERE heard=? AND typed=?", (heard.lower(), typed))
        self.learn_fix(heard, typed)

    def learn_fix(self, heard: str, typed: str) -> None:
        with self.db:
            self._put_right(heard.lower(), typed)
        self._personal = None

    def unlearn(self, heard: str, typed: str) -> None:
        """What was put right was right before."""
        with self.db:
            self._unlearn(heard, typed)
        self._personal = None

    def _unlearn(self, heard: str, typed: str) -> None:
        self.db.execute("INSERT INTO confusions VALUES(?,?,-1) ON CONFLICT(heard,typed) DO UPDATE SET n=min(n,0)-1", (heard.lower(), typed))

    def refuse(self, heard: str, typed: str) -> None:
        """They don't want this word for what was heard, so don't ask again."""
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO refused VALUES(?,?)", (heard.lower(), typed))

    def refused(self, heard: str, typed: str) -> bool:
        return bool(self.db.execute("SELECT 1 FROM refused WHERE heard=? AND typed=?", (heard.lower(), typed)).fetchone())

    def _put_right(self, heard: str, typed: str) -> None:
        self.db.execute("INSERT INTO confusions VALUES(?,?,1) ON CONFLICT(heard,typed) DO UPDATE SET n=max(n,0)+1", (heard, typed))
        if heard != typed.lower():  # we had learned the mistake
            self.db.executemany("DELETE FROM dictionary WHERE id=?", [(f["id"],) for f in self._forms(heard) if f["source"] == "used"])
        self._allow(typed)
        self._keep_as(typed, "fixed")

    def learn_words(self, found: list[tuple[str, int]]) -> int:
        """Words found in the user's own writing."""
        with self.db:
            n = sum(self._learn_word(w, "notes", min(20, n)) for w, n in found)
        self._personal = None
        return n

    def forget_learned(self) -> None:
        with self.db:
            self.db.execute("DELETE FROM dictionary WHERE source<>'you'")
            for t in ("confusions", "seen", "ignored", "refused", "habits", "unwanted", "nights"):
                self.db.execute(f"DELETE FROM {t}")
        memory.wipe(self.db)
        self._personal = self._habits = self._earlier = None

    def edit_history(self, id_: int, text: str, learn: bool = True) -> list[str]:
        row = self.db.execute("SELECT text FROM history WHERE id=?", (id_,)).fetchone()
        if not row or not text.strip() or row["text"] == text:
            return []
        with self.db:
            self.db.execute("UPDATE history SET text=?, edited='1' WHERE id=?", (text, id_))
        self._earlier = None
        return self.learn_correction(row["text"], text) if learn else []

    def snippets(self) -> list[dict]:
        return self._all("SELECT * FROM snippets ORDER BY trigger COLLATE NOCASE")

    def add_snippet(self, trigger: str, text: str) -> None:
        if trigger.strip() and text.strip():
            with self.db:
                self.db.execute("INSERT INTO snippets(trigger,text) VALUES(?,?) ON CONFLICT(trigger) DO UPDATE SET text=excluded.text",
                                (trigger.strip(), text))

    def change_snippet(self, id_: int, trigger: str, text: str) -> None:
        trigger = trigger.strip()
        if not trigger or not text.strip():
            return
        with self.db:
            self.db.execute("DELETE FROM snippets WHERE trigger=? AND id<>?", (trigger, id_))
            there = self.db.execute("UPDATE snippets SET trigger=?, text=? WHERE id=?", (trigger, text, id_)).rowcount
        if not there:  # deleted meanwhile, on another device
            self.add_snippet(trigger, text)

    def reread(self) -> None:
        self._personal = self._habits = self._earlier = None

    def bring(self, text: str) -> bring.Found:
        """Words and snippets from a list out of another app. What is there already stays, and gains what the list adds."""
        got = bring.read(text)
        have = {w["word"].lower(): w for w in self.words()}
        add = []
        for word, sounds in got.words:
            old = have.get(word.lower())
            known = {s.lower(): s for s in map(str.strip, f"{old['sounds'] if old else ''},{sounds}".split(",")) if s}
            add.append((old["word"] if old and old["source"] != "used" else word, ", ".join(known.values())))
        self._add_words(add)
        there = {s["trigger"].lower() for s in self.snippets()}
        for trigger, value in got.snippets:
            if trigger.lower() not in there:
                self.add_snippet(trigger, value)
        return got

    def delete_snippet(self, id_: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM snippets WHERE id=?", (id_,))
        memory.wipe(self.db)

    # learning overnight -------------------------------------------------------------
    def examples(self) -> tuple[list[Example], int, float]:
        """What LibreWispr wrote before any habits and what became of it, oldest first; how many of these the last night had seen; and when the newest was said."""
        rows = self._all("SELECT ts, kind, plain, raw, text, edited FROM history WHERE plain<>'' AND text<>'' ORDER BY ts, id")
        upto = (self._night() or {"upto": 0})["upto"]
        return [Example(r["kind"], r["plain"], r["text"], bool(r["edited"]), r["raw"]) for r in rows], sum(r["ts"] <= upto for r in rows), rows[-1]["ts"] if rows else 0

    def _night(self) -> dict | None:
        return next(iter(self._all("SELECT * FROM nights ORDER BY id DESC LIMIT 1")), None)

    def habits(self) -> Habits:
        """How this person likes things written, as a snapshot for the worker threads."""
        if self._habits is None:
            self._habits = Habits([Habit(r["said"], r["typed"], tuple(json.loads(r["kinds"])), r["fixed"])
                                   for r in self._all("SELECT * FROM habits h WHERE NOT EXISTS(SELECT 1 FROM unwanted u WHERE u.said=h.said AND u.typed=h.typed)")])
        return self._habits

    def unwanted(self) -> set[tuple[str, str]]:
        return {(r["said"], r["typed"]) for r in self._all("SELECT * FROM unwanted")}

    def earlier(self) -> Earlier | None:
        """Corrected dictations to show to the clean-up model, if a night found that it helps."""
        if not (self._night() or {"shown": 0})["shown"]:
            return None
        if self._earlier is None:
            self._earlier = Earlier(self.examples()[0][-3000:])
        return self._earlier

    def _put_habits(self, habits: list[Habit], night: int = 0) -> None:
        self.db.executemany("INSERT INTO habits(said, typed, kinds, fixed, night) VALUES(?,?,?,?,?) ON CONFLICT(said, typed) DO UPDATE SET kinds=excluded.kinds, fixed=excluded.fixed",
                            [(h.said, h.typed, json.dumps(sorted(h.kinds)), h.fixed, night) for h in habits])

    def add_night(self, new: list[Habit], changed: list[Habit], gone: list[Habit], tested: int, before: int, after: int, upto: float, shown: bool = False) -> None:
        """What a night came to. All of it is saved, or nothing. Another device or the user may have changed the habits since it began, so only what it worked out is touched."""
        no = self.unwanted()
        new, changed = ([h for h in hs if (h.said, h.typed) not in no] for hs in (new, changed))
        there = {(h.said, h.typed): h for h in self.habits().all}
        was = [there[h.said, h.typed] for h in (*changed, *gone) if (h.said, h.typed) in there]
        with self.db:
            night = self.db.execute("INSERT INTO nights(ts, was, tested, before, after, upto, shown) VALUES(?,?,?,?,?,?,?)",
                                    (time.time(), json.dumps([[h.said, h.typed, h.kinds, h.fixed] for h in was]), tested, before, after, upto, int(shown))).lastrowid
            self.db.executemany("DELETE FROM habits WHERE said=? AND typed=?", [(h.said, h.typed) for h in gone])
            self._put_habits([*new, *changed], night)
        self._personal = self._habits = self._earlier = None

    def last_night(self) -> dict | None:
        """For showing: when it was, and what was learned that is still there."""
        night = self._night()
        if not night:
            return None
        new = {(r["said"], r["typed"]) for r in self._all("SELECT said, typed FROM habits WHERE night=?", night["id"])}
        prior = next(iter(self._all("SELECT shown FROM nights WHERE id<? ORDER BY id DESC LIMIT 1", night["id"])), {"shown": 0})
        return {"ts": night["ts"], "shown": bool(night["shown"] and not prior["shown"]), "tested": night["tested"], "before": night["before"], "after": night["after"], "new": [h for h in self.habits().all if (h.said, h.typed) in new]}

    def undo_night(self) -> None:
        """Back to how things were the day before. What was learned that night isn't learned again."""
        if not (night := self._night()):
            return
        with self.db:
            if self.last_night()["shown"]:
                self.db.execute("INSERT OR IGNORE INTO unwanted VALUES(?,?)", NO_SHOWING)
            self.db.execute("INSERT OR IGNORE INTO unwanted SELECT said, typed FROM habits WHERE night=?", (night["id"],))
            self.db.execute("DELETE FROM habits WHERE night=?", (night["id"],))
            self._put_habits([Habit(said, typed, tuple(kinds), fixed) for said, typed, kinds, fixed in json.loads(night["was"])])
            self.db.execute("DELETE FROM nights WHERE id=?", (night["id"],))
        self._personal = self._habits = self._earlier = None

    def delete_habit(self, said: str, typed: str) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO unwanted VALUES(?,?)", (said, typed))
            self.db.execute("DELETE FROM habits WHERE said=? AND typed=?", (said, typed))
        memory.wipe(self.db)
        self._personal = self._habits = None
