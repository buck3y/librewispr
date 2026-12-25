"""Finding what was said: a full-text index over dictations, transcripts, written notes and slides, in SQLite's own FTS5. No model is needed.

The index is only an index. It can be thrown away and made again from what is stored, see rebuild(). Everything that knows how things are stored is in Shelf: which entries
are new or changed, and what one of them says. Triggers in the database keep a list of these and take deleted entries out of the index in the same moment, whoever deletes them.

An entry becomes one or more moments: a dictation is one, a recording has one for each piece of its transcript, each slide and each section of its written notes."""
from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from heapq import nlargest
from pathlib import Path

from . import when
from .learn import Personal, alike, ordinary, sound
from .text import categorize
from .when import fold

_SAID = """CREATE VIRTUAL TABLE IF NOT EXISTS said USING fts5(words, about, tokenize="unicode61 remove_diacritics 0")"""  # the words as plain() makes them
_SAID_GONE = "CREATE TRIGGER IF NOT EXISTS moments_gone AFTER DELETE ON moments BEGIN DELETE FROM said WHERE rowid=old.id; END"
_OVERWRITE = "INSERT INTO said(said, rank) VALUES('secure-delete', 1)"  # otherwise deleted words stay in the file until they happen to be merged away
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS moments(id INTEGER PRIMARY KEY, source TEXT NOT NULL, ref INTEGER NOT NULL, n INTEGER NOT NULL, ts REAL NOT NULL,
  kind TEXT NOT NULL, place TEXT NOT NULL, lang TEXT NOT NULL, UNIQUE(source, ref, n));
CREATE INDEX IF NOT EXISTS moments_ts ON moments(ts);
{_SAID};
CREATE TABLE IF NOT EXISTS unread(source TEXT NOT NULL, ref INTEGER NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(source, ref, n));  -- new or changed since the index last looked
-- The triggers don't say OR IGNORE: the statement that fires one has its own rule for conflicts, and that would win.
CREATE TABLE IF NOT EXISTS memory(made TEXT NOT NULL);  -- how the index was made. Something else is asked for: make it again
{_SAID_GONE};
CREATE TRIGGER IF NOT EXISTS history_new AFTER INSERT ON history BEGIN INSERT INTO unread SELECT 'history', new.id, 0 WHERE NOT EXISTS (SELECT 1 FROM unread WHERE source='history' AND ref=new.id AND n=0); END;
CREATE TRIGGER IF NOT EXISTS history_changed AFTER UPDATE OF ts, text, app, folder ON history BEGIN INSERT INTO unread SELECT 'history', new.id, 0 WHERE NOT EXISTS (SELECT 1 FROM unread WHERE source='history' AND ref=new.id AND n=0); END;
CREATE TRIGGER IF NOT EXISTS history_gone AFTER DELETE ON history BEGIN
  DELETE FROM moments WHERE source='history' AND ref=old.id; DELETE FROM unread WHERE source='history' AND ref=old.id; END;
CREATE TRIGGER IF NOT EXISTS parts_new AFTER INSERT ON parts BEGIN INSERT INTO unread SELECT 'parts', new.note, new.n WHERE NOT EXISTS (SELECT 1 FROM unread WHERE source='parts' AND ref=new.note AND n=new.n); END;
CREATE TRIGGER IF NOT EXISTS parts_changed AFTER UPDATE ON parts BEGIN INSERT INTO unread SELECT 'parts', new.note, new.n WHERE NOT EXISTS (SELECT 1 FROM unread WHERE source='parts' AND ref=new.note AND n=new.n); END;
CREATE TRIGGER IF NOT EXISTS parts_gone AFTER DELETE ON parts BEGIN DELETE FROM moments WHERE source='parts' AND ref=old.note AND n=old.n; END;
CREATE TRIGGER IF NOT EXISTS slides_new AFTER INSERT ON slides BEGIN INSERT INTO unread SELECT 'slides', new.note, new.n WHERE NOT EXISTS (SELECT 1 FROM unread WHERE source='slides' AND ref=new.note AND n=new.n); END;
CREATE TRIGGER IF NOT EXISTS slides_changed AFTER UPDATE ON slides BEGIN INSERT INTO unread SELECT 'slides', new.note, new.n WHERE NOT EXISTS (SELECT 1 FROM unread WHERE source='slides' AND ref=new.note AND n=new.n); END;
CREATE TRIGGER IF NOT EXISTS slides_gone AFTER DELETE ON slides BEGIN DELETE FROM moments WHERE source='slides' AND ref=old.note AND n=old.n; END;
CREATE TRIGGER IF NOT EXISTS notes_changed AFTER UPDATE OF started, title, kind, written ON notes BEGIN INSERT INTO unread SELECT 'notes', new.id, 0 WHERE NOT EXISTS (SELECT 1 FROM unread WHERE source='notes' AND ref=new.id AND n=0); END;
CREATE TRIGGER IF NOT EXISTS speakers_new AFTER INSERT ON speakers WHEN new.names<>'{{}}' BEGIN INSERT INTO unread SELECT 'notes', id, 0 FROM notes WHERE started=new.started AND NOT EXISTS (SELECT 1 FROM unread WHERE source='notes' AND ref=notes.id AND n=0); END;
CREATE TRIGGER IF NOT EXISTS speakers_named AFTER UPDATE OF names ON speakers WHEN new.names<>old.names BEGIN INSERT INTO unread SELECT 'notes', id, 0 FROM notes WHERE started=new.started AND NOT EXISTS (SELECT 1 FROM unread WHERE source='notes' AND ref=notes.id AND n=0); END;
CREATE TRIGGER IF NOT EXISTS notes_gone AFTER DELETE ON notes BEGIN
  DELETE FROM moments WHERE source IN ('parts', 'slides', 'notes') AND ref=old.id; DELETE FROM unread WHERE source IN ('parts', 'slides', 'notes') AND ref=old.id; END;
