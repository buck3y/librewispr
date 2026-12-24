"""OpenCode 2: one plugin folder of LibreWispr's own, with a part for its server and a part for its terminal screen; no settings change.

https://opencode.ai/docs/build/plugins"""
from __future__ import annotations

import os
from pathlib import Path

from . import Agent, Change, Me, js, template


class OpenCode(Agent):
    key, name, program = "opencode", "OpenCode", "opencode"
    oldest = (2, 0)
    gives = ("tools", "names", "recap", "icon")
    look = "in the footer, under the prompt"
    after = "Restart OpenCode to pick it up. Type /sotto-recap to go on where you left off."

    def home(self) -> Path:
        return Path(os.environ.get("OPENCODE_CONFIG_DIR") or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode")

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        own = home / "plugins/sotto"
        return [Change(own / "index.ts", "LibreWispr as a plugin", template("opencode.ts", LAUNCHER=js(str(me.launcher)))),
                Change(own / "tui.tsx", "the mark", template("opencode-tui.tsx"))]
