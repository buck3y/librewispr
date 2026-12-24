"""Google Antigravity (the CLI `agy`; the app loads the same folder): one plugin folder of LibreWispr's own, and the mark in the status line setting.

https://antigravity.google/docs/build-plugins and https://antigravity.google/docs/cli/statusline"""
from __future__ import annotations

from pathlib import Path

from ... import __version__
from . import Agent, Change, Me, pretty, server, skill, status_line


class Antigravity(Agent):
    key, name, program = "antigravity", "Google Antigravity", "agy"
    oldest = (1, 5)
    gives = ("tools", "names", "recap", "icon")
    look = "in the status line. Antigravity only draws that again when the agent does something, so the mark can be late"
    look_needs_a_shell = True
    after = "Restart it to pick this up. Type /sotto-recap to go on where you left off."
    proof = ("plugin", "list")
    listed = "sotto (enabled"

    def home(self) -> Path:
        return Path.home() / ".gemini"

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        own = home / "config/plugins/sotto"
        run = {"type": "command", "command": me.shell("hook", self.key), "timeout": 5}
        return [
            Change(own / "plugin.json", "LibreWispr as a plugin", pretty({"$schema": "https://antigravity.google/schemas/v1/plugin.json", "name": "sotto", "displayName": "LibreWispr",
                                                                      "version": __version__, "description": "Talk instead of typing. Written by `librewispr connect`, taken away by `librewispr disconnect`."})),
            Change(own / "mcp_config.json", "its tools", pretty({"mcpServers": {"sotto": {**server(me), "timeoutSeconds": 600}}})),
            Change(own / "hooks.json", "tells LibreWispr which project a session is in", pretty({"sotto": {
                "SessionStart": [run], "PreToolUse": [{"matcher": "ask_question", "hooks": [run]}], "Stop": [run]}})),
            Change(own / "skills/sotto-recap/SKILL.md", "/sotto-recap", skill(me, "sotto-recap")),
            status_line(home / "antigravity-cli/settings.json", me, {"stack_with_default": True}, says="the mark, under the built-in status line, or after your own if you have one")]
