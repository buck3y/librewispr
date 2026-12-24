"""GitHub Copilot CLI: an entry in mcp-config.json, a hook file and a skill of LibreWispr's own, and the mark in the status line setting.

https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference"""
from __future__ import annotations

import os
from pathlib import Path

from . import Agent, Change, Me, member, pretty, server, skill, status_line


class Copilot(Agent):
    key, name, program = "copilot", "GitHub Copilot CLI", "copilot"
    oldest = (1, 0)
    gives = ("tools", "names", "recap", "icon")
    look = "in the status line, after your own if you have one"
    look_needs_a_shell = True
    after = "Restart it to pick this up. Type /sotto-recap to go on where you left off."
    proof = ("mcp", "list")
    listed = "sotto (local)"

    def home(self) -> Path:
        return Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        line = me.shell("hook", self.key)
        run = {"type": "command", "bash": line, "powershell": f"& {line}", "timeoutSec": 5}
        return [
            member(home / "mcp-config.json", "its tools", ("mcpServers", "sotto"), {"type": "local", **server(me), "tools": ["*"], "timeout": 600_000}),
            Change(home / "hooks/sotto.json", "tells LibreWispr which project a session is in", pretty({"version": 1, "hooks": {event: [run] for event in ("SessionStart", "Notification", "Stop", "SessionEnd")}})),
            Change(home / "skills/sotto-recap/SKILL.md", "/sotto-recap", skill(me, "sotto-recap")),
            status_line(home / "settings.json", me, {"refreshInterval": 1})]
