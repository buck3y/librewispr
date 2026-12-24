"""Grok Build, the terminal agent that Cursor's CLI became: one plugin folder of Sotto's own, and the mark in its status line.

https://docs.grok.com/build/features/skills-plugins-marketplaces and https://docs.grok.com/build/features/status-line"""
from __future__ import annotations

import os
import shlex
from pathlib import Path

from ... import __version__
from .. import edit
from . import HOME, Agent, Change, Me, js, pretty, server, skill

HEAD = "[ui.status_line]  # sotto connect"


class Grok(Agent):
    key, name, program = "grok", "Grok Build", "grok"
    oldest = (0, 1)
    gives = ("tools", "names", "recap", "icon")
    look = "in a line above the shortcuts"
    look_needs_a_shell = True
    after = "Restart it to pick this up. Type /sotto-recap to go on where you left off."

    def home(self) -> Path:
        return Path(os.environ.get("GROK_HOME") or HOME / ".grok")

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        own = home / "plugins/sotto"
        run = {"type": "command", "command": me.shell("hook", self.key), "timeout": 5}
        return [
            Change(own / ".claude-plugin/plugin.json", "Sotto as a plugin", pretty({"name": "sotto", "version": __version__, "description": "Talk instead of typing. Written by `sotto connect`, taken away by `sotto disconnect`."})),
            Change(own / ".mcp.json", "its tools", pretty({"mcpServers": {"sotto": server(me)}})),
            Change(own / "hooks/hooks.json", "tells Sotto which project a session is in", pretty({"hooks": {
                event: [{"hooks": [run]}] for event in ("SessionStart", "Notification", "Stop", "SessionEnd")}})),
            Change(own / "skills/sotto-recap/SKILL.md", "/sotto-recap", skill(me, "sotto-recap")),
            Change(home / "config.toml", "the mark in the status line, after your own script if you have one", take=self._take, put=(lambda t: self._put(t, me)) if me.icon else None, but=("ui", "status_line"))]

    @staticmethod
    def _take(text: str) -> str:
        text = edit.drop(text, lambda name, part: name == ("ui", "status_line") and part.split("\n")[0].strip() == HEAD)
        words = _command(text)
        if len(words) > 2 and words[1].endswith("sotto-icon"):
            text = text.replace(js(shlex.join(words)), js(words[2]), 1)
        return text

    @staticmethod
    def _put(text: str, me: Me) -> str:
        line = edit.toml(text).get("ui", {}).get("status_line")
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
