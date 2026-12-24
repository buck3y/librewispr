"""Gemini CLI: one extension folder of Sotto's own. Its footer only shows items from a fixed list, so there is no place for the mark.

https://geminicli.com/docs/extensions/reference and https://geminicli.com/docs/hooks/reference"""
from __future__ import annotations

import os
from pathlib import Path

from ... import __version__
from . import HOME, Agent, Change, Me, pretty, server, skill


class Gemini(Agent):
    key, name, program = "gemini", "Gemini CLI", "gemini"
    oldest = (0, 26)
    gives = ("tools", "names", "recap")
    after = "Restart it to pick this up. There is no place for the mark: its footer only shows items of its own. Say \"use sotto-recap\" to go on where you left off."
    proof = (("extensions", "list"), "sotto")

    def home(self) -> Path:
        return Path(os.environ.get("GEMINI_CLI_HOME") or HOME) / ".gemini"

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        own = home / "extensions/sotto"
        run = {"name": "sotto", "type": "command", "command": me.shell("hook", self.key), "timeout": 5000}
        return [
            Change(own / "gemini-extension.json", "Sotto as an extension", pretty({
                "name": "sotto", "version": __version__, "description": "Talk instead of typing. Written by `sotto connect`, taken away by `sotto disconnect`.",
                "mcpServers": {"sotto": {**server(me), "timeout": 600_000}}})),
            Change(own / "hooks/hooks.json", "tells Sotto which project a session is in", pretty({"hooks": {
                event: [{"hooks": [run]}] for event in ("SessionStart", "Notification", "AfterAgent", "SessionEnd")}})),
            Change(own / "skills/sotto-recap/SKILL.md", "the sotto-recap skill", skill(me, "sotto-recap"))]