"""
_NOBODY = re.compile(r"|You|Call|Speaker \d+")  # no name
MANY = 2000  # matches
SHARE = 0.3    # of a question, that the passages behind an answer need to have. In our tests, right answers had more and most made-up ones less
LITTLE = 0.25  # what a word counts that is mostly about the asking
WEAK = 0.25    # of the best score. In our tests nothing below it was ever the answer, and what isn't there can't distract
MORE = 0.3   # what a word counts that wasn't in the question
OVERWRITES = sqlite3.sqlite_version_info >= (3, 42)  # can it take single words out of the file for good?
FORMAT = 1  # raise it when what goes into the index changes


def prepare(db: sqlite3.Connection) -> str:
    """Make the tables, all or none. Returns what is in the way, if there can't be an index: everything else goes on without."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='said'").fetchone():
        script = SCHEMA
    else:
        script = f"BEGIN IMMEDIATE; {SCHEMA}; {_OVERWRITE if OVERWRITES else ''}; COMMIT"
    try:
        db.executescript(script)
    except sqlite3.OperationalError as e:
        if db.in_transaction:
            db.execute("ROLLBACK")
        if "no such module" in str(e):
            return "This computer's SQLite has no full-text search"
        if "full" in str(e):
            return "The disk is full, so there's no index yet"
        raise
    return ""


def alone(db: sqlite3.Connection) -> None:
    """Wait for the database before anything is deleted, not in the middle of it. If another program has made the index again, SQLite first has to read up on it, and from then on it
    doesn't wait for anybody: it says "database is locked" at once."""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")


def delete(db: sqlite3.Connection, statement: str, *given) -> int:
    """Delete something that was said, inside `with db`. One by one the words are overwritten in the index, which takes a millisecond each. For many it's faster to take them out
    and have the index write itself again. Returns how many went.
    Counting them first has another use: SQLite notices that the tables were made again. Finding that out in the middle of deleting makes it say "no such table"."""
    alone(db)
    many = db.execute(statement.replace("DELETE", "SELECT COUNT(*)", 1), given).fetchone()[0] > 500 and db.execute("SELECT 1 FROM sqlite_master WHERE name='said'").fetchone()
    if many and OVERWRITES:
        db.execute("INSERT INTO said(said, rank) VALUES('secure-delete', 0)")
    n = db.execute(statement, given).rowcount
    if many:
        db.execute("INSERT INTO said(said) VALUES('rebuild')")
        if OVERWRITES:
            db.execute("INSERT INTO said(said, rank) VALUES('secure-delete', 1)")
    return n


wiped = True  # False: the last time, somebody was reading. Hub.prune tries again


def wipe(db: sqlite3.Connection) -> None:
    """After deleting: nothing of it stays in the files, neither in the index nor in the write-ahead log."""
    if not OVERWRITES and db.execute("SELECT 1 FROM sqlite_master WHERE name='said'").fetchone():
        db.execute("INSERT INTO said(said) VALUES('optimize')")
        db.commit()
    global wiped
    patience = db.execute("PRAGMA busy_timeout").fetchone()[0]
    db.execute("PRAGMA busy_timeout=250")  # with somebody reading, it would wait for as long as they do, and the interface with it
    wiped = not db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
    db.execute(f"PRAGMA busy_timeout={patience}")


# --- how things are stored ---------------------------------------------------------------------------------

@dataclass
class Moment:
    source: str      # history | parts | slides | notes: with `ref` and `n`, where it is stored
    ref: int         # the dictation or the recording
    n: int
    ts: float        # when it was said
    kind: str        # dictation | agent | lecture | meeting | talk
    text: str
    place: str = ""  # the project or app it was said to
    title: str = ""  # of the recording, or the agent's question that this answers
    heading: str = ""
    start: float = -1    # seconds into the recording, or -1
    file: str = ""       # the readable file it is in, if there is one
    id: int = 0
    score: float = 0.0
    extract: str = ""  # of a long one, the stretch that matters
    who: str = ""    # who said it, where the voices were told apart: You, Call, Speaker 2 or a name
    device: str = ""  # the name of the device it came from, if that wasn't this one
    private: bool = False  # kept from agents

    @property
    def key(self) -> tuple[str, int, int]:
        return self.source, self.ref, self.n

    @property
    def said(self) -> str:
        return f"{self.who}: {self.text}" if self.who else self.text

    @property
    def recorded(self) -> bool:
        return self.source != "history"

    @property
    def about(self) -> str:
        """Not said, but it helps to find it. The project and the kind aren't in here: a question that names them prefers those moments, see _search()."""
        return f"{self.title} {self.heading} {'' if _NOBODY.fullmatch(self.who) else self.who}".strip()


