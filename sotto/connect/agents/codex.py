"""OpenAI Codex: entries in ~/.codex/config.toml, hooks beside it, and a skill.

https://developers.openai.com/codex/hooks, /codex/mcp and /codex/skills. The footer: see ../footer.py."""
from __future__ import annotations

import os
from pathlib import Path

from .. import edit
from ..footer import cant_draw
from . import Agent, Change, Me, js, ours, renamed, skill

FOOTER = (0, 178)  # from here on, an MCP server may draw it without switching on an experiment
EVENTS = {"SessionStart": 0, "UserPromptSubmit": 0, "PermissionRequest": 120, "Stop": 0}  # seconds that Codex waits for the answer; 0: it doesn't
PROVIDER = 'status_line_provider = { server = "sotto", tool = "statusline" }  # librewispr connect'


class Codex(Agent):
    key, name, program = "codex", "OpenAI Codex", "codex"
    oldest = (0, 176)
    gives = ("tools", "names", "recap", "icon")
    look = "at the end of the footer"
    after = "The next time it starts, Codex asks about four new hooks. They are LibreWispr's: trust them, or names from the project won't work. Type $sotto-recap to go on where you left off."
    proof = ("mcp", "list")

    def home(self) -> Path:
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")

    def changes(self, home: Path, me: Me, version: tuple[int, ...]) -> list[Change]:
        config = home / "config.toml"
        inline = self._has_hooks(config)
        return [
            Change(config, "its tools" + (", the mark" if version >= FOOTER else "") + (", and which project a session is in" if inline else ""), take=self._take,
                   put=lambda t: self._put(t, me, version, inline)),
            Change(home / "hooks.json", "tells LibreWispr which project a session is in, and when it needs you", take=self._take_hooks, put=None if inline else lambda t: self._put_hooks(t, me)),
            Change(home / "skills/sotto-recap/SKILL.md", "$sotto-recap", skill(me, "sotto-recap"))]

    @staticmethod
    def _has_hooks(config: Path) -> bool:
        """Codex warns when one folder has hooks in both places, so LibreWispr's go where the user's are."""
        try:
            hooks = edit.toml(Codex._take(config.read_text(encoding="utf-8"))).get("hooks", {})
        except (OSError, UnicodeDecodeError, edit.Unreadable):
            return False
        return any(isinstance(v, list) for v in hooks.values())

    @staticmethod
    def _run(me: Me, waits: int) -> dict:
        return {"type": "command", "command": me.shell("hook", "codex"), "timeout": waits or 10, **({} if waits else {"async": True})}

    # config.toml
    @staticmethod
    def _take(text: str) -> str:
        def mine(name: tuple[str, ...], part: str) -> bool:
            return name[:2] == ("mcp_servers", "sotto") or name[0] == "hooks" and ("# librewispr connect" in part.split("\n")[0] or ours(part))
        text = edit.drop(renamed(text), mine)
        if PROVIDER in text:
            text = "".join(line for line in text.splitlines(keepends=True) if line.strip() != PROVIDER)
            text = edit.drop(text, lambda name, part: name == ("tui",) and part.strip() == "[tui]  # librewispr connect")
        return text

    @staticmethod
    def _put(text: str, me: Me, version: tuple[int, ...], inline: bool) -> str:
        now = edit.toml(text)
        if "sotto" in now.get("mcp_servers", {}):
            raise edit.Unreadable("it has a server called sotto that is written in another way")
        tui = now.get("tui", {})
        if version >= FOOTER and "status_line_provider" not in tui and not cant_draw(tui.get("status_line")):
            table = next(((s, e) for name, s, e in edit.tables(text) if name == ("tui",)), None)
            if table:
                head = text.index("\n", table[0]) + 1 if "\n" in text[table[0]:] else len(text)
                nl = "\r\n" if "\r\n" in text else "\n"
                text = text[:head] + ("" if text[:head].endswith("\n") else nl) + PROVIDER + nl + text[head:]
            elif "tui" not in now:
                text = edit.append(text, "[tui]  # librewispr connect\n" + PROVIDER)
        text = edit.append(text, f'[mcp_servers.sotto]  # librewispr connect\ncommand = {js(str(me.launcher))}\nargs = ["mcp", "--footer"]\ntool_timeout_sec = 600')
        for event, waits in EVENTS.items() if inline else ():
            lines = "\n".join(f"{k} = {js(v)}" for k, v in Codex._run(me, waits).items())
            text = edit.append(text, f"[[hooks.{event}]]  # librewispr connect\n[[hooks.{event}.hooks]]\n{lines}")
        return text

    # hooks.json
    @staticmethod
    def _take_hooks(text: str) -> str:
        for event in EVENTS:
            text = edit.remove(text, ("hooks", event), ours)
        return text

    @staticmethod
    def _put_hooks(text: str, me: Me) -> str:
        for event, waits in EVENTS.items():
            text = edit.add(text, ("hooks", event), {"hooks": [Codex._run(me, waits)]})
        return text
