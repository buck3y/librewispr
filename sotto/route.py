"""Which coding agents run in which terminal, and giving one of them something to do.

One small class for each terminal: agents() lists them, send() types a message into one and presses Enter. What an agent has on its screen is never read.
Programs are started without a shell, so what is said or named can't turn into a command."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import project
from .learn import alike, ordinary, sound
from .system import WINDOWS

KINDS = {"claude", "codex", "pi", "opencode", "gemini", "cursor-agent", "amp", "aider", "goose", "droid", "copilot", "agy", "kimi", "qwen", "grok"}


@dataclass(frozen=True)
class Agent:
    name: str             # what the user calls it
    kind: str             # which program it is
    folder: str
    pane: str             # where it runs, unique while the terminal does
    waiting: bool | None  # for an answer. None when the terminal can't tell
    via: str = ""

    @property
    def place(self) -> str:
        """To tell two with the same name apart: "Herdr w1:p2", "tmux default:%3"."""
        return f"{self.via} {self.pane.partition(':')[2].rpartition('/')[2]}"


def _run(name: str, *args: str, stdin: str | None = None) -> tuple[bool, str]:
    """(worked, what it printed). Apps started from a menu often don't have the user's own folders in their PATH."""
    extra = [str(Path.home() / d) for d in (".local/bin", ".cargo/bin", "bin")] + ["/usr/local/bin", "/opt/homebrew/bin"]
    exe = shutil.which(name, path=os.pathsep.join([os.environ.get("PATH", ""), *extra]))
    if not exe:
        return False, ""
    try:
        r = subprocess.run([exe, *args], input=stdin, stdin=subprocess.DEVNULL if stdin is None else None, capture_output=True, text=True, encoding="utf-8", timeout=5,
                           **({"creationflags": 0x08000000} if WINDOWS else {}))
        return r.returncode == 0, r.stdout if r.returncode == 0 else r.stderr
    except (OSError, subprocess.TimeoutExpired, UnicodeDecodeError):
        return False, ""


def kind_of(program: str) -> str:
    program = program.removesuffix(".exe")  # npm's Claude Code is called that on every system
    return "claude" if re.fullmatch(r"\d+\.\d+\.\d+", program) else program  # and otherwise its file is named after its version


def _name(label: str, kind: str, folder: str) -> str:
    """Terminals name a window after its program unless the user does. The project's folder says more than "claude"."""
    return label if label and kind_of(label) not in (kind, "bash", "zsh", "fish", "node") else Path(folder).name or kind


class Herdr:
    label = "Herdr"

    def agents(self) -> list[Agent]:
        ok, out = _run("herdr", "agent", "list")
        found = json.loads(out)["result"]["agents"] if ok else []
        return [Agent(_name(a.get("name") or "", a["agent"], a.get("cwd", "")), a["agent"], a.get("cwd", ""), "herdr:" + a["pane_id"],
                      {"blocked": True, "unknown": None}.get(a.get("agent_status", "unknown"), False), self.label) for a in found if a.get("agent")]

    def send(self, to: Agent, words: str) -> str:
        """Herdr itself refuses when the agent has a question open, and does all of it in one step."""
        ok, out = _run("herdr", "agent", "prompt", to.pane.removeprefix("herdr:"), " " * words.startswith("-") + words)  # a dash would make it an option
        return "" if ok else f"{to.name} is waiting for an answer" if "agent_blocked" in out else f"Couldn't reach {to.name}"

    def in_front(self, client: int) -> str:
        if project.arguments(client):  # with options it may show another computer, or another session
            return ""
        ok, out = _run("herdr", "agent", "list")
        return next((a["agent"] for a in json.loads(out)["result"]["agents"] if a.get("focused") and a.get("agent")), "") if ok else ""

    def mine(self) -> str:
        return "herdr:" + os.environ["HERDR_PANE_ID"] if os.environ.get("HERDR_PANE_ID") else ""


class Tmux:
    label = "tmux"
    _LIST = "#{socket_path}:#{pane_id}\t#{pane_current_command}\t#{window_name}\t#{pane_current_path}\t#{pane_tty}"

    @staticmethod
    def _program(shown: str, tty: str) -> str:
        """Some agents are scripts, and tmux only sees what runs them."""
        if shown not in ("node", "bun", "deno", "python", "python3"):
            return kind_of(shown)
        lines = [line.split() for line in _run("ps", "-o", "stat=,args=", "-t", tty.removeprefix("/dev/"))[1].splitlines()]
        words = [Path(w).name.removesuffix(".js") for line in lines if "+" in line[0] for w in line[1:4]]  # "+": in the foreground
        return next((w for w in words if w in KINDS), shown)

    def agents(self) -> list[Agent]:
        ok, out = _run("tmux", "list-panes", "-a", "-F", self._LIST)
        rows = [r.split("\t") for r in out.splitlines()] if ok else []
        return [Agent(_name(r[2], kind, r[3]), kind, r[3], "tmux:" + r[0], None, self.label) for r in rows if len(r) == 5 and (kind := self._program(r[1], r[4])) in KINDS]

    def send(self, to: Agent, words: str) -> str:
        """In steps, because tmux has no single one. It must still be the agent that is running there: a shell would carry the words out."""
        if not any(a.pane == to.pane and a.kind == to.kind for a in self.agents()):
            return f"{to.name} isn't running any more"
        pane = to.pane.rpartition(":")[2]
        _run("tmux", "if-shell", "-F", "-t", pane, "#{pane_in_mode}", f"send-keys -t {pane} -X cancel")  # someone is scrolling back
        ok = _run("tmux", "load-buffer", "-b", "sotto", "-", stdin=" ".join(words.split()))[0] and _run("tmux", "paste-buffer", "-d", "-p", "-b", "sotto", "-t", pane)[0]
        time.sleep(0.15)  # an Enter that comes right with a paste is taken as part of it
        return "" if ok and _run("tmux", "send-keys", "-t", pane, "Enter")[0] else f"Couldn't reach {to.name}"

    def in_front(self, client: int) -> str:
        """Of the usual server only."""
        ok, out = _run("tmux", "list-clients", "-F", "#{client_pid}\t#{pane_current_command}\t#{pane_tty}\t#{pane_in_mode}")
        rows = [r.split("\t") for r in out.splitlines()] if ok else []
        return next((kind for r in rows if len(r) == 4 and r[0] == str(client) and r[3] != "1" and (kind := self._program(r[1], r[2])) in KINDS), "")

    def mine(self) -> str:
        return f"tmux:{os.environ['TMUX'].split(',')[0]}:{os.environ['TMUX_PANE']}" if os.environ.get("TMUX") and os.environ.get("TMUX_PANE") else ""