class Shelf:
    """Everything that knows where things are kept: today, tables in sotto.db. What the index and the answers need from it are these few functions."""

    def __init__(self, db: sqlite3.Connection):
        from .store import Store  # which needs this
        self.db, self.store = db, Store.reading(db)

    def unread(self, limit: int) -> list[tuple[str, int, int]]:
        """Entries that are new or have changed."""
        return [tuple(r) for r in self.db.execute("SELECT source, ref, n FROM unread LIMIT ?", (limit,))]

    def read_up(self, entries: Iterable[tuple[str, int, int]]) -> None:
        self.db.executemany("DELETE FROM unread WHERE source=? AND ref=? AND n=?", entries)

    def everything(self) -> None:
        """Have it all read again."""
        for source, table in (("'history', id, 0", "history"), ("'notes', id, 0", "notes")):
            self.db.execute(f"INSERT OR IGNORE INTO unread SELECT {source} FROM {table}")

    def moments(self, source: str, ref: int, n: int = 0, known: dict | None = None) -> list[Moment]:
        """What an entry says now. "notes" stands for all of a recording. `known` keeps transcripts, for whoever asks for one piece after the other."""
        if source == "history":
            r = self.db.execute("SELECT * FROM history WHERE id=?", (ref,)).fetchone()
            if not r or not r["text"].strip():
                return []
            asked = r["about"] if "about" in r.keys() else ""
            agent = r["folder"] or asked or categorize(r["app"], "") == "prompts" or r["app"] == "agent"
            return [Moment("history", ref, 0, r["ts"], "agent" if agent else "dictation", r["text"], re.split(r"[\\/]", r["folder"].rstrip("\\/"))[-1] or r["app"], title=asked, device=self._device(r["device"]))]
        note = self.store.note(ref)
        if not note:
            return []
        known, out = {} if known is None else known, []
        if source != "slides" and ref not in known:
            known[ref] = self.store.parts(ref)
        for table, rows in (("parts", known[ref] if source != "slides" else ()), ("slides", self.store.slides(ref) if source != "parts" else ())):
            out += [Moment(table, ref, r["n"], note["started"] + r["start"], note["kind"], r["text"], start=r["start"], who=r.get("who", "")) for r in rows if r["text"] and (source == "notes" or r["n"] == n)]
        if source == "notes":
            for i, (heading, start, body) in enumerate(sections(note["written"], note["started"])):
                out.append(Moment("notes", ref, i, note["started"] + max(0, start), note["kind"], body, heading=heading, start=start))
        for m in out:
            m.title, m.file, m.device, m.private = note["title"], note["file"], self._device(note["device"]), bool(note["private"] % 2)
        return out

    def _device(self, id_: str) -> str:
        found = self.db.execute("SELECT name FROM devices WHERE id=?", (id_,)).fetchone() if id_ else None
        return found[0] if found else ""

    def private(self) -> set[int]:
        """Recordings that are kept from agents. The column counts how often that was switched, and odd is private."""
        return {r[0] for r in self.db.execute("SELECT id FROM notes WHERE private%2")}

    def around(self, m: Moment, before: int = 1, after: int = 2) -> list[Moment]:
        """A moment with what was said just before and after it. For dictations that's the same project within an hour: orders to an agent come in series."""
        if m.source == "parts":
            said = [x for x in self.moments("notes", m.ref) if x.source == "parts"]
            i = next((i for i, x in enumerate(said) if x.n == m.n), None)
            return [m] if i is None else said[max(0, i - before):i + after + 1]
        r = self.db.execute("SELECT * FROM history WHERE id=?", (m.ref,)).fetchone() if m.source == "history" else None
        if not r or not r["folder"]:
            return [m]
        near = [x[0] for x in self.db.execute("SELECT id FROM history WHERE folder=? AND ts<? AND ts>? ORDER BY ts DESC LIMIT ?", (r["folder"], r["ts"], r["ts"] - 3600, before))][::-1]
        near += [m.ref, *(x[0] for x in self.db.execute("SELECT id FROM history WHERE folder=? AND ts>? AND ts<? ORDER BY ts LIMIT ?", (r["folder"], r["ts"], r["ts"] + 3600, after)))]
        return [x for i in near for x in self.moments("history", i)]

    def counts(self) -> dict[str, int]:
        """How much there is of each kind, for saying what is searched."""
        out = Counter({r[0]: r[1] for r in self.db.execute("SELECT kind, COUNT(*) FROM moments WHERE source='history' GROUP BY kind")})
        out["recording"] = self.db.execute("SELECT COUNT(DISTINCT ref) FROM moments WHERE source<>'history'").fetchone()[0]
        return dict(out)


def sections(written: str, started: float = 0) -> list[tuple[str, float, str]]:
    """Written notes in parts: (heading, seconds or -1, text). First what stands before the first topic."""
    from .sheet import _topics  # which needs the store, which needs this
    head, topics = _topics(written, started)
    out = [("", -1.0, head), *((x["title"], float(x["start"]) if x["start"] is not None else -1.0, x["body"]) for x in topics)]
    return [x for x in out if x[2]]


# --- words ------------------------------------------------------------------------------------------------------

_CJK = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7a3"
_TOKEN = re.compile(rf"[{_CJK}]+|[^\W_{_CJK}]+")
_HUMP = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_ARTICLE = re.compile(r"^(?:وال|بال|كال|فال|لل|ال)(?=\w{3})")  # Arabic writes "the" onto the word


_SIGNS = {"$": " dollar ", "€": " euro ", "£": " pound ", "%": " percent "}  # "$12" is also "twelve dollars"


def plain(text: str) -> str:
    """The words of a text the way the index keeps them. Chinese, Japanese and Korean don't have spaces where a word ends, so there each character stands alone and words are found as phrases."""
    split = [w for w in re.findall(r"\w+", text) if _HUMP.search(w)]  # readSelection is also "read selection"
    out = []
    for w in _TOKEN.findall(re.sub(r"[$€£%]", lambda m: _SIGNS[m[0]], fold(text))):
        out += w if re.match(f"[{_CJK}]", w) else [_ARTICLE.sub("", w)]
    return " ".join([*out, *(fold(_HUMP.sub(" ", w)) for w in split)])


