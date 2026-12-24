"""Gemini CLI, which Google now keeps for companies: entries in ~/.gemini/settings.json and a command of LibreWispr's own. An extension folder would need
no change to the settings, but it only loads one that its own installer put there. Its footer shows items from a fixed list, so there is no place for the mark.

https://geminicli.com/docs/reference/configuration, /docs/hooks/reference and /docs/cli/custom-commands"""
from __future__ import annotations

import os
from pathlib import Path

from .. import edit
from . import Agent, Change, Me, ours, server

EVENTS = ("SessionStart", "Notification", "AfterAgent", "SessionEnd")


class Gemini(Agent):
    key, name, program = "gemini", "Gemini CLI", "gemini"
    oldest = (0, 26)
    gives = ("tools", "names", "recap")
    after = "Restart it to pick this up. Type /sotto-recap to go on where you left off. There is no place for the mark: its footer only shows items of its own."
    proof = ("mcp", "list")
    listed = "sotto:"

    def home(self) -> Path:
        return Path(os.environ.get("GEMINI_CLI_HOME") or Path.home()) / ".gemini"

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        return [
            Change(home / "settings.json", "its tools, and which project a session is in", take=self._take, put=lambda t: self._put(t, me)),
            Change(home / "commands/sotto-recap.toml", "/sotto-recap", """# Written by `librewispr connect`, taken away by `librewispr disconnect`.
description = "Go on where you left off, from what you said with LibreWispr"
prompt = \"\"\"
Call the recall_session tool of the sotto MCP server (back: {{args}}, or 1 when that is empty). It returns what I dictated in this project's last working
session. Look in the project at what has been done already, tell me in two or three sentences where things stand, and ask before you go on.
\"\"\"
""")]

    @staticmethod
    def _take(text: str) -> str:
        for event in EVENTS:
            text = edit.remove(text, ("hooks", event), ours)
        return edit.remove(text, ("mcpServers", "sotto"))

    @staticmethod
    def _put(text: str, me: Me) -> str:
        for event in EVENTS:
            text = edit.add(text, ("hooks", event), {"hooks": [{"name": "sotto", "type": "command", "command": me.shell("hook", "gemini"), "timeout": 5000}]})
        return edit.put(text, ("mcpServers", "sotto"), {**server(me), "timeout": 600_000})
