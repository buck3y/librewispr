"""Pi: one extension folder of LibreWispr's own. It registers the MCP server, the mark, /sotto-recap and the events; no settings change.

https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/extensions.md"""
from __future__ import annotations

import os
from pathlib import Path

from . import Agent, Change, Me, js, template


class Pi(Agent):
    key, name, program = "pi", "Pi", "pi"
    oldest = (1, 0)
    gives = ("tools", "names", "recap", "icon")
    look = "in the footer"
    after = "Open sessions pick it up with /reload. Type /sotto-recap to go on where you left off."

    def home(self) -> Path:
        return Path(os.environ.get("PI_CODING_AGENT_DIR") or Path.home() / ".pi/agent")

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        return [Change(home / "extensions/sotto/index.ts", "LibreWispr as an extension", template("pi.ts", LAUNCHER=js(str(me.launcher))))]