COMMON = {  # words that say nothing about what a question is about, and give its language away
    "en": "the a an and or but of to in on at for from with by about as is are was were be been am do does did have has had i you he she it we they me my your his her our their us them this that these those what which who whom whose when where why how "
          "can could would should will shall may might not no so if than then there here just also any some again ever now until each every over out off up down s t re ll ve d m",
    "de": "worum woruber ging geht der die das den dem des ein eine einer einen einem und oder aber von zu im in am an auf fur mit bei aus nach uber als ist sind war waren sein bin hat haben hatte hatten ich du er sie es wir ihr mich mir dich dir uns euch mein meine meinen unser "
          "was welche welcher welches wer wen wem wann wo warum wie kann konnte sollte soll wird werden nicht kein keine so wenn dann da hier auch noch gesagt sagte gesprochen denn mal eigentlich",
    "nl": "ging gaat waarover de het een en of maar van te in op aan voor met bij uit naar over als is zijn was waren ben heb heeft hebben had ik jij je hij zij ze wij we mij mijn jouw ons onze dit dat deze die wat welke wie wanneer waar waarom hoe kan kon zou moet zal niet geen dan er hier ook nog gezegd zei",
    "fr": "agissait agit etait portait le la les un une des du de et ou mais a au aux en dans sur pour avec par comme est sont etait etaient etre ai as avons avez ont avait je tu il elle on nous vous ils elles me moi te toi se mon ma mes notre votre ce cette ces que quel quelle quels quelles qui quand ou pourquoi "
          "comment combien peut pas ne si y qu c d l j n s t m dit parle est-ce",
    "es": "fue trataba trato iba el la los las un una unos unas y o pero de del a al en para con por como es son era eran ser he has ha hemos han habia yo tu el ella nosotros ellos me mi mis te se nos nuestro nuestra este esta esto que cual cuales quien cuando donde por cuanto cuanta puede no si hay dije dijo hablamos",
    "it": "trattava parlava fu il lo la i gli le un uno una e o ma di del della dei delle a al alla in nel nella su per con da come e sono era erano essere ho hai ha abbiamo hanno io tu lui lei noi voi loro mi mio mia ci si questo questa che quale quali chi quando dove perche come quanto quanta puo non se c ho detto parlato",
    "pt": "foi tratava falou o a os as um uma uns umas e ou mas de do da dos das em no na nos nas para com por como e sao era eram ser tenho tem temos eu tu ele ela nos eles me meu minha se este esta isto que qual quais quem quando onde porque quanto quanta pode nao se ha disse falamos",
    "pl": "i lub ale z ze do w we na o od po dla przy jak jest sa byl byla bylo byly byc mam ma mamy maja ja ty on ona ono my wy oni mnie moj moja moje nasz ten ta to co ktory ktora ktore kto kiedy gdzie dlaczego jaki jaka jakie ile moze nie tak czy sie juz powiedzial mowilem mowilam",
    "el": "ο η το οι τα τον την του τησ των ενα μια και η αλλα απο σε στο στη στην στον στα για με ειναι ηταν εχω εχει ειχε εγω εσυ μου μασ σου αυτο αυτη τι ποιο ποια ποιοσ ποτε που γιατι πωσ ποσο μπορει δεν να θα αν ειπα ειπαμε",
    "ar": "في من على الى عن مع هو هي هذا هذه ذلك كان كانت يكون انا انت نحن ما ماذا من متى اين لماذا كيف كم هل لا لم لن ان او و قد قلت قلنا",
    "vi": "la va hoac nhung cua tu den trong tren cho voi ve nhu co khong toi ban anh chi chung ta minh nay kia do gi nao ai khi nao dau tai sao the bao nhieu duoc da se dang cung thi ma noi",
}
COMMON = {lang: frozenset(plain(words).split()) for lang, words in COMMON.items()}
# Mostly about the asking, but now and then about the matter: "the talk in Copenhagen". They count, a little.
FAINT = frozenset("ask asked say said says tell told talk talked mention mentioned discuss discussed think thing things much many still let lets get got getting make made making do doing go going want wanted need needed give giving take happen happens happened being see saw seen spend spent send sent old use used using long big fast often end beginning middle gesagt gesprochen parle dit dijo hablamos detto parlato".split())
_SMALL_SIGNS = set("的了是在我你他她它们們这那個个有和就不也都很到说說要去会會着看好自己什么甚麼怎哪谁誰吗嗎呢吧啊几幾")
_KANA = re.compile(r"^[\u3040-\u309f]+$")
_KOREAN_SMALL = {"무엇", "뭐라", "라고", "했지", "했나", "언제", "어디", "누가", "우리", "하고", "에서", "으로", "하는", "말했", "에게", "대해", "했어"}


def language(words: str) -> str:
    """Which language a folded text is in, as far as its little words tell. Empty if they don't."""
    if m := re.search(f"[{_CJK}]", words):
        return "ko" if "\uac00" <= m[0] else "ja" if re.search("[\u3040-\u30ff]", words) else "zh"
    have = Counter(words.split())
    best, n = max(((lang, sum(have[w] for w in small if w in have)) for lang, small in COMMON.items()), key=lambda x: x[1])
    return best if n >= 2 else ""


# Words that people swap for each other when they come back to something. A general model knows many more; these are for when there is none.
_SAME = [g.split() for g in (
    "decide decided decision agree agreed settle settled choose chose final entscheiden entschieden entscheidung beschlossen decidir decidido decision decider",
    "price pricing cost costs charge fee dollar dollars euro euros preis preise kostet kosten precio cuesta prix coute",
    "phone telephone number telefon nummer telefono", "mail mails email emails", "deadline due", "buy bought order ordered purchase kaufen gekauft bestellt", "launch launched release opening",
    "bug error broken crash problem fehler", "appointment termin cita", "child children kid kids kinder ninos", "ill sick krank", "meeting call", "colour color farbe", "flat apartment wohnung", "holiday holidays vacation urlaub ferien",
    "doctor dr arzt", "team colleague colleagues", "picture photo image", "start begin", "end finish", "wedding married marry hochzeit boda")]
_ALSO = {w: [x for x in g if x != w] for g in _SAME for w in g}
_ENDINGS = set("e n en er es ies ied em s t st te ten ter et a o os as i y ie ia ed d in ing ung u um ow ami ach om ego ej ym ich nen ne ge gen al ale ly".split()) | set("οσ ου ο οι α ασ εσ η ησ ων ησε ι".split()) | {"", "ات", "ون", "ين", "ة", "ه"}


def _kin(a: str, b: str) -> bool:
    """Are these the same word with different endings?"""
    same = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return same >= max(3, math.ceil(len(b) * 0.6)) and a[same:] in _ENDINGS and b[same:] in _ENDINGS and (same > 3 or {a[same:], b[same:]} <= {"", "s", "es", "y", "ies", "ing"})


@dataclass
class Query:
    """A question, taken apart."""
    words: str                       # folded
    ideas: list[list[tuple[str, float]]] = field(default_factory=list)  # each a list of (phrase, weight) that mean the same
    more: list[str] = field(default_factory=list)  # other words that a passage with the answer may have. It's good to have them and no harm not to
    span: when.Span | None = None
    kinds: set[str] = field(default_factory=set)
    place: str = ""
    there: bool = False  # the question says that it was said there, rather than only naming it
    lang: str = ""
    worth: dict[int, float] = field(default_factory=dict)  # how much each idea says: the rarer, the more
    never: set[int] = field(default_factory=set)   # which ideas nobody ever mentioned
    names: set[int] = field(default_factory=set)   # which are names
    topic: set[int] = field(default_factory=set)   # and which come after "about"

    def holds(self, text: str, others: Iterable[str], answer: str = "") -> bool:
        """Can this answer to the question come from this text? Not if it only copies a rare word from the question, which the text doesn't have: "the cookie banner". Not if next to nothing of the question is in there, nor what it's about, nor the names. A name may also be
        missing if it's said together with something else of the question in one of the others: "Lena is getting married", and later only "the wedding is in Porto"."""
        words = plain(text)
        if self.lang and (lang := language(words)) and lang != self.lang or not self.worth:
            return True  # who can tell
        have, more = self._in(f" {words} "), 0.15 * sum(f" {p} " in f" {words} " for p in self.more)
        if sum(self.worth[i] for i in have) / sum(self.worth.values()) + more < SHARE or self.topic and not self.topic & have and more < SHARE:
            return False
        said = plain(answer).split()
        most = max((w for i, w in self.worth.items() if i not in self.never), default=0.0)
        rare = {i for i, w in self.worth.items() if i in self.never or w >= most}
        if any(_kin(w, self.ideas[i][0][0]) for i in rare - have - self.names for w in said if not when.is_date(w)):
            return False
        matter = set(self.worth) - self.names
        return all(any(n in (there := self._in(f" {plain(o)} ")) and there & matter for o in others) for n in self.names & set(self.worth) - have)

    def _in(self, text: str) -> set[int]:
        return {i for i in self.worth if any(f" {p} " in text for p, _ in self.ideas[i])}


