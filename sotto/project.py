"""Names from the project open in a terminal, so that "fix engine dot py" comes out as engine.py.

When you dictate into a terminal, this looks at which folder its shell is in. sotto_cli/project.py reads the names there: of the files, and of functions and
classes in those that changed lately. They only help with spelling for that one dictation, and nothing is stored."""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from sotto_cli import project as reader
from sotto_cli.project import letters as _letters

from .learn import alike, sound

_ELSEWHERE = ("tmux: client", "herdr", "zellij", "screen")  # what they show runs somewhere else


def front(pid: int) -> int:
    """The newest foreground program under a terminal's process (Linux). 0 when there is none."""
    if not os.path.isdir("/proc"):
        return 0
    kids: dict[int, list[int]] = {}
    info: dict[int, tuple[int, int, int, int]] = {}  # start time, its group, its terminal's foreground group, its terminal
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                with open(f"/proc/{p}/stat") as f:
                    rest = f.read().rsplit(")", 1)[1].split()
            except OSError:
                continue
            kids.setdefault(int(rest[1]), []).append(int(p))
            info[int(p)] = (int(rest[19]), int(rest[2]), int(rest[5]), int(rest[4]))
    best, todo = None, [pid]  # (when its terminal last had input, when it started, process)
    while todo:
        here = todo.pop()
        todo += kids.get(here, [])
        start, group, front, tty = info.get(here, (0, 0, -1, 0))
        if here != pid and tty and group == front:
            try:  # one process can hold many windows and tabs: the one typed in last is the one in front
                typed = os.stat(f"/dev/pts/{tty & 0xff | tty >> 12 & 0xfff00}").st_atime
            except OSError:
                typed = 0.0
            best = max(best or (0.0, 0, 0), (typed, start, here))
    return best[2] if best else 0


def folder_of(pid: int) -> Path | None:
    """The folder that the program in front of a terminal is in (Linux)."""
    try:
        return Path(os.readlink(f"/proc/{front(pid)}/cwd"))
    except OSError:
        return None


@dataclass
class Told:
    """A coding agent's session that said where it is, through `sotto hook`."""
    folder: Path
    terminal: str
    at: float
    names: "Project | None" = None  # of a session on another computer

    def used(self) -> float:
        """When something last happened there. Agents ask terminals to say when they come to the front, which counts as input too."""
        try:
            return max(self.at, os.stat(self.terminal).st_atime) if self.terminal else self.at
        except OSError:
            return self.at


_told: dict[str, Told] = {}


def tell(session: str, folder: str, terminal: str = "", names: dict | None = None, ended: bool = False) -> None:
    if ended or not folder:
        _told.pop(session, None)
        return
    there = Project(files={str(k): dict(v) for k, v in names["files"].items()}, names=dict(names["names"]), folder=str(names["folder"])) if names else None
    _told[session] = Told(Path(folder), terminal if terminal.startswith("/dev/") else "", time.time(), there)
    for old in sorted(_told, key=lambda s: _told[s].at)[:-50]:
        del _told[old]


def _now(t: Told, hours: float = 12) -> bool:
    return time.time() - t.used() < hours * 3600 and (not t.terminal or os.path.exists(t.terminal))


def live(hours: float = 2) -> bool:
    """Is a coding agent open that was used lately?"""
    return any(_now(t, hours) for t in _told.values())


def agent_in_front(pid: int, terminal: str = "") -> bool:
    """Is a connected agent in the terminal window with this process id, or the one in this very `terminal`? Then the mark is in view, and so is what it asks."""
    here = front(pid) if pid else 0
    if not here:  # this system doesn't tell. An agent that was used lately is a good guess, but no more than that
        return not terminal and live()
    try:
        if Path(f"/proc/{here}/comm").read_text().strip() in _ELSEWHERE:
            return not terminal and live()
        with open(f"/proc/{here}/stat") as f:
            tty = int(f.read().rsplit(")", 1)[1].split()[4])
    except (OSError, ValueError, IndexError):
        return False
    name = f"/dev/pts/{tty & 0xff | tty >> 12 & 0xfff00}"
    return name == terminal if terminal else any(t.terminal == name and _now(t) for t in _told.values())


def of_session(remote: bool = False) -> Project | None:
    """The project of the session that was used last: for desktops that don't say which folder the window in front is in."""
    now = [t for t in _told.values() if (t.names and time.time() - t.used() < 12 * 3600) or not remote and _now(t)]
    if not now:
        return None
    last = max(now, key=Told.used)
    return last.names or of_folder(last.folder)


