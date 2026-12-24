"""Which coding agents run in which terminal, and giving one of them something to do.

One small class for each terminal: agents() lists them, send() types a message into one and presses Enter. What an agent has on its screen is never read.
Programs are started without a shell, so what is said or named can't turn into a command."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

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


def _name(label: str, kind: str, folder: str) -> str:
    """Terminals name a window after its program unless the user does. The project's folder says more than "claude"."""
    return label if label and label not in (kind, "bash", "zsh", "fish", "node") else Path(folder).name or kind


class Herdr:
    label = "Herdr"

    def agents(self) -> list[Agent]:
        ok, out = _run("herdr", "agent", "list")
        found = json.loads(out)["result"]["agents"] if ok else []
        return [Agent(_name(a.get("name") or "", a["agent"], a.get("cwd", "")), a["agent"], a.get("cwd", ""), "herdr:" + a["pane_id"],
                      {"blocked": True, "unknown": None}.get(a.get("agent_status", "unknown"), False), self.label) for a in found if a.get("agent")]

    def send(self, to: Agent, words: str) -> str:
        """Herdr itself refuses when the agent has a question open, and does all of it in one step."""
        ok, out = _run("herdr", "agent", "prompt", to.pane.removeprefix("herdr:"), "--", words)
        return "" if ok else f"{to.name} is waiting for an answer" if "agent_blocked" in out else f"Couldn't reach {to.name}"

    def mine(self) -> str:
        return "herdr:" + os.environ["HERDR_PANE_ID"] if os.environ.get("HERDR_PANE_ID") else ""


class Tmux:
    label = "tmux"
    _LIST = "#{socket_path}:#{pane_id}\t#{pane_current_command}\t#{window_name}\t#{pane_current_path}"

    def agents(self) -> list[Agent]:
        ok, out = _run("tmux", "list-panes", "-a", "-F", self._LIST)
        rows = [r.split("\t") for r in out.splitlines()] if ok else []
        return [Agent(_name(r[2], r[1], r[3]), r[1], r[3], "tmux:" + r[0], None, self.label) for r in rows if len(r) == 4 and r[1] in KINDS]

    def send(self, to: Agent, words: str) -> str:
        """In steps, because tmux has no single one. It must still be the agent that is running there: a shell would carry the words out."""
        if not any(a.pane == to.pane and a.kind == to.kind for a in self.agents()):
            return f"{to.name} isn't running any more"
        pane = to.pane.rpartition(":")[2]
        _run("tmux", "if-shell", "-F", "-t", pane, "#{pane_in_mode}", f"send-keys -t {pane} -X cancel")  # someone is scrolling back
        ok = _run("tmux", "load-buffer", "-b", "sotto", "-", stdin=" ".join(words.split()))[0] and _run("tmux", "paste-buffer", "-d", "-p", "-b", "sotto", "-t", pane)[0]
        time.sleep(0.15)  # an Enter that comes right with a paste is taken as part of it
        return "" if ok and _run("tmux", "send-keys", "-t", pane, "Enter")[0] else f"Couldn't reach {to.name}"

    def mine(self) -> str:
        return f"tmux:{os.environ['TMUX'].split(',')[0]}:{os.environ['TMUX_PANE']}" if os.environ.get("TMUX") and os.environ.get("TMUX_PANE") else ""


TERMINALS = {"herdr": Herdr(), "tmux": Tmux()}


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