@dataclass
class Found:
    moments: list[Moment]
    query: Query
    ms: float = 0.0


_KINDS = {"lecture": "lecture lectures seminar vorlesung vorlesungen college hoorcollege cours clase lezione aula wyklad διαλεξη محاضرة",
          "meeting": "meeting meetings call besprechung termin vergadering reunion reuniao riunione spotkanie συσκεψη اجتماع zoom teams meet", "talk": "memo memos voice"}
_KINDS = {w: k for k, words in _KINDS.items() for w in plain(words).split()}
_KINDS_ASIAN = {"讲座": "lecture", "講座": "lecture", "講義": "lecture", "授業": "lecture", "강의": "lecture", "会议": "meeting", "會議": "meeting", "会議": "meeting", "회의": "meeting", "bai giang": "lecture", "cuoc hop": "meeting"}
_LATEST = frozenset(plain("last latest newest letzte letzten letzter letztes laatste dernier derniere ultimo ultima ostatni ostatnia ostatnie ostatnim ostatniej τελευταιο τελευταια الأخير الأخيرة").split())
_LATEST_ASIAN = ("上次", "上一次", "上一堂", "最近", "前回", "最後", "지난", "마지막", "vua roi", "gan nhat")


_PROJECT = set("project projekt proyecto projet progetto repo agent".split())
_ABOUT = {"en": "about|regarding", "de": "uber|wegen", "nl": "over", "fr": "sur", "es": "sobre", "pt": "sobre", "it": "su|sul|sulla"}


def quoted(phrase: str) -> str:
    return '"' + phrase.replace('"', '""') + '"'


