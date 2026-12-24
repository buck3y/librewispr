"""What is in the folder, piece by piece. Each unit is one file, or a few that belong together, and knows two things: what the files say, and what the index says.

A unit's content is {key: value}: words, snippets by what is said, settings by name. mirror.py compares the two, and calls `take` for what somebody changed by hand,
or `write` for what was changed in Sotto."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from ..config import DEFAULTS
from ..store import Store
from . import settings, snippets, swap, words
from .words import Mistake, Word

Files = dict[Path, bytes | None]
CONFLICT = re.compile(r"\.sync-conflict-[^.]*|\s*\([^()]*conflicted copy[^()]*\)")  # Syncthing; Dropbox and Nextcloud
SKIP = (".", "~", "#")  # what editors and sync tools put beside a file while they work on it


def digest(value: object) -> str:
    return hashlib.blake2b(json.dumps(value, ensure_ascii=False, sort_keys=True).encode(errors="surrogatepass"), digest_size=8).hexdigest()


def points(unit: str, table: str, change: str = "") -> list[str]:
    """Has the database note that a unit isn't in its files yet, in the same step as the change itself."""
    return [f"CREATE TRIGGER IF NOT EXISTS shelf_{Path(unit).stem}_{table}_{what.lower()} AFTER {what}{f' OF {change}' if change and what == 'UPDATE' else ''} ON {table} BEGIN UPDATE shelf SET dirty=dirty+1 WHERE name='{unit}'; END"
            for what in ("INSERT", "UPDATE", "DELETE")]


def pages(folder: Path) -> list[Path]:
    """The Markdown files in a folder, without what editors leave lying about."""
    try:
        return sorted(f for f in folder.iterdir() if f.suffix.lower() == ".md" and not f.name.startswith(SKIP) and not f.name.endswith("~") and not CONFLICT.search(f.name))
    except (FileNotFoundError, NotADirectoryError):
        return []


def spares(folder: Path, name: str = "") -> list[Path]:
    try:
        return sorted(f for f in folder.iterdir() if CONFLICT.search(f.name) and f.name.startswith(name) and not f.name.startswith(SKIP))
    except (FileNotFoundError, NotADirectoryError):
        return []


class Unit:
    name = ""
    kind = ""            # what the user would call these
    many = False         # so many separate things that all of them vanishing at once is rather an accident
    quiet = False        # it changes with every dictation, so it isn't written each time
    triggers: list[str] = []

    def __init__(self, home: Path, store: Store):
        self.home, self.store = home, store
        self.base: dict[str, str] = {}  # what was last agreed on, see mirror.py

    def paths(self) -> list[Path]:
        return [self.home / self.name]

    def place(self) -> bool:
        """Before writing. True if the files have moved."""
        return False

    def files(self) -> Files:
        return {p: swap.read(p) for p in self.paths()}

    def parse(self, files: Files) -> dict:
        raise NotImplementedError

    def mine(self) -> dict:
        raise NotImplementedError

    def overlooked(self, mine: dict, theirs: dict) -> list[str]:
        """What is missing from the file, but wasn't deleted by anybody."""
        return []

    def take(self, changes: dict, clashes: dict) -> None:
        """Changes by hand: key -> value, or None if it's gone. clashes: what the index had for those that were changed there as well."""
        raise NotImplementedError

    def write(self, want: dict, had: Files) -> Files:
        """What the files should be: None is a file that goes."""
        raise NotImplementedError

    def spares(self) -> list[Path]:
        """Other versions of these files, which a sync tool has left beside them."""
        return spares(self.home, Path(self.name).stem)

    def adopt(self, path: Path, data: bytes) -> str:
        """The same file was changed on two computers, and a sync tool has kept the other version here. Returns what to tell the user, if it can't be put together."""
        return f"{path.name} is another version of it, from another computer. What you need from that one, copy it over by hand"