# How the ends of file names are said, or misheard, where that isn't simply how they are written.
_ENDS = {"py": "py|p y|pie|pi|pai", "js": "js|j s|jay ?ess", "ts": "ts|t s", "tsx": "tsx|t s x", "jsx": "jsx|j s x", "md": "md|m d", "rs": "rs|r s", "qml": "qml|q m l",
         "yml": "yml|y m l|yaml|iml|y ml|wml", "yaml": "yaml|yammel", "json": "json|jason|j son", "toml": "toml|tom l|tomal|tommel", "sh": "sh|s h", "css": "css|c s s",
         "html": "html|h t m l", "txt": "txt|t x t|text", "c": "c|see", "h": "h|aitch", "cpp": "cpp|c p p|c plus plus", "kt": "kt|k t", "rb": "rb|r b", "php": "php|p h p",
         "sql": "sql|s q l|sequel", "env": "env|e n v", "cfg": "cfg|c f g|config", "ini": "ini|i n i", "vue": "vue|view"}
_CUE = r"function|method|class|variable|component|struct|type|interface|hook|module|test|constant"


@dataclass
class Project:
    files: dict[str, dict[str, str]] = field(default_factory=dict)  # ending -> {letters of the stem: file name}
    folder: str = ""  # the top of the project
    names: dict[str, str] = field(default_factory=dict)  # letters of an identifier with several words -> the identifier

    def fix(self, said: str) -> str:
        """Spoken file names and identifiers, written the way the project writes them. Strict, because everyday words are everywhere in code."""
        for end, stems in self.files.items():
            if "dot" not in said.lower() and "." not in said:
                break
            rx = re.compile(rf"((?:[\w'-]+ ){{0,3}}[\w'-]+)(?: dot |\. ?)(?:{_ENDS.get(end, re.escape(end))})\b", re.I)
            said = rx.sub(lambda m: self._file(m, stems), said)
        if self.names:
            said = re.sub(rf"\b({_CUE}) (?:called |named )?((?:[\w'-]+ ){{0,3}}[\w'-]+)", lambda m: self._after(m), said, flags=re.I)
            said = re.sub(rf"((?:[\w'-]+ ){{1,4}})({_CUE})\b", lambda m: self._before(m), said, flags=re.I)
            said = self._long(said)
        return said

    @staticmethod
    def _file(m: re.Match, stems: dict[str, str]) -> str:
        words = m[1].split(" ")
        for i in range(len(words)):  # the longest run of words that names a file
            if name := stems.get(_letters("".join(words[i:]))):
                return " ".join([*words[:i], name])
        last = [(alike(sound(" ".join(words[i:])), sound(k)), i, n) for i in range(len(words)) for k, n in stems.items() if len(k) > 3]
        best = max(last, default=(0, 0, ""))
        return " ".join([*words[:best[1]], best[2]]) if best[0] >= 0.9 else m[0]

    def _after(self, m: re.Match) -> str:
        words = m[2].split(" ")
        for n in range(len(words), 0, -1):  # one word is enough: only names made of several are listed, and models often join them
            if name := self.names.get(_letters("".join(words[:n]))):
                return m[0][:m.start(2) - m.start()] + " ".join([name, *words[n:]])
        return m[0]

    def _before(self, m: re.Match) -> str:
        words = m[1].split()
        for i in range(len(words)):
            if name := self.names.get(_letters("".join(words[i:]))):
                return " ".join([*words[:i], name, m[2]])
        return m[0]

    def _long(self, said: str) -> str:
        """Three words or more in a row that spell an identifier are no accident."""
        words = list(re.finditer(r"[\w']+", said))
        out, at, i = [], 0, 0
        while i < len(words):
            for n in (6, 5, 4, 3):
                if i + n <= len(words) and said[words[i].start():words[i + n - 1].end()].count(" ") == n - 1:
                    if name := self.names.get(_letters("".join(w.group() for w in words[i:i + n]))):
                        out += [said[at:words[i].start()], name]
                        at, i = words[i + n - 1].end(), i + n - 1
                        break
            i += 1
        return "".join(out) + said[at:]


@lru_cache(maxsize=8)
def _read(folder: Path, _minute: int) -> Project:
    return Project(**reader.read(folder))


def of_folder(folder: Path) -> Project | None:
    try:
        return _read(Path(folder), int(time.time() // 60))
    except Exception:
        return None


def of_terminal(pid: int, told: bool = False) -> Project | None:
    """The project open in the terminal with this process id. `told`: agents may say it instead, where the process doesn't."""
    try:
        here = front(pid) if pid else 0
        if not here:
            return of_session() if told else None
        program = Path(f"/proc/{here}/comm").read_text().strip()
        if program in ("ssh", "mosh-client", "et"):
            return of_session(remote=True)
        if program in _ELSEWHERE and (found := of_session()):
            return found
        return _read(Path(os.readlink(f"/proc/{here}/cwd")), int(time.time() // 60))
    except Exception:  # only ever a bonus: it must never get in the way of a dictation
        return None
