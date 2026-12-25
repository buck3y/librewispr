"""Names from the project open in a terminal, so that "fix engine dot py" comes out as engine.py.

When you dictate into a terminal, this looks at which folder its shell is in and lists the file names there and the functions and classes defined
in recently changed files. They only help with spelling for that one dictation. Nothing is stored, and file contents never leave this module."""
from __future__ import annotations

import os
import re
import subprocess
import time
from collections import Counter
from contextlib import suppress
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .learn import Sounds, alike, sound
from .system import MAC

_DEFINED = re.compile(r"^[ \t]*(?:export\s+|pub(?:\([a-z]+\))?\s+|public\s+|private\s+|static\s+|async\s+|default\s+)*"
                      r"(?:def|class|function|func|fn|struct|enum|trait|interface|type|const|component)\s+\*?([A-Za-z_][A-Za-z0-9_]{2,40})", re.M)
_CODE = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt", ".swift", ".c", ".h", ".cpp", ".cs", ".rb", ".php", ".qml", ".sh", ".lua", ".vue", ".svelte"}
_SHELLS = {"bash", "zsh", "fish", "nu", "sh", "dash", "pwsh", "elvish", "xonsh"}


def _processes() -> tuple[dict[int, list[int]], dict[int, tuple[int, int, int, int]]]:
    """Who started whom, and about each: its start time, its group, its terminal's foreground group, its terminal."""
    kids: dict[int, list[int]] = {}
    info: dict[int, tuple[int, int, int, int]] = {}
    for p in os.listdir("/proc") if os.path.isdir("/proc") else []:
        if p.isdigit():
            try:
                with open(f"/proc/{p}/stat") as f:
                    rest = f.read().rsplit(")", 1)[1].split()
            except OSError:
                continue
            kids.setdefault(int(rest[1]), []).append(int(p))
            info[int(p)] = (int(rest[19]), int(rest[2]), int(rest[5]), int(rest[4]))
    return kids, info


def runs_a_terminal(pid: int) -> bool:
    """Is there a terminal in this program's window, or could there be? Then something it started has one that isn't its own (Linux).
    Yes, if the program isn't known."""
    kids, info = _processes()
    if pid not in info:
        return True
    own, todo = info.get(pid, (0, 0, 0, 0))[3], list(kids.get(pid, []))
    while todo:
        here = todo.pop()
        todo += kids.get(here, [])
        if (tty := info.get(here, (0, 0, 0, 0))[3]) and tty != own:
            return True
    return False


def front(pid: int) -> int:
    """The newest foreground program under a terminal's process (Linux). 0 when there is none."""
    kids, info = _processes()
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


def _ps() -> tuple[dict[int, list[int]], dict[int, tuple[int, int, int, str]], dict[int, str]]:
    """The same as _processes on a Mac, with the names of the programs."""
    kids: dict[int, list[int]] = {}
    info, names = {}, {}
    for line in subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,pgid=,tpgid=,tty=,ucomm="], capture_output=True, text=True, timeout=2).stdout.splitlines():
        pid, parent, group, front_, tty, name = line.split(None, 5)
        kids.setdefault(int(parent), []).append(int(pid))
        info[int(pid)], names[int(pid)] = (0, int(group), int(front_), "" if tty.startswith("?") else tty), name.strip()
    return kids, info, names


def in_front(pid: int, server: str = "") -> list[dict[int, str]]:
    """What runs in the foreground under a terminal's process: the programs, by number, for each window or tab that could be the one in front. Not on Windows.
    `server`: a program of this name holds them instead, as in iTerm.

    One process can hold many of them. The system says when each was last typed in, but only to within eight seconds."""
    kids, info, *known = _ps() if MAC else _processes()
    names: dict[int, str] = known[0] if known else {}
    typed: dict[int | str, tuple[float, int]] = {}  # terminal -> when it was used, and its foreground group
    todo = [pid, *(p for p, n in names.items() if server and n.startswith(server))]
    while todo:
        here = todo.pop()
        todo += kids.get(here, [])
        _, group, front_, tty = info.get(here, (0, 0, -1, 0))
        if here != pid and tty and group == front_ and tty not in typed:
            with suppress(OSError):
                typed[tty] = os.stat(f"/dev/{tty}" if MAC else f"/dev/pts/{tty & 0xff | tty >> 12 & 0xfff00}").st_atime, group
    last = max((when for when, _ in typed.values()), default=0.0)
    return [{p: n for p, (_, group, _, on) in info.items() if on == tty and group == g and (n := name_of(p, names.get(p, "")))} for tty, (when, g) in typed.items() if last - when < 10]