class Words(Unit):
    name, kind, many = "words.txt", "words", True
    triggers = points("words.txt", "dictionary", "word, sounds, source")

    def parse(self, files: Files) -> dict:
        data = files[self.home / self.name]
        if data is None:  # it's written again. To delete every word, delete the lines
            return self.mine()
        if not data.strip():
            raise Mistake(1, "it's empty, so your words have been left as they are. Remove the file, and Sotto writes it again")
        known = {w["word"]: w["source"] for w in self.store.words()}
        return {w.word: [w.sounds, w.source if w.named or w.word not in known else known[w.word]] for w in words.parse(data)}

    def mine(self) -> dict:
        return {w["word"]: [", ".join(s.strip() for s in w["sounds"].split(",") if s.strip()), w["source"]] for w in self.store.words()}

    def take(self, changes: dict, clashes: dict) -> None:
        ids = {w["word"]: w["id"] for w in self.store.words()}
        for word, value in changes.items():
            if value is None:
                self.store.delete_word(ids[word])
            else:
                sounds, source = value
                if word in clashes:
                    sounds = ", ".join(dict.fromkeys(filter(None, f"{sounds}, {clashes[word][0]}".split(", "))))
                self.store.put_word(word, sounds, source)

    def adopt(self, path: Path, data: bytes) -> str:
        mine = self.mine()
        for w in words.parse(data):
            have = mine.get(w.word, ["", w.source])
            self.store.put_word(w.word, ", ".join(dict.fromkeys(filter(None, f"{have[0]}, {w.sounds}".split(", ")))), have[1])
        return ""

    def write(self, want: dict, had: Files) -> Files:
        path = self.home / self.name
        return {path: words.render([Word(k, *v) for k, v in want.items()], had[path])}


class Snippets(Unit):
    name, kind, many = "snippets", "snippets", True
    triggers = points("snippets", "snippets")

    def paths(self) -> list[Path]:
        return pages(self.home / self.name)

    def _read(self, files: Files) -> dict[str, tuple[Path, str]]:
        out: dict[str, tuple[Path, str]] = {}
        for path, data in files.items():
            if data is None:
                continue
            try:
                trigger, text = snippets.parse(path.stem, data)
            except Mistake as e:
                raise Mistake(e.line, e.what, path) from None
            if trigger in out and out[trigger][1] != text:
                raise Mistake(1, f"this is for \"{trigger}\", and so is {out[trigger][0].name}", path)
            out.setdefault(trigger, (path, text))
        return out

    def parse(self, files: Files) -> dict:
        return {k: text for k, (_, text) in self._read(files).items()}

    def mine(self) -> dict:
        return {s["trigger"]: s["text"].replace("\r\n", "\n").replace("\r", "\n") for s in self.store.snippets()}

    def take(self, changes: dict, clashes: dict) -> None:
        ids = {s["trigger"]: s["id"] for s in self.store.snippets()}
        for trigger, text in changes.items():
            if text is None:
                self.store.delete_snippet(ids[trigger])
                continue
            if trigger in clashes:
                n = 2
                while f"{trigger} ({n})" in ids:
                    n += 1
                self.store.add_snippet(f"{trigger} ({n})", clashes[trigger])
            self.store.add_snippet(trigger, text)

    def spares(self) -> list[Path]:
        return spares(self.home / self.name)

    def adopt(self, path: Path, data: bytes) -> str:
        trigger, text = snippets.parse(CONFLICT.sub("", path.stem), data)
        if (now := self.mine().get(trigger)) != text:
            self.take({trigger: now or text}, {trigger: text} if now else {})
        return ""

    def write(self, want: dict, had: Files) -> Files:
        there = self._read(had)
        out: Files = {path: None for trigger, (path, _) in there.items() if trigger not in want}
        taken = {p.name.casefold() for p in had if p not in out}
        for trigger, text in want.items():
            if trigger in there:
                path, now = there[trigger]
                if now != text:
                    out[path] = snippets.render(unicodedata.normalize("NFC", path.stem), trigger, text)
                continue
            stem, n = snippets.file_name(trigger), 2
            while f"{stem}.md".casefold() in taken:
                stem, n = f"{snippets.file_name(trigger)} ({n})", n + 1
            taken.add(f"{stem}.md".casefold())
            out[self.home / self.name / f"{stem}.md"] = snippets.render(stem, trigger, text)
        return out