TERMINALS = {"herdr": Herdr(), "tmux": Tmux()}


def in_front(program: str, client: int) -> str:
    """Which agent is shown by this program, running as this process. "" if there is none, or if it can't be known."""
    try:
        return TERMINALS[program].in_front(client)
    except (ValueError, KeyError, TypeError, OSError):
        return ""


def agents() -> list[Agent]:
    found = []
    for t in TERMINALS.values():
        try:
            found += t.agents()
        except (ValueError, KeyError, TypeError):  # a version that answers differently
            pass
    return found


def send(to: Agent, words: str) -> str:
    """"" when it was sent, otherwise why not."""
    return TERMINALS[to.pane.partition(":")[0]].send(to, words)


# --- "api, run the tests again" ------------------------------------------------------------------------------

_NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
_LEAD = {"hey", "okay", "ok", "and", "now", "so", "then", "also", "please", "yes", "no", "well", "actually", "right", "alright", "wait", "again", "first", "next", "um", "uh"}


def _plain(name: str) -> str:
    """"Docs Two", "docs-2" and "docs2" are the same name."""
    parts = re.findall(r"[^\W\d_]+|\d+", re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower())
    return "".join(_NUMBERS.get(p, p) for p in parts)


def same(said: str, name: str) -> bool:
    return bool(_plain(said)) and _plain(said) == _plain(name)


def _like(said: str, name: str) -> float:
    said, name = _plain(said), _plain(name)
    if said == name:
        return 1.0
    same_number = re.findall(r"\d+", said) == re.findall(r"\d+", name)
    return min(0.99, alike(sound(said), sound(name))) * (1 if same_number else 0.8) if sound(said) else 0.0  # "docs three" isn't "docs-2"


def closest(said: str, names: list[str]) -> int | None:
    """Which of these names was said, if that's clear."""
    scores = sorted(((_like(said, n), i) for i, n in enumerate(names)), reverse=True)
    return scores[0][1] if scores and scores[0][0] > 0.85 and (len(scores) == 1 or scores[1][0] < scores[0][0] - 0.12) else None


def find(said: str, running: list[Agent], last: str = "") -> tuple[list[Agent], str]:
    """Who is meant, and what they are to be told. More than one agent means: ask the user. `last` is the pane of the agent they spoke to before."""
    words = said.split()
    skip = 1 if len(words) > 1 and words[0].lower().strip(",.!") in _LEAD else 0
    called = next((n for n in (1, 2, 3) if len(words) >= skip + n and words[skip + n - 1][-1] in ",.:!?"), 0)  # someone is spoken to: "api, ..."
    if called and skip + called == len(words):  # but this is all that was said
        called = 0
    for n in (called,) if called else (3, 2, 1):
        name = " ".join(words[skip:skip + n])
        if exact := [a for a in running if name and _like(name, a.name) == 1]:
            rest = " ".join(words[skip + n:]) if called else said  # without a comma, "docs need an update" may be about the docs
            return exact, rest[:1].upper() + rest[1:]
    if called:
        name = " ".join(words[skip:skip + called])
        scores = sorted(((_like(name, a.name), a) for a in running), key=lambda s: -s[0])
        close = [a for like, a in scores if like > 0.75 and like > scores[0][0] - 0.12]
        if len(close) == 1 and scores[0][0] > 0.85:
            rest = " ".join(words[skip + called:])
            return close, rest[:1].upper() + rest[1:]
        if close or not all(w.lower().strip(",.:!?") in _LEAD or ordinary(w.strip(",.:!?")) for w in words[skip:skip + called]):
            return close if len(close) > 1 else running, said  # a name, but whose?
    known = [a for a in running if a.pane == last]
    return known or running, said


# --- for programs that an agent starts: which one is it? ----------------------------------------------------

def my_pane() -> str:
    return next((p for t in TERMINALS.values() if (p := t.mine())), "")


def my_name(folder: str) -> str:
    """The same name that agents() gives it, so that a card and "say who" agree."""
    pane = my_pane()
    if pane:
        try:
            for a in TERMINALS[pane.partition(":")[0]].agents():
                if a.pane == pane:
                    return a.name
        except (ValueError, KeyError, TypeError):
            pass
    return Path(folder).name or "An agent"
