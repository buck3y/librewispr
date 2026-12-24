"""Giving a coding agent something to do: who is meant, and typing the message into its terminal with an Enter after it.

Which agents run where is found out in sotto_cli/terminals.py. What an agent has on its screen is never read."""
from __future__ import annotations

import re
import time

from sotto_cli import terminals
from sotto_cli.terminals import Agent, agents

from .learn import alike, ordinary, sound

__all__ = ["Agent", "agents", "closest", "find", "same", "send"]


def _to_herdr(to: Agent, words: str) -> str:
    """Herdr itself refuses when the agent has a question open, and does all of it in one step."""
    ok, out = terminals.run("herdr", "agent", "prompt", to.pane.removeprefix("herdr:"), " " * words.startswith("-") + words)  # a dash would make it an option
    return "" if ok else f"{to.name} is waiting for an answer" if "agent_blocked" in out else f"Couldn't reach {to.name}"


def _to_tmux(to: Agent, words: str) -> str:
    """In steps, because tmux has no single one. It must still be the agent that is running there: a shell would carry the words out."""
    if not any(a.pane == to.pane and a.kind == to.kind for a in terminals.TERMINALS["tmux"].agents()):
        return f"{to.name} isn't running any more"
    pane = to.pane.rpartition(":")[2]
    terminals.run("tmux", "if-shell", "-F", "-t", pane, "#{pane_in_mode}", f"send-keys -t {pane} -X cancel")  # someone is scrolling back
    ok = terminals.run("tmux", "load-buffer", "-b", "sotto", "-", stdin=" ".join(words.split()))[0] and terminals.run("tmux", "paste-buffer", "-d", "-p", "-b", "sotto", "-t", pane)[0]
    time.sleep(0.15)  # an Enter that comes right with a paste is taken as part of it
    return "" if ok and terminals.run("tmux", "send-keys", "-t", pane, "Enter")[0] else f"Couldn't reach {to.name}"


def send(to: Agent, words: str) -> str:
    """"" when it was sent, otherwise why not."""
    return {"herdr": _to_herdr, "tmux": _to_tmux}[to.pane.partition(":")[0]](to, words)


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
