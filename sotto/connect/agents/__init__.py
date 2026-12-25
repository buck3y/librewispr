"""The coding agents that LibreWispr can plug into. Each has a small file here that says what goes where; everything else (asking, backing up, writing,
checking, putting back) is in sotto/connect. docs/connect.md explains how to add one."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from .. import edit
from ...presence import FILE as STATE
from ...presence import MARK
from ...system import WINDOWS



@dataclass
class Me:
    """How agents reach this copy of LibreWispr."""
    launcher: Path     # starts LibreWispr, wherever it is installed
    icon: Path | None  # prints the mark for a status line; not on Windows

    def shell(self, *args: str) -> str:
        """As one line for a shell."""
        return subprocess.list2cmdline([str(self.launcher), *args]) if WINDOWS else shlex.join([str(self.launcher), *args])


@dataclass
class Change:
    """One file. Either LibreWispr's own, with its whole `text`, or the user's, where `take` removes what LibreWispr once put in and `put` adds it."""
    path: Path
    says: str  # what it is for, in a few words
    text: str | None = None
    take: Callable[[str], str] | None = None
    put: Callable[[str], str] | None = None  # None: nothing belongs in there any more
    but: tuple[str, ...] = ()  # the part of the user's own settings that is meant to change

    def read(self, text: str) -> dict:
        return edit.toml(text) if self.path.suffix == ".toml" else edit.parse(text).value


class Agent:
    key = name = program = ""
    oldest: tuple[int, ...] = (0,)  # the first version this works with
    gives: tuple[str, ...] = ()     # tools, names, recap, icon
    look = ""      # where the mark shows
    look_needs_a_shell = False  # its status line runs a command, which LibreWispr only has for Linux and macOS
    after = ""     # what is left for the user to do
    proof: tuple[str, ...] = ()  # a command of the agent's own that lists LibreWispr, on a line that starts with
    listed = "sotto"
    litter: tuple[str, ...] = ()  # empty folders that the agent itself makes for LibreWispr

    def home(self) -> Path:
        """Its settings folder."""
        raise NotImplementedError

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        raise NotImplementedError

    def hint(self, home: Path) -> str:
        """Something the user should know about their own settings."""
        return ""


def which(program: str) -> str | None:
    places = [os.environ.get("PATH", ""), *(str(Path.home() / p) for p in (".local/bin", f".{program}/bin", "bin", ".npm-global/bin", ".bun/bin")), "/opt/homebrew/bin", "/usr/local/bin"]
    return shutil.which(program, path=os.pathsep.join(places))


def version_of(program: str) -> tuple[int, ...]:
    try:
        r = subprocess.run([which(program) or program, "--version"], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return ()
    m = re.search(r"\d+(?:\.\d+)+", r.stdout + r.stderr)
    return tuple(int(n) for n in m[0].split(".")) if m else ()


# --- pieces that several agents share --------------------------------------------------------------------------

def template(name: str, **more: str) -> str:
    text = (files("sotto.connect") / "files" / name).read_text(encoding="utf-8")
    for k, v in {"MARK": MARK, "STATE": STATE.as_posix(), **more}.items():
        text = text.replace(f"@{k}@", v)
    return text


def renamed(text: str) -> str:
    """Entries from when this was called Sotto carry its old remark. They are ours all the same."""
    return text.replace("  # sotto connect", "  # librewispr connect")


def js(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def pretty(value: object) -> str:
    return edit.written(value, "  ") + "\n"


def ours(value: object) -> bool:
    """Is this entry one of LibreWispr's hooks?"""
    return bool(re.search(r"sotto(?:-cli)?(?:\.exe)?\W{1,6}(?:args\W+)?hook\b", json.dumps(value)))


def skill(me: Me, name: str = "recap") -> str:
    return template("recap.md", NAME=name, RECAP=me.shell("recap"))


def server(me: Me) -> dict:
    return {"command": str(me.launcher), "args": ["mcp"]}


def member(path: Path, says: str, where: tuple[str, ...], value: object) -> Change:
    """One entry in a JSON file of the user's."""
    return Change(path, says, take=lambda t: edit.remove(t, where), put=lambda t: edit.put(t, where, value))


def status_line(path: Path, me: Me, fresh: dict, wanted: bool = True, says: str = "") -> Change:
    """The mark in a status line that runs a command. One that the user already has goes on running, and the mark comes after it."""
    where = ("statusLine",)

    def take(text: str) -> str:
        line = edit.get(text, where)
        words = _words(line.get("command")) if isinstance(line, dict) else []
        if len(words) < 2 or not words[1].endswith("sotto-icon"):
            return text
        return edit.replace(text, (*where, "command"), words[2]) if len(words) > 2 else edit.remove(text, where)

    def put(text: str) -> str:
        line = edit.get(text, where)
        if line is None:
            return edit.put(text, where, {"type": "command", "command": shlex.join(["sh", str(me.icon)]), **fresh})
        if not isinstance(line, dict) or not isinstance(line.get("command"), str):
            raise edit.Unreadable("its status line isn't a command")
        return edit.replace(text, (*where, "command"), shlex.join(["sh", str(me.icon), line["command"]]))
    return Change(path, says or "the mark in the status line, after your own if you have one", take=take, put=put if wanted and me.icon else None, but=where)


def _words(command: object) -> list[str]:
    try:
        return shlex.split(command) if isinstance(command, str) else []
    except ValueError:
        return []


from .claude import Claude  # noqa: E402
from .codex import Codex  # noqa: E402
from .antigravity import Antigravity  # noqa: E402
from .opencode import OpenCode  # noqa: E402
from .pi import Pi  # noqa: E402
from .gemini import Gemini  # noqa: E402
from .grok import Grok  # noqa: E402
from .copilot import Copilot  # noqa: E402

ALL: list[Agent] = [Claude(), Codex(), Antigravity(), OpenCode(), Pi(), Gemini(), Grok(), Copilot()]
