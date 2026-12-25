"""Grok Build, the terminal agent that Cursor's documentation now describes: a hook file and a skill of LibreWispr's own, and two entries in config.toml.
A plugin folder would do as well, but those start out disabled.

https://docs.grok.com/build/features/hooks, /mcp-servers, /skills-plugins-marketplaces and /status-line"""
from __future__ import annotations

import os
import shlex
from pathlib import Path

from .. import edit
from . import Agent, Change, Me, js, pretty, renamed, skill

HEAD = "[ui.status_line]  # librewispr connect"


class Grok(Agent):
    key, name, program = "grok", "Grok Build", "grok"
    oldest = (0, 1)
    gives = ("tools", "names", "recap", "icon")
    look = "in a line above the shortcuts"
    look_needs_a_shell = True
    after = "Restart it to pick this up. Type /sotto-recap to go on where you left off."
    proof = ("mcp", "list")
    listed = "sotto:"

    def home(self) -> Path:
        return Path(os.environ.get("GROK_HOME") or Path.home() / ".grok")

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        run = {"type": "command", "command": me.shell("hook", self.key), "timeout": 5}
        return [
            Change(home / "config.toml", "its tools, and the mark in the status line, after your own script if you have one", take=self._take, put=lambda t: self._put(t, me), but=("ui", "status_line")),
            Change(home / "hooks/sotto.json", "tells LibreWispr which project a session is in", pretty({"hooks": {
                event: [{"hooks": [run]}] for event in ("SessionStart", "Notification", "Stop", "SessionEnd")}})),
            Change(home / "skills/sotto-recap/SKILL.md", "/sotto-recap", skill(me, "sotto-recap"))]

    @staticmethod
    def _take(text: str) -> str:
        text = edit.drop(renamed(text), lambda name, part: name[:2] == ("mcp_servers", "sotto") or name == ("ui", "status_line") and part.split("\n")[0].strip() == HEAD)
        words = _command(text)
        if len(words) > 2 and words[1].endswith("sotto-icon"):
            text = text.replace(js(shlex.join(words)), js(words[2]), 1)
        return text

    @staticmethod
    def _put(text: str, me: Me) -> str:
        text = edit.append(text, f'[mcp_servers.sotto]  # librewispr connect\ncommand = {js(str(me.launcher))}\nargs = ["mcp"]')
        line = edit.toml(text).get("ui", {}).get("status_line")
        if not me.icon:
            return text
        if line is None:
            return edit.append(text, f'{HEAD}\ntype = "command"\ncommand = {js(shlex.join(["sh", str(me.icon)]))}\nrefresh_interval = 1')
        old = line.get("command") if isinstance(line, dict) and line.get("type") == "command" else None
        for quoted in (js(old), f"'{old}'") if isinstance(old, str) else ():
            if text.count(quoted) == 1:
                return text.replace(quoted, js(shlex.join(["sh", str(me.icon), old])))
        return text  # built-in items, or switched off: those can't be combined with a script, so they stay


def _command(text: str) -> list[str]:
    line = edit.toml(text).get("ui", {}).get("status_line", {})
    try:
        return shlex.split(line.get("command", "")) if isinstance(line, dict) else []
    except (ValueError, AttributeError):
        return []
