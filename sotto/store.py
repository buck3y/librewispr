"""History, long recordings, dictionary and snippets in a local SQLite file."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import DATA_DIR
from .habits import Earlier, Example, Habit, Habits, dump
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
-- Each night that changed something, with all the habits there were after it. The last one that wasn't undone counts.
CREATE TABLE IF NOT EXISTS nights(id INTEGER PRIMARY KEY, ts REAL NOT NULL, habits TEXT NOT NULL, new TEXT NOT NULL, tested INTEGER NOT NULL,
  before INTEGER NOT NULL, after INTEGER NOT NULL, upto REAL NOT NULL, shown INTEGER NOT NULL DEFAULT 0);  -- shown: the clean-up model sees earlier corrections
CREATE TABLE IF NOT EXISTS unwanted(said TEXT NOT NULL, typed TEXT NOT NULL, PRIMARY KEY(said, typed));  -- habits the user deleted: don't learn these again
-- Totals survive deleting history, and work when history is switched off.
CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY, words INTEGER NOT NULL, speech_s REAL NOT NULL, count INTEGER NOT NULL);
"""


def day_name(day: date, today: date) -> str:
    if day in (today, today - timedelta(days=1)):
        return "Today" if day == today else "Yesterday"
    return f"{day:%B} {day.day}" + ("" if day.year == today.year else f", {day.year}")


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


