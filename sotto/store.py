"""History, dictionary and snippets in a local SQLite file. Audio is never stored."""
from __future__ import annotations

import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS history(
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, raw TEXT NOT NULL, text TEXT NOT NULL,
  app TEXT NOT NULL DEFAULT '', words INTEGER NOT NULL, speech_s REAL NOT NULL, latency_ms INTEGER NOT NULL,
  polished INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS history_ts ON history(ts);
CREATE TABLE IF NOT EXISTS dictionary(id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE, sounds TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS snippets(id INTEGER PRIMARY KEY, trigger TEXT NOT NULL UNIQUE, text TEXT NOT NULL);
-- Totals survive deleting history, and work when history is switched off.
CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY, words INTEGER NOT NULL, speech_s REAL NOT NULL, count INTEGER NOT NULL);
"""


class Store:
    """Use from one thread (the UI thread)."""

    def __init__(self, path: Path | str | None = None):
        if path is None:
            DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = DATA_DIR / "sotto.db"
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        if str(path) != ":memory:":
            Path(path).chmod(0o600)

    def _all(self, q: str, *a) -> list[dict]:
        return [dict(r) for r in self.db.execute(q, a)]

    # history -----------------------------------------------------------------
    def add(self, raw: str, text: str, app: str, speech_s: float, latency_ms: int, polished: bool, keep: bool) -> None:
        words = len(text.split())
        day = date.today().isoformat()
        with self.db:
            self.db.execute(
                "INSERT INTO daily VALUES(?,?,?,1) ON CONFLICT(day) DO UPDATE SET words=words+excluded.words,"
                " speech_s=speech_s+excluded.speech_s, count=count+1", (day, words, speech_s))
            if keep:
                self.db.execute(
                    "INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms,polished) VALUES(?,?,?,?,?,?,?,?)",
                    (time.time(), raw, text, app, words, speech_s, latency_ms, int(polished)))

    def history(self, query: str = "", limit: int = 300) -> list[dict]:
        like = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        rows = self._all("SELECT * FROM history WHERE text LIKE ? ESCAPE '\\' ORDER BY ts DESC LIMIT ?", like, limit)
        today = date.today()
        prev = None
        for r in rows:
            d = datetime.fromtimestamp(r["ts"])
            r["time"] = d.strftime("%I:%M %p").lstrip("0")
            day = d.date()
            r["day"] = ("Today" if day == today else "Yesterday" if day == today - timedelta(days=1)
                        else f"{d:%B} {d.day}" + ("" if day.year == today.year else f", {day.year}"))
            r["first"] = r["day"] != prev
            prev = r["day"]
        return rows

    def delete_history(self, id_: int | None = None) -> None:
        with self.db:
            if id_ is None:
                self.db.execute("DELETE FROM history")
            else:
                self.db.execute("DELETE FROM history WHERE id=?", (id_,))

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

    # dictionary and snippets --------------------------------------------------
    def words(self) -> list[dict]:
        return self._all("SELECT * FROM dictionary ORDER BY word COLLATE NOCASE")

    def add_word(self, word: str, sounds: str = "") -> None:
        if word.strip():
            with self.db:
                self.db.execute("INSERT INTO dictionary(word,sounds) VALUES(?,?) ON CONFLICT(word) DO UPDATE SET sounds=excluded.sounds",
                                (word.strip(), sounds.strip()))

    def delete_word(self, id_: int) -> None:
        with self.db:
            self.db.execute("DELETE FROM dictionary WHERE id=?", (id_,))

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