class Memory:
    """The index. Any thread may use it: it has a connection of its own."""

    def __init__(self, path: Path | str, kinds: Callable[[], Iterable[str]] = lambda: ("dictation", "agent", "recording")):
        self._lock = threading.RLock()
        self._kinds = kinds  # what may be searched. The rest isn't even in the index
        self.db = sqlite3.connect(str(path), check_same_thread=False, timeout=20, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.trouble = prepare(self.db)
        self.ready = not self.trouble
        self.shelf = Shelf(self.db)
        self._places: list[tuple[str, bool]] | None = None  # projects and apps
        self._not = ""  # what the one who asks may not have, as a condition on the id
        self.db.execute("PRAGMA temp_store=MEMORY")
        self.db.execute("CREATE TABLE temp.hidden(id INTEGER PRIMARY KEY)")
        if self.ready:
            self.db.execute("CREATE VIRTUAL TABLE temp.vocabulary USING fts5vocab(main, said, row)")

    def close(self) -> None:
        with self._lock:
            self.db.close()

    # --- keeping it up to date --------------------------------------------------------------------------------
    def rebuild(self) -> None:
        """Throw the index away and make it again from what is stored."""
        with self._lock, self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for statement in ("DROP TRIGGER IF EXISTS moments_gone", "DELETE FROM moments", "DROP TABLE said", _SAID, _SAID_GONE):  # not one by one: others are waiting to write
                self.db.execute(statement)
            if OVERWRITES:
                self.db.execute("INSERT INTO said(said, rank) VALUES('secure-delete', 1)")
            self.shelf.everything()
            self.db.execute("DELETE FROM memory")
            self.db.execute("INSERT INTO memory VALUES(?)", (self._made(),))

    def _made(self) -> str:
        return json.dumps([FORMAT, sorted(self._kinds())])

    def refresh(self) -> int:
        """Take in what is new. Returns how much that was."""
        done = 0
        with self._lock:
            if not self.ready:
                return 0
            made = self.db.execute("SELECT made FROM memory").fetchone()
            if not made or made[0] != self._made():
                self.rebuild()
        kinds = set(self._kinds())
        while True:
            with self._lock, self.db:
                if not self.shelf.unread(1):  # without a wait for another program that is writing
                    return done
                self.db.execute("BEGIN IMMEDIATE")
                since = time.monotonic()
                entries, known, read = self.shelf.unread(200), {}, 0
                for source, ref, n in entries:
                    if read and time.monotonic() - since > 0.05:  # one can be a whole recording, and a dictation is waiting to be written down
                        break
                    read += 1
                    self.db.execute("DELETE FROM moments WHERE ref=? AND " + ("source IN ('parts', 'slides', 'notes')" if source == "notes" else "source=? AND n=?"), (ref,) if source == "notes" else (ref, source, n))
                    for m in self.shelf.moments(source, ref, n, known):
                        if (m.kind if m.source == "history" else "recording") in kinds:
                            words = plain(m.text)
                            id_ = self.db.execute("INSERT INTO moments(source,ref,n,ts,kind,place,lang) VALUES(?,?,?,?,?,?,?)", (m.source, m.ref, m.n, m.ts, m.kind, m.place, language(words))).lastrowid
                            self.db.execute("INSERT INTO said(rowid, words, about) VALUES(?,?,?)", (id_, words, plain(m.about)))
                self.shelf.read_up(entries[:read])
            done += read
            if read:
                self._places = None
            if read == len(entries) < 200:
                return done
            time.sleep(min(0.12, time.monotonic() - since))  # whoever waits looks again every tenth of a second. A dictation must not wait until everything is read

    # --- taking a question apart ------------------------------------------------------------------------------
    def _matches(self, phrases: str) -> int:
        return self.db.execute(f"SELECT COUNT(*) FROM said WHERE said MATCH ? {self._not}", (phrases,)).fetchone()[0]

    def _like(self, word: str) -> list[str]:
        """Words of the index that are this one with another ending."""
        if len(word) < 3 or not word.isalpha():
            return []
        start = word[:max(3, math.ceil(len(word) * 0.6))]
        near = [r[0] for r in self.db.execute("SELECT term FROM vocabulary WHERE term>=? AND term<? LIMIT 300", (start, start + "\U0010ffff"))]
        out = []
        for w in near:
            if w != word and _kin(w, word):
                out.append(w)
        return out

    def _sounds_like(self, word: str) -> list[str]:
        """For a word that was never said: the ones that sound the same. It may have been misheard, now or then."""
        if len(word) < 4 or not word.isascii() or not word.isalpha() or ordinary(word):
            return []
        mine, out = sound(word), []
        for (w,) in self.db.execute("SELECT term FROM vocabulary WHERE length(term) BETWEEN ? AND ? AND substr(term, 1, 1) IN (SELECT value FROM json_each(?))",
                                    (len(word) - 2, len(word) + 2, json.dumps(list(next((g for g in ("ckqg", "sczx", "fpv", "jgy", "aeiouh", "bp", "dt", "mn", "vw") if word[0] in g), word[0]))))):
            if w.isalpha() and 2 * len(set(w) & set(word)) > len(set(word)) and (like := alike(sound(w), mine)) >= 0.86:
                out.append((like, w))
        return [w for _, w in sorted(out, reverse=True)[:3]]

    def take_apart(self, question: str, personal: Personal | None, now: float, more: Iterable[str] = ()) -> Query:
        """`more`: other words for it, from a general model."""
        if personal:
            question = personal.fix(question)[0]
        q = Query(plain(question), span=when.find(question, now))
        folded = fold(question)
        q.lang = language(q.words)
        small = COMMON.get(q.lang) or frozenset().union(*COMMON.values())
        words = f" {q.words} "
        if q.span and q.span.sure:
            words = words.replace(f" {plain(q.span.words)} ", " ", 1)
        q.kinds = {_KINDS[w] for w in words.split() if w in _KINDS} | {k for w, k in _KINDS_ASIAN.items() if w in folded}
        if not q.span and q.kinds:
            q.span, words = self._last(words, folded, q.kinds, now)
        q.place, q.there = self._place(words)
        if q.there:  # that's where to look, not what to look for
            words = " ".join(["", *(w for w in words.split() if w not in _PROJECT and w not in plain(q.place).split()), ""])
        for t in personal.terms if personal else []:  # names and terms, with everything they get misheard as
            name = plain(t.word)
            if name and f" {name} " in words:
                words = words.replace(f" {name} ", " \0 ")
                heard = {plain(s) for s in [*t.sounds, *(h for (h, typed), n in personal.confusions.items() if typed == t.word and n > 0)]} - {name, ""}
                q.ideas.append([(name, 1.0), *((s, 0.95) for s in heard)])
        for pair in personal.same if personal else []:  # and what they write instead of what they say. Some of it was said before LibreWispr knew
            said, typed = map(plain, pair)
            for one, other in ((said, typed), (typed, said)):
                if one and other and one != other and f" {one} " in words and not set(one.split()) <= small:
                    words = words.replace(f" {one} ", " \0 ")
                    q.ideas.append([(one, 1.0), (other, 0.95)])
        for run in re.findall(rf"[{_CJK}](?: [{_CJK}])*", words):
            signs = run.split()
            pairs = ["".join(p) for p in zip(signs, signs[1:])] or signs
            keep = [p for p in pairs if not (set(p) & _SMALL_SIGNS or _KANA.match(p) or p in _KOREAN_SMALL)]
            q.ideas += [[(" ".join(p), 1.0)] for p in dict.fromkeys(keep or pairs)]
        rest = [w for w in re.sub(rf"[{_CJK}\0]", " ", words).split() if w not in small]
        rest = list(dict.fromkeys(rest))
        # In "what was yesterday's lecture about?" the lecture is where to look, in "when is the lecture?" it's what to look for.
        where = _KINDS if q.ideas or q.span and q.span.sure or any(w not in FAINT and w not in _KINDS for w in rest) else {}
        for i, w in enumerate(rest):
            if w in FAINT or w in where:
                q.ideas.append([(w, LITTLE)])
                continue
            idea = [(w, 1.0)]
            if i + 1 < len(rest) and self._matches(quoted(joined := w + rest[i + 1])) and joined not in rest:  # "clean up", "cleanup"
                idea.append((joined, 0.9))
            idea += [(x, 0.9) for x in self._like(w)]
            if len(idea) == 1 and not self._matches(quoted(w)):
                idea += [(x, 0.8) for x in (self._sounds_like(w) if q.lang in ("", "en") else [])] or [(f"{w[:k]} {w[k:]}", 0.9) for k in range(3, len(w) - 2) if self._matches(quoted(f"{w[:k]} {w[k:]}"))][:2]
            idea += [(x, 0.5) for x in _ALSO.get(w, [])]
            q.ideas.append(idea)
        about = (re.split(rf"\b(?:{_ABOUT.get(q.lang, _ABOUT['en'])})\b", folded, maxsplit=1)[1:] or [""])[-1]
        named = {plain(w) for w in re.findall(r"(?<=[\w,'’] )[A-Z][\w-]+", question)} if q.lang in ("en", "") else set()  # in German every noun has a capital
        for i, idea in enumerate(q.ideas):
            word = idea[0][0]
            if word in named and not when.is_date(word) or personal and any(plain(t.word) == word for t in personal.terms):
                q.names.add(i)
            if idea[0][1] > LITTLE and f" {word} " in f" {plain(about)} ":
                q.topic.add(i)
        have = {p for idea in q.ideas for p, _ in idea} | set(small)
        q.more = [p for p in dict.fromkeys(plain(m) for m in more) if p and p not in have and p not in FAINT][:16]
        return q

    def _place(self, words: str) -> tuple[str, bool]:
        """The project or app that a question names: "in the api project", "on Slack", or just "ledger" if there is such a project."""
        best = "", False
        if self._places is None:
            self._places = [(place, bool(project)) for place, project in self.db.execute("SELECT place, MAX(kind='agent') FROM moments WHERE place<>'' GROUP BY place")]
        for place, project in self._places:
            name = plain(place)
            if project and f" {name} " in words:
                best = place, False
            if re.search(rf" (?:project|projekt|proyecto|projet|progetto|repo|agent|in|on|to|via|auf|bei) (?:the )?{re.escape(name)} ", words):
                return place, True
            for part in name.split():
                if len(part) > 2 and re.search(rf" {re.escape(part)} (?:project|projekt|proyecto|projet|progetto|repo|agent) | (?:project|projekt|repo|agent|told|tell) (?:the )?{re.escape(part)} ", words):
                    best = place, True
        return best

    # --- finding ------------------------------------------------------------------------------------------------
    def find(self, question: str, personal: Personal | None = None, limit: int = 10, now: float | None = None, more: Iterable[str] = (), for_agent: bool = False) -> Found:
        """The moments that fit a question best, best first. An agent gets nothing from private recordings."""
        begun, now = time.perf_counter(), now or time.time()
        if not self.ready:
            return Found([], Query(question))
        def look() -> tuple[list[Moment], Query]:
            self._catch_up()
            with self._lock:
                self._hide(for_agent)
                q = self.take_apart(question, personal, now, more)
                return self._search(q, limit, now), q
        try:
            found, q = look()
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError:  # the index is damaged. It's only an index
            self.rebuild()
            found, q = look()
        return Found(found, q, (time.perf_counter() - begun) * 1000)

    def _catch_up(self) -> None:
        """What is new goes in first. If it can't, for example because the disk is full, what is there can be searched all the same."""
        try:
            self.refresh()
        except sqlite3.OperationalError:
            pass

    def _hide(self, for_agent: bool) -> None:
        """Agents get nothing from private recordings. These don't even count: otherwise, what an agent finds instead would tell it which words are in them.
        And nobody gets what was switched off a moment ago, even if it couldn't be taken out yet."""
        private = self.shelf.private() if for_agent else set()
        made = self.db.execute("SELECT made FROM memory").fetchone()
        off = {"dictation", "agent", "recording"} - set(self._kinds()) if made and made[0] != self._made() else set()
        self._not = ""
        if private or off:
            self.db.execute("DELETE FROM temp.hidden")
            self.db.execute("INSERT INTO temp.hidden SELECT id FROM moments WHERE source<>'history' AND ref IN (SELECT value FROM json_each(?)) OR (CASE source WHEN 'history' THEN kind ELSE 'recording' END) IN (SELECT value FROM json_each(?))",
                            (json.dumps([*private]), json.dumps([*off])))
            self._not = "AND rowid NOT IN (SELECT id FROM temp.hidden)"

    def still(self, moments: Iterable[Moment], for_agent: bool = False) -> list[Moment]:
        """What was found some time ago, as it is now. What has been deleted since, or may no longer be searched, or by this one, isn't among it."""
        self._catch_up()
        out = []
        with self._lock:
            self._hide(for_agent)
            for m in moments:
                there = self.db.execute(f"SELECT 1 FROM moments WHERE source=? AND ref=? AND n=? {self._not}", m.key).fetchone()
                if now := next((x for x in self.shelf.moments(*m.key) if x.key == m.key), None) if there else None:
                    now.extract = m.extract if now.text == m.text else ""
                    out.append(now)
        return out

    def private(self, moments: Iterable[Moment]) -> bool:
        """Is one of these from a recording that is private by now?"""
        with self._lock:
            return not self.shelf.private().isdisjoint(m.ref for m in moments if m.recorded)

    def _last(self, words: str, folded: str, kinds: set[str], now: float) -> tuple[when.Span | None, str]:
        """"The last lecture" is a time as well: that of the newest one. Returns it, and the words without it."""
        said = words.split()
        last = next((a for i, a in enumerate(said) if a in _LATEST and any(b in _KINDS for b in said[max(0, i - 1):i + 2])), "") or next((a for a in _LATEST_ASIAN if a in folded), "")
        found = self.db.execute("SELECT MIN(ts) AS a, MAX(ts) AS b FROM moments WHERE source<>'history' AND kind IN (SELECT value FROM json_each(?)) " + self._not + " GROUP BY ref HAVING a<=? ORDER BY a DESC LIMIT 1",
                                (json.dumps(sorted(kinds)), now)).fetchone() if last else None
        return (when.Span(found["a"], found["b"] + 1, last, True), words.replace(f" {plain(last)} ", " ", 1)) if found else (None, words)

    def _search(self, q: Query, limit: int, now: float) -> list[Moment]:
        total = self.db.execute(f"SELECT COUNT(*) FROM moments WHERE 1 {self._not}").fetchone()[0]
        scores: dict[int, float] = {}
        strong: dict[int, float] = {}  # how much of the question is in it
        weights = 0.0
        champions: list[int] = []  # the best one for each word by itself, the rarest word first
        fits: dict[int, set[int]] = {}  # which of the words that matter each one has
        ideas = q.ideas + [[(p, MORE), *((x, MORE) for x in self._like(p))] for p in q.more]
        sized = [(self._matches(phrases := " OR ".join(quoted(p) for p, _ in idea)), i, phrases, idea) for i, idea in enumerate(ideas)]
        for size, i, phrases, idea in sorted(sized):  # the rare ones first
            worth, asked = math.log(1 + total / max(size, 0.5)) * max(w for _, w in idea), i < len(q.ideas)
            if asked and idea[0][1] > LITTLE and idea[0][0] not in _SAME[0]:  # "decided" is how one asks. People say "let's go with twelve"
                q.worth[i] = worth
                if not size:
                    q.never.add(i)
            if not size:
                continue
            weights += worth if asked else 0
            got: dict[int, float] = {}
            if size > MANY:  # so common that how often it's in there says nothing. If there's something rarer to go by, it only adds to that
                got = {id_: worth / 2 for (id_,) in self.db.execute(f"SELECT rowid FROM said WHERE said MATCH ? {self._not}", (phrases,)) if id_ in scores or not scores}
            else:
                for weight in dict.fromkeys(w for _, w in idea):
                    for id_, s in self.db.execute(f"SELECT rowid, bm25(said, 1.0, 0.7) FROM said WHERE said MATCH ? {self._not}", (" OR ".join(quoted(p) for p, w in idea if w == weight),)):
                        got[id_] = max(got.get(id_, 0.0), min(-s * weight, 2 * worth))
            if asked and got and idea[0][1] > LITTLE:
                champions.append(max(got, key=lambda i: (got[i], i)))
                for id_ in got:
                    fits.setdefault(id_, set()).add(i)
            for id_, s in got.items():
                scores[id_] = scores.get(id_, 0.0) + s
                strong[id_] = strong.get(id_, 0.0) + (worth if asked else worth / 2)
        if not champions:
            if any(idea[0][1] > LITTLE for idea in q.ideas) and not (q.span and q.span.near):
                return []  # "who is going to the opera?" Nothing about an opera, and "going" alone is no reason
            if q.span or q.kinds or q.place:
                scores.clear()  # "what was yesterday's lecture about?" has nothing to look for but a time and a kind
        rows = self._rows(q, scores, now, champions, fits)
        out = []
        # "What does Hetzner cost?" isn't about what else costs something. A passage without the name has to share something rarer: "Lena is getting married", "the wedding is in Porto".
        # Only for names that are said seldom: what everything is about, people leave out.
        rare = 0.6 * math.log(1 + total)
        names = {i for i in q.names if q.worth.get(i, 0.0) > 0.7 * math.log(1 + total)}
        named = {id_ for id_, ideas_ in fits.items() if ideas_ & names}
        named = named if any(fits[i] - q.names for i in named) else set()
        for r in rows:
            if named and r["id"] not in named and all(q.worth.get(i, 0.0) < rare for i in fits.get(r["id"], ())):
                continue
            s = scores.get(r["id"], 0.1) * (0.35 + 0.65 * min(1.0, strong.get(r["id"], 0.0) / weights) if weights else 1)
            if q.span and q.span.start <= r["ts"] < q.span.end:
                s *= 3 if q.span.sure else 1.5
            if q.place and r["place"] == q.place:
                s *= 2.5 if q.there else 1.5
            if r["kind"] in q.kinds:
                s *= 1.4
            s *= 1 + 0.2 * math.exp((r["ts"] - now) / (120 * 86400))  # when two fit alike, the later one is more likely to hold
            out.append((s, r))
        out.sort(key=lambda x: -x[0])
        if q.span and q.span.sure:  # "what did we say last week" isn't answered by what was said in May, unless there's nothing else
            inside = [x for x in out if q.span.start <= x[1]["ts"] < q.span.end]
            out = inside if inside and (q.span.near or inside[0][0] > 0.3 * out[0][0]) else out
        return self._pick(out, limit, champions, by_time=not scores)

    def _rows(self, q: Query, scores: dict[int, float], now: float, champions: list[int], fits: dict[int, set[int]]) -> list[sqlite3.Row]:
        # Asked about an earlier time, as the tests do, nothing later may turn up. Asked now, it may: a file counts as said from when it was imported, and most of it comes after that.
        until = now if abs(time.time() - now) > 60 else math.inf
        if scores:
            best = nlargest(300, scores, key=scores.__getitem__) + champions
            if q.span:  # those of that time must not be lost among the many
                then = {i for (i,) in self.db.execute(f"SELECT id FROM moments WHERE ts>=? AND ts<? {self._not}", (q.span.start, q.span.end))}
                best += nlargest(100, then & scores.keys(), key=scores.__getitem__)
                if q.span.near and not then & fits.keys():  # what was said on a certain day may be meant even if none of the words fit
                    best += sorted(then - scores.keys())[-200:]
            return self.db.execute("SELECT * FROM moments WHERE ts<=? AND id IN (SELECT value FROM json_each(?))", (until, json.dumps(best))).fetchall()
        if not (q.span or q.kinds or q.place):
            return []
        a, b = (q.span.start, q.span.end) if q.span else (0, until)
        return self.db.execute(f"SELECT * FROM moments WHERE ts>=? AND ts<? AND ts<=? AND (?='' OR place=?) AND (?='[]' OR kind IN (SELECT value FROM json_each(?))) {self._not} ORDER BY source<>'notes', ts DESC LIMIT 400",
                               (a, b, until, q.place, q.place, k := json.dumps(sorted(q.kinds)), k)).fetchall()

    def _pick(self, ranked: list[tuple[float, sqlite3.Row]], limit: int, champions: list[int], by_time: bool) -> list[Moment]:
        """The best ones, with room for the latest among the good ones and for the best on each word of the question, and not all from one recording."""
        if not ranked:
            return []
        top, taken, of = ranked[0][0], [], Counter()
        ranked = [x for i, x in enumerate(ranked) if i < 4 or x[0] >= top * WEAK]
        good = [x for x in ranked if x[0] >= top * 0.45]
        latest = sorted(good[:80], key=lambda x: -x[1]["ts"])[:max(1, limit // 4)] if not by_time else []
        extra = [x for x in ranked if x[1]["id"] in champions[:max(1, limit // 5)]] if len(ranked) > limit else []
        for s, r in [*ranked[:max(1, limit - len(latest) - len(extra))], *latest, *extra, *ranked]:
            key = (r["source"] != "history", r["ref"])
            if len(taken) >= limit:
                break
            if any(r["id"] == t[1]["id"] for t in taken) or key[0] and not by_time and of[key] >= max(3, limit // 3):
                continue
            of[key] += 1
            taken.append((s, r))
        out = []
        for s, r in taken:
            whole = {(m.source, m.n): m for m in self.shelf.moments("notes" if r["source"] == "notes" else r["source"], r["ref"], r["n"])}
            if m := whole.get((r["source"], r["n"])):
                m.id, m.score = r["id"], s
                out.append(m)
        return sorted(out, key=lambda m: -m.score)

    def languages(self) -> list[str]:
        """What is spoken here, the most used first, for a general model that thinks of other words."""
        rows = self.db.execute("SELECT lang, COUNT(*) FROM moments WHERE lang<>'' GROUP BY lang ORDER BY 2 DESC").fetchall()
        return [r[0] for r in rows if r[1] >= max(2, 0.002 * rows[0][1])]