SESSION_GAP_S = 90 * 60
NO_SHOWING = ("(earlier dictations)", "")  # among the unwanted habits: don't show earlier corrections to the clean-up model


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
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(dictionary)")}
        for col, kind in (("source", "TEXT NOT NULL DEFAULT 'you'"), ("uses", "INTEGER NOT NULL DEFAULT 0"), ("near", "TEXT NOT NULL DEFAULT '{}'")):
            if col not in have:
                self.db.execute(f"ALTER TABLE dictionary ADD COLUMN {col} {kind}")
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(history)")}
        # Why it couldn't be transcribed, where its sound is kept until it can, and the project folder it was said in.
        # And for learning overnight: the kind of text, what the clean-up made of it before any habits, and whether the user changed it afterwards.
        for col in ("failed", "audio", "folder", "kind", "plain", "edited"):
            if col not in have:
                self.db.execute(f"ALTER TABLE history ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        have = {r["name"] for r in self.db.execute("PRAGMA table_info(notes)")}
        # What it is, the notes written from it, the Markdown file it goes to, and the last part that is in there.
        for col, kind in (("kind", "TEXT NOT NULL DEFAULT 'lecture'"), ("written", "TEXT NOT NULL DEFAULT ''"), ("file", "TEXT NOT NULL DEFAULT ''"), ("filed", "INTEGER NOT NULL DEFAULT -1")):
            if col not in have:
                self.db.execute(f"ALTER TABLE notes ADD COLUMN {col} {kind}")
        self._personal: Personal | None = None
        self._habits: Habits | None = None
        self._earlier: Earlier | None = None
        if str(path) != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
            Path(path).chmod(0o600)

    def _all(self, q: str, *a) -> list[dict]:
        return [dict(r) for r in self.db.execute(q, a)]

    # history -----------------------------------------------------------------
    def add(self, raw: str, text: str, app: str, speech_s: float, latency_ms: int, polished: bool, keep: bool, folder: str = "", kind: str = "", plain: str = "") -> None:
        words = len(text.split())
        day = date.today().isoformat()
        with self.db:
            self.db.execute(
                "INSERT INTO daily VALUES(?,?,?,1) ON CONFLICT(day) DO UPDATE SET words=words+excluded.words,"
                " speech_s=speech_s+excluded.speech_s, count=count+1", (day, words, speech_s))
            if keep:
                self.db.execute(
                    "INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms,polished,folder,kind,plain) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (time.time(), raw, text, app, words, speech_s, latency_ms, int(polished), folder, kind, plain))

    def sessions(self, folder: str = "", limit: int = 40) -> list[dict]:
        """What was dictated into one project without a long break, newest first: the prompts of a working session."""
        rows = self._all("SELECT ts, text, folder FROM history WHERE folder<>'' AND text<>'' AND (?='' OR folder=?) ORDER BY ts", folder, folder)
        out: list[dict] = []
        latest: dict[str, dict] = {}
        for r in rows:
            s = latest.get(r["folder"])
            if not s or r["ts"] - s["until"] > SESSION_GAP_S:
                s = latest[r["folder"]] = {"id": r["ts"], "folder": r["folder"], "name": Path(r["folder"]).name, "since": r["ts"], "said": []}
                out.append(s)
            s["until"] = r["ts"]
            s["said"].append({"time": datetime.fromtimestamp(r["ts"]).strftime("%I:%M %p").lstrip("0"), "text": r["text"]})
        today = date.today()
        for s in out:
            s["when"] = f"{day_name(datetime.fromtimestamp(s['since']).date(), today)}, {s['said'][0]['time']}" + (f" to {s['said'][-1]['time']}" if len(s["said"]) > 1 else "")
            s["count"], s["preview"] = len(s["said"]), s["said"][0]["text"][:160]
        return sorted(out, key=lambda s: -s["until"])[:limit]

    def recap(self, session: dict) -> str:
        """A session's dictations as a prompt for a new one."""
        said = "\n".join(f"{i}. ({s['time']}) {s['text']}" for i, s in enumerate(session["said"], 1))
        return ("I was working on this project in an earlier session that has closed. Below is everything I said in it, in order. Use it to understand what I want and where I got to. "
                f"Check the current state of the files before doing anything, because some of it may be done already.\n\n{said}")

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

    def history(self, query: str = "", limit: int = 300) -> list[dict]:
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        rows = self._all("SELECT * FROM history WHERE text LIKE ? ESCAPE '\\' ORDER BY ts DESC LIMIT ?", like, limit)
        today = date.today()
        prev = None
        for r in rows:
            d = datetime.fromtimestamp(r["ts"])
            r["time"] = d.strftime("%I:%M %p").lstrip("0")
            day = d.date()
            r["day"] = day_name(day, today)
            r["first"] = r["day"] != prev
            prev = r["day"]
        return rows

    def delete_history(self, id_: int | None = None) -> None:
        with self.db:
            if id_ is None:
                self.db.execute("DELETE FROM history")
            else:
                self.db.execute("DELETE FROM history WHERE id=?", (id_,))
        self._earlier = None

    def stats(self) -> dict:
        r = self._all("SELECT COALESCE(SUM(words),0) w, COALESCE(SUM(speech_s),0) s FROM daily")[0]
        days = {x["day"] for x in self._all("SELECT day FROM daily")}
        d = date.today()
        if d.isoformat() not in days:
            d -= timedelta(days=1)  # today isn't over: yesterday's streak still stands
        streak = 0
        while d.isoformat() in days:
            streak += 1
            d -= timedelta(days=1)
        return {"words": r["w"], "wpm": round(r["w"] / (r["s"] / 60)) if r["s"] > 5 else 0, "streak": streak}

    # long recordings ------------------------------------------------------------
    def new_note(self, kind: str = "lecture") -> int:
        with self.db:
            return self.db.execute("INSERT INTO notes(started, kind) VALUES(?,?)", (time.time(), kind)).lastrowid

    def note(self, note: int) -> dict | None:
        return next(iter(self._all("SELECT * FROM notes WHERE id=?", note)), None)

    def add_part(self, note: int, n: int, start: float, raw: str, text: str) -> None:
        with self.db:
            if self.db.execute("SELECT 1 FROM notes WHERE id=?", (note,)).fetchone():  # it may have been deleted meanwhile
                self.db.execute("INSERT OR REPLACE INTO parts VALUES(?,?,?,?,?)", (note, n, start, raw, text))

    def set_note(self, note: int, **values) -> None:
        with self.db:
            for k, v in values.items():
                assert k in ("title", "seconds", "kind", "written", "file", "filed")
                self.db.execute(f"UPDATE notes SET {k}=? WHERE id=?", (v, note))

    def notes(self) -> list[dict]:
        rows = self._all("SELECT n.*, (SELECT text FROM parts WHERE note=n.id AND text<>'' ORDER BY n LIMIT 1) AS preview,"
                         " (SELECT COUNT(*) FROM parts WHERE note=n.id AND text<>'') AS parts FROM notes n ORDER BY started DESC")
        today = date.today()
        for r in rows:
            d = datetime.fromtimestamp(r["started"])
            r["when"] = f"{day_name(d.date(), today)}, " + d.strftime("%I:%M %p").lstrip("0")
            r["length"] = clock(r["seconds"])
            r["preview"] = (r["preview"] or "")[:200]
            r["name"] = r["title"] or " ".join(r["preview"].split()[:7]).rstrip(".,;:?!") or "Recording"
        return rows

    def parts(self, note: int) -> list[dict]:
        rows = self._all("SELECT n, start, text FROM parts WHERE note=? AND text<>'' ORDER BY n", note)
        for r in rows:
            r["at"] = clock(r["start"])
        return rows

    def set_slide(self, note: int, n: int, start: float, picture: str, text: str = "") -> None:
        with self.db:
            if self.has_note(note):
                self.db.execute("INSERT OR REPLACE INTO slides VALUES(?,?,?,?,?)", (note, n, start, picture, text))

    def drop_slide(self, note: int, n: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM slides WHERE note=? AND n=?", (note, n))

    def slides(self, note: int) -> list[dict]:
        return [{**r, "at": clock(r["start"])} for r in self._all("SELECT n, start, picture, text FROM slides WHERE note=? ORDER BY start", note)]

    def has_note(self, note: int) -> bool:
        return bool(self.db.execute("SELECT 1 FROM notes WHERE id=?", (note,)).fetchone())

    def delete_note(self, note: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM notes WHERE id=?", (note,))

    def prune(self, days: int, skip: int = 0) -> list[int]:
        """Delete everything older than `days` (0 = keep forever). Returns the recordings that went."""
        if days <= 0:
            return []
        before = time.time() - days * 86400
        gone = [r["id"] for r in self._all("SELECT id FROM notes WHERE started<? AND id<>?", before, skip)]
        with self.db:
            self.db.execute("DELETE FROM history WHERE ts<?", (before,))
            self.db.executemany("DELETE FROM notes WHERE id=?", [(g,) for g in gone])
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
            for t in ("confusions", "seen", "ignored", "nights", "unwanted"):
                self.db.execute(f"DELETE FROM {t}")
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

    def delete_snippet(self, id_: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM snippets WHERE id=?", (id_,))

    # learning overnight -------------------------------------------------------------
    def examples(self) -> tuple[list[Example], int, float]:
        """What Sotto wrote before any habits and what became of it, oldest first; how many of these the last night had seen; and when the newest was said."""
        rows = self._all("SELECT ts, kind, plain, raw, text, edited FROM history WHERE plain<>'' AND text<>'' ORDER BY ts, id")
        upto = (self._night() or {"upto": 0})["upto"]
        return [Example(r["kind"], r["plain"], r["text"], bool(r["edited"]), r["raw"]) for r in rows], sum(r["ts"] <= upto for r in rows), rows[-1]["ts"] if rows else 0

    def _night(self) -> dict | None:
        return next(iter(self._all("SELECT * FROM nights ORDER BY id DESC LIMIT 1")), None)

    def habits(self) -> Habits:
        """How this person likes things written, as a snapshot for the worker threads."""
        if self._habits is None:
            night = self._night()
            self._habits = Habits([Habit(h["said"], h["typed"], tuple(h["kinds"]), h["fixed"], h["broke"]) for h in json.loads(night["habits"])] if night else [])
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

    def add_night(self, habits: list[Habit], new: list[Habit], tested: int, before: int, after: int, upto: float, shown: bool = False) -> None:
        with self.db:
            self.db.execute("INSERT INTO nights(ts,habits,new,tested,before,after,upto,shown) VALUES(?,?,?,?,?,?,?,?)",
                            (time.time(), json.dumps(dump(habits)), json.dumps([[h.said, h.typed] for h in new]), tested, before, after, upto, int(shown)))
        self._habits = self._earlier = None

    def last_night(self) -> dict | None:
        """For showing: when it was, and what was learned that is still there."""
        night = self._night()
        if not night:
            return None
        new = {tuple(p) for p in json.loads(night["new"])}
        prior = next(iter(self._all("SELECT shown FROM nights WHERE id<? ORDER BY id DESC LIMIT 1", night["id"])), {"shown": 0})
        return {"ts": night["ts"], "shown": bool(night["shown"] and not prior["shown"]), "tested": night["tested"], "before": night["before"], "after": night["after"], "new": [h for h in self.habits().all if (h.said, h.typed) in new]}

    def undo_night(self) -> None:
        """Back to how things were the day before. What was learned that night isn't learned again."""
        if night := self._night():
            refused = json.loads(night["new"]) + ([NO_SHOWING] if self.last_night()["shown"] else [])
            with self.db:
                self.db.executemany("INSERT OR IGNORE INTO unwanted VALUES(?,?)", refused)
                self.db.execute("DELETE FROM nights WHERE id=?", (night["id"],))
            self._habits = self._earlier = None

    def delete_habit(self, said: str, typed: str) -> None:
        """From every version, so that undoing a night doesn't bring it back."""
        with self.db:
            for n in self._all("SELECT id, habits FROM nights"):
                kept = [h for h in json.loads(n["habits"]) if (h["said"], h["typed"]) != (said, typed)]
                self.db.execute("UPDATE nights SET habits=? WHERE id=?", (json.dumps(kept), n["id"]))
            self.db.execute("INSERT OR IGNORE INTO unwanted VALUES(?,?)", (said, typed))
        self._habits = None