def arguments(pid: int) -> list[str]:
    """What a program was started with, after its own name."""
    if MAC:
        return subprocess.run(["/bin/ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True, timeout=2).stdout.split()[1:]
    return Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", "replace").rstrip("\0").split("\0")[1:]


def name_of(pid: int, name: str = "") -> str:
    """What a program is called. For a script, that's the name of the script, not of what runs it."""
    try:
        name = name or Path(f"/proc/{pid}/comm").read_text().strip()
        if name in ("node", "bun", "deno", "python", "python3", "MainThread"):
            args = arguments(pid)
            return next((Path(a).name.removesuffix(".js") for a in args[:3] if a and not a.startswith("-")), name)
        return name
    except OSError:
        return ""


def folder_of(pid: int) -> Path | None:
    """The folder that the program in front of a terminal is in (Linux)."""
    try:
        return Path(os.readlink(f"/proc/{front(pid)}/cwd"))
    except OSError:
        return None


@dataclass
class Told:
    """A coding agent's session that said where it is, through `librewispr hook`."""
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


def of_session(remote: bool = False) -> Project | None:
    """The project of the session that was used last: for desktops that don't say which folder the window in front is in."""
    now = [t for t in _told.values() if time.time() - t.used() < 12 * 3600 and (t.names or not remote and (not t.terminal or os.path.exists(t.terminal)))]
    if not now:
        return None
    last = max(now, key=Told.used)
    return last.names or of_folder(last.folder)


def names(folder: str) -> dict:
    """What `fix` needs, for a LibreWispr on another computer. Names of files, functions and classes, never what is in them."""
    p = of_folder(Path(folder)) or Project()
    return {"files": p.files, "names": p.names, "folder": p.folder}


def _top(folder: Path) -> Path | None:
    """The folder that holds .git, if any."""
    return next((p for p in (folder, *folder.parents) if (p / ".git").exists()), None)


def _files(folder: Path) -> list[Path]:
    try:
        r = subprocess.run(["git", "-C", str(folder), "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--full-name", ":/"],
                           capture_output=True, text=True, timeout=1)
        top = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=1).stdout.strip()
        if r.returncode == 0 and top:
            return [Path(top, f) for f in r.stdout.split("\0") if f][:6000]
    except (OSError, subprocess.TimeoutExpired):
        pass
    if folder in (Path.home(), Path("/")):  # not a project
        return []
    try:
        return [p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")][:500]
    except OSError:
        return []


# How the ends of file names are said, or misheard.
_ENDS = {"py": "py|p y|pie|pi|pai", "js": "js|j s|jay ?ess", "ts": "ts|t s", "tsx": "tsx|t s x", "jsx": "jsx|j s x", "md": "md|m d", "rs": "rs|r s", "go": "go", "qml": "qml|q m l",
         "yml": "yml|y m l|yaml|iml|y ml|wml", "yaml": "yaml|yammel", "json": "json|jason|j son", "toml": "toml|tom l|tomal|tommel", "sh": "sh|s h", "css": "css|c s s", "html": "html|h t m l",
         "txt": "txt|t x t|text", "c": "c|see", "h": "h|aitch", "cpp": "cpp|c p p|c plus plus", "java": "java", "kt": "kt|k t", "rb": "rb|r b", "php": "php|p h p", "sql": "sql|s q l|sequel",
         "lock": "lock", "env": "env|e n v", "cfg": "cfg|c f g|config", "conf": "conf", "ini": "ini|i n i", "spec": "spec", "vue": "vue|view", "svelte": "svelte", "swift": "swift", "lua": "lua"}
_WORDS = {"go", "c", "h", "java", "lock", "spec", "swift"}  # endings that begin a sentence just as well: "Restart the server. Go ahead."
_CUE = r"function|method|class|variable|component|struct|type|interface|hook|module|test|constant"


def _letters(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _parts(name: str) -> list[str]:
    return re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).replace("_", " ").split()


# "The type is valid" and "add to cart" are ordinary, and "is_valid" and "addToCart" are in every other project. With these it takes more than a word like "type" before it.
_LITTLE = set("is are was were be has have had can could will would should does do did to in on at of for with from by as and or if it that this not".split())


@lru_cache(maxsize=200)
def _ending(end: str) -> tuple[re.Pattern, re.Pattern]:
    """What finds file names with this ending: its end alone, to be quick, and with up to four words before it. "engine dot pie", "engine.pi", "engine. py", but not "Check the notes. Text is small"."""
    real, heard = re.escape(end), _ENDS.get(end, re.escape(end))
    dot = rf"(?: dot (?:{heard})|\.(?:{real}|(?-i:{heard}))" + ("" if end in _WORDS else rf"|(?-i:\. {real})") + r")\b"
    return re.compile(dot, re.I), re.compile(rf"((?:[\w'-]+ ){{0,3}}[\w'-]+){dot}", re.I)


@dataclass
class Project:
    files: dict[str, dict[str, str]] = field(default_factory=dict)  # ending -> {letters of the stem: file name}
    folder: str = ""  # the top of the project
    names: dict[str, str] = field(default_factory=dict)  # letters of an identifier with several words -> the identifier
    _heard: dict[str, tuple[Sounds, dict[str, str]]] = field(default_factory=dict, repr=False, compare=False)  # ending -> how the files sound

    def fix(self, said: str) -> str:
        """Spoken file names and identifiers, written the way the project writes them. Strict, because everyday words are everywhere in code."""
        for end in self.files if "." in said or " dot " in said.lower() else ():
            there, whole = _ending(end)
            if there.search(said):
                said = whole.sub(lambda m: self._file(m, end), said)
        if self.names:
            said = re.sub(rf"\b({_CUE}) (called |named )?((?:[\w'-]+ ){{0,3}}[\w'-]+)", lambda m: self._after(m), said, flags=re.I)
            said = re.sub(rf"((?:[\w'-]+ ){{1,4}})({_CUE})\b", lambda m: self._before(m), said, flags=re.I)
            said = self._long(said)
        return said

    def sounds(self, end: str) -> tuple[Sounds, dict[str, str]]:
        """How the files with this ending sound: there may be thousands, so that's worked out once."""
        if end not in self._heard:
            heard: dict[str, str] = {}
            for k, name in sorted(self.files[end].items(), key=lambda f: f[1]):
                if len(k) > 3:
                    heard[sound(k)] = name
            self._heard[end] = Sounds(heard), heard
        return self._heard[end]

    def _file(self, m: re.Match, end: str) -> str:
        words = m[1].split(" ")
        for i in range(len(words)):  # the longest run of words that names a file
            if name := self.files[end].get(_letters("".join(words[i:]))):
                return " ".join([*words[:i], name])
        sounds, names = self.sounds(end)
        said = [sound(" ".join(words[i:])) for i in range(len(words))]
        best = max(((alike(snd, s), i, names[s]) for i, snd in enumerate(said) for s in sounds.like(snd, 0.9, 1 + len(snd) // 3)), default=(0, 0, ""))
        return " ".join([*words[:best[1]], best[2]]) if best[0] >= 0.9 else m[0]

    def _after(self, m: re.Match) -> str:
        words = m[3].split(" ")
        for n in range(len(words), 0, -1):  # one word is enough: only names made of several are listed, and models often join them
            if (name := self.names.get(_letters("".join(words[:n])))) and (m[2] or not _LITTLE & set(map(str.lower, words[:n]))):
                return m[0][:m.start(3) - m.start()] + " ".join([name, *words[n:]])
        return m[0]

    def _before(self, m: re.Match) -> str:
        words = m[1].split()
        for i in range(len(words)):
            if (name := self.names.get(_letters("".join(words[i:])))) and (not _LITTLE & set(map(str.lower, words[i:])) or i and words[i - 1].lower() in ("the", "a", "an", "my", "our", "your")):
                return " ".join([*words[:i], name, m[2]])
        return m[0]

    def _long(self, said: str) -> str:
        """Three words or more in a row that spell an identifier are no accident."""
        words = list(re.finditer(r"[\w']+", said))
        out, at, i = [], 0, 0
        while i < len(words):
            for n in (6, 5, 4, 3):
                if i + n <= len(words) and said[words[i].start():words[i + n - 1].end()].count(" ") == n - 1:
                    if (name := self.names.get(_letters("".join(w.group() for w in words[i:i + n])))) and not _LITTLE & {w.group().lower() for w in words[i:i + n]}:
                        out += [said[at:words[i].start()], name]
                        at, i = words[i + n - 1].end(), i + n - 1
                        break
            i += 1
        return "".join(out) + said[at:]


@lru_cache(maxsize=8)
def _read(folder: Path, _minute: int) -> Project:
    end, project = time.monotonic() + 0.8, Project()
    files = _files(folder)
    project.folder = str(_top(folder) or folder)
    counts: Counter = Counter(f.name for f in files)
    for f in sorted(files, key=lambda f: (counts[f.name], len(f.parts))):
        stem, dot, ending = f.name.rpartition(".")
        if dot and stem and ending.lower() in _ENDS and _letters(stem) and f.name.isprintable():  # a line break in a name would be typed as one
            project.files.setdefault(ending.lower(), {}).setdefault(_letters(stem), f.name)
    for ending in project.files:
        project.sounds(ending)
    changed = []
    for f in files:
        if f.suffix in _CODE:
            try:
                s = f.stat()
                if s.st_size < 400_000:
                    changed.append((s.st_mtime, f))
            except OSError:
                pass
    for _, f in sorted(changed, reverse=True)[:80]:
        if time.monotonic() > end:
            break
        try:
            found = _DEFINED.findall(f.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
        for n in found:
            if len(_parts(n)) > 1:
                project.names.setdefault(_letters(n), n)
    return project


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
        if program in ("tmux: client", "herdr", "zellij", "screen") and (found := of_session()):  # what they show runs elsewhere
            return found
        return _read(Path(os.readlink(f"/proc/{here}/cwd")), int(time.time() // 60))
    except Exception:  # only ever a bonus: it must never get in the way of a dictation
        return None
