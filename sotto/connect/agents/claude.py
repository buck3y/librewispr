"""Claude Code: a plugin folder of LibreWispr's own in ~/.claude/skills, which it loads by itself. The mark is drawn by a mod inside that plugin.

https://code.claude.com/docs/en/plugins/loading.md and https://code.claude.com/docs/en/plugins/mods/overview.md"""
from __future__ import annotations

import json
import os
from pathlib import Path

from ... import __version__
from . import Agent, Change, Me, pretty, server, skill, status_line, template

MODS = (2, 1, 287)  # older ones get the mark through the status line setting

# Event: (which tools, seconds that Claude Code waits for the answer; 0: it doesn't). With PreToolUse it would hide its own question while LibreWispr shows a card.
EVENTS = {"SessionStart": ("", 0), "UserPromptSubmit": ("", 0), "PermissionRequest": ("", 4 * 3600), "PostToolUse": ("AskUserQuestion", 0), "Stop": ("", 0), "SessionEnd": ("", 0)}


class Claude(Agent):
    key, name, program = "claude", "Claude Code", "claude"
    oldest = (2, 1, 157)
    gives = ("tools", "names", "recap", "icon")
    look = "in the status line under the prompt, after your own if you have one"
    after = "Open sessions pick it up with /reload-plugins. Type /sotto:recap to go on where you left off."
    proof = ("plugin", "list")
    listed = "sotto@skills-dir"
    litter = ("plugins/data/sotto-skills-dir",)

    def home(self) -> Path:
        return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")

    def hint(self, home: Path) -> str:
        path = home / ".claude.json" if os.environ.get("CLAUDE_CONFIG_DIR") else home.with_name(".claude.json")
        try:
            twice = "sotto" in json.loads(path.read_text(encoding="utf-8")).get("mcpServers", {})
        except (OSError, ValueError, AttributeError):
            return ""
        return "You added LibreWispr here by hand before, so its tools would show up twice. Take the old one away with: claude mcp remove sotto" if twice else ""

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        own, mods = home / "skills/sotto", version >= MODS
        hooks = {}
        for event, (tool, waits) in EVENTS.items():
            run = {"type": "command", "command": str(me.launcher), "args": ["hook", self.key], "timeout": waits or 10, **({} if waits else {"async": True})}
            hooks[event] = [{**({"matcher": tool} if tool else {}), "hooks": [run]}]
        return [
            Change(own / ".claude-plugin/plugin.json", "LibreWispr as a plugin", pretty({
                "name": "sotto", "version": __version__, "description": "LibreWispr: talk instead of typing. Written by `librewispr connect`, taken away by `librewispr disconnect`.",
                "author": {"name": "LibreWispr contributors"}, "homepage": "https://github.com/librewispr-org/librewispr-app", "license": "GPL-3.0-or-later"})),
            Change(own / ".mcp.json", "its tools", pretty({"mcpServers": {"sotto": server(me)}})),
            Change(own / "hooks/hooks.json", "tells LibreWispr which project a session is in, and when it needs you", pretty({**({"modules": ["./mark.js"]} if mods else {}), "hooks": hooks})),
            *([Change(own / "hooks/mark.js", "the mark", template("claude-mark.js"))] if mods else []),
            Change(own / "skills/recap/SKILL.md", "/sotto:recap", skill(me)),
            status_line(home / "settings.json", me, {"refreshInterval": 1}, wanted=not mods)]