class Settings(Unit):
    """`put` changes them, on the thread that they belong to."""
    name, kind = "config.toml", "settings"

    def __init__(self, home: Path, store: Store, config, put):
        super().__init__(home, store)
        self.config, self.put = config, put

    def paths(self) -> list[Path]:
        return [self.home / self.name, *(self.home / "styles" / f"{k}.md" for k in (*DEFAULTS["styles"], "notes"))]

    def parse(self, files: Files) -> dict:
        data = files[self.home / self.name]
        out = settings.parse(data) if data is not None else settings.flat(self.config.data)
        for path, data in files.items():
            if path.suffix == ".md":
                try:
                    wish = "\n".join(words.lines(data or b"")).strip()
                except Mistake as e:
                    raise Mistake(e.line, e.what, path) from None
                if wish:
                    out[f"wish.{path.stem}"] = wish
        return out

    def spares(self) -> list[Path]:
        return [*super().spares(), *spares(self.home / "styles")]

    def mine(self) -> dict:
        wishes = {**self.config["style_notes"], "notes": self.config["notes_style"]}
        return settings.flat(self.config.data) | {f"wish.{k}": v.replace("\r\n", "\n").strip() for k, v in wishes.items() if v.strip() and k in (*DEFAULTS["styles"], "notes")}

    def take(self, changes: dict, clashes: dict) -> None:
        put: dict = {}
        for key, value in changes.items():
            table, _, name = key.rpartition(".")
            if table == "wish" and name == "notes":
                put["notes_style"] = value or ""
            elif table == "wish":
                put["style_notes"] = {**put.get("style_notes", self.config["style_notes"]), name: value or ""}
            elif table and value is not None:
                put[table] = {**put.get(table, self.config[table]), name: value}
            elif value is not None:
                put[name] = value
        if put:
            self.put(put)

    def write(self, want: dict, had: Files) -> Files:
        path = self.home / self.name
        out: Files = {path: settings.render({k: v for k, v in want.items() if not k.startswith("wish.")}, had[path])}
        for p, data in had.items():
            if p.suffix == ".md":
                wish = want.get(f"wish.{p.stem}")
                if wish != ("\n".join(words.lines(data or b"")).strip() or None):
                    out[p] = f"{wish}\n".encode() if wish else None
        return out


def learned(home: Path) -> list[dict]:
    """What all the computers that use this folder have picked up."""
    out = []
    for path in sorted((home / ".kept").glob("learned-*.json")):
        try:
            got = json.loads(path.read_bytes())
            out += [got] if isinstance(got, dict) else []
        except (OSError, ValueError):
            pass
    return out


class Learned(Unit):
    """What Sotto has picked up: how often a word is used and next to which others, what was misheard, and the totals for each day. It's only read when the index is made
    again. Each computer has its own, so that two of them that share the folder don't get in each other's way."""
    kind = "what it learned"
    quiet = True
    triggers = [t for table, change in (("dictionary", "uses, near"), ("confusions", ""), ("seen", ""), ("ignored", ""), ("daily", "")) for t in points("learned", table, change)]
    name = "learned"

    def __init__(self, home: Path, store: Store, me: str):
        super().__init__(home, store)
        self.me = me

    @property
    def path(self) -> Path:
        return self.home / ".kept" / f"learned-{self.me}.json"

    def paths(self) -> list[Path]:
        return [self.path]

    def spares(self) -> list[Path]:
        return []

    def parse(self, files: Files) -> dict:
        return {}

    def mine(self) -> dict:
        return {"all": self.store.learned()}

    def write(self, want: dict, had: Files) -> Files:
        return {self.path: (json.dumps(want["all"], ensure_ascii=False, indent=0, separators=(",", ":")) + "\n").encode()}
