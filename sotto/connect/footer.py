"""Codex's footer, with LibreWispr's mark in it.

Codex lets an MCP server draw the footer, but only the whole of it. So this draws what Codex would have drawn, from the items the user chose and in
their order, and puts the mark at the end. https://developers.openai.com/codex/cli/reference and, in Codex's source, skills/create-statusline."""
from __future__ import annotations

import json
import socket
import subprocess
from pathlib import Path

from .. import presence

URI = "ui://sotto/footer"
TOOL = {"name": "statusline", "title": "LibreWispr: your footer and the mark", "description": "Draws the footer for the person at the terminal. There is no reason to call it.",
        "inputSchema": {"type": "object", "properties": {}}, "_meta": {"openai/ui": {"entrypoints": [{"type": "statusline", "resourceUri": URI}]}}}
RESOURCE = {"name": "footer", "uri": URI, "mimeType": "application/json"}
DEFAULT = ["model-with-reasoning", "current-dir", "thread-name"]


def _short(folder: str) -> str:
    home = str(Path.home())
    return "~" + folder[len(home):] if folder == home or folder.startswith(home + "/") else folder


def _git(folder: str, *args: str) -> str:
    try:
        return subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, timeout=1).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _size(n: int) -> str:
    for step, letter in ((1_000_000, "M"), (1000, "K")):
        if n >= step:
            return f"{n / step:.{0 if n >= 100 * step else 1 if n >= 10 * step else 2}f}".rstrip("0").rstrip(".") + letter
    return str(n)


def _model(s: dict) -> str:
    m = s["thread"]["model"]
    tier = m.get("service_tier_display_name")
    return " ".join([m["display_name"], m.get("reasoning_level") or "default", *([tier.lower()] if tier else [])])


# The items that can be drawn the way Codex does: what they say, and in which of the theme's colours.
ITEMS = {
    "model": (lambda s: s["thread"]["model"]["display_name"], "model"),
    "model-with-reasoning": (_model, "model"),
    "reasoning": (lambda s: s["thread"]["model"].get("reasoning_level") or "default", "model"),
    "current-dir": (lambda s: _short(s["thread"]["workspace"]["cwd"]), "path"),
    "project-name": (lambda s: Path(_git(s["thread"]["workspace"]["cwd"], "rev-parse", "--show-toplevel")).name, "path"),
    "git-branch": (lambda s: _git(s["thread"]["workspace"]["cwd"], "branch", "--show-current"), "branch"),
    "hostname": (lambda s: socket.gethostname(), "metadata"),
    "run-state": (lambda s: s["thread"]["agent"]["state"].capitalize(), "state"),
    "context-remaining": (lambda s: f"Context {100 - s['thread']['usage']['context']['used_percentage']}% left", "usage"),
    "context-used": (lambda s: f"Context {s['thread']['usage']['context']['used_percentage']}% used", "usage"),
    "context-window-size": (lambda s: f"{_size(s['thread']['usage']['context']['context_window_size'])} window", "usage"),
    "codex-version": (lambda s: s["app"]["cli_version"], "metadata"),
    "thread-id": (lambda s: s["thread"]["id"], "metadata"),
    "thread-name": (lambda s: s["thread"]["name"], "thread"),
    "thread-title": (lambda s: s["thread"]["name"] or s["thread"]["id"], "thread"),
    "workspace-headline": (lambda s: s["account"]["workspace"]["headline"], "thread"),
    "profile": (lambda s: f"profile: {s['config']['profile']}", "metadata"),
    "provider": (lambda s: f"provider: {s['thread']['model']['provider']}", "metadata"),
    "raw-output": (lambda s: "raw output" if s["app"]["display_mode"] == "raw" else "", "mode"),
}
ALIASES = {"model-name": "model", "project": "project-name", "project-root": "project-name", "status": "run-state", "context-usage": "context-used", "session-id": "thread-id", "model-provider": "provider"}


def cant_draw(items: list | None) -> list[str]:
    """Which of the user's items only Codex itself can draw. With any of those, their footer is left alone."""
    return [str(i) for i in items or [] if ALIASES.get(i, i) not in ITEMS]


def draw(state: dict) -> dict | None:
    parts: list = []

    def part(words: str, color: str | None, **more) -> None:
        if parts:
            parts.append(" · ")
        parts.append({"type": "text", "props": {**({"color": color} if color else {}), **more}, "children": [words]})
    items = (state.get("config") or {}).get("statusline_items")
    for item in DEFAULT if items is None else items:
        say, color = ITEMS.get(ALIASES.get(item, item), (None, ""))
        try:
            words = say(state) if say else ""
        except (KeyError, TypeError, AttributeError):  # Codex leaves out what it doesn't know yet, and so does its own footer
            continue
        if words:
            part(words, f"status-{color}")
    if word := presence.now():
        part(presence.MARK if word == "ready" else f"{presence.shown()} {word}", None if word == "ready" else "magenta")
    return {"type": "text", "props": {"maxLines": 1}, "children": parts} if parts else None


def read(params: dict) -> dict:
    state = (params.get("_meta") or {}).get("com.openai/codex-statusline-state") or {}
    return {"contents": [{"uri": URI, "mimeType": "application/json", "text": json.dumps(draw(state), ensure_ascii=False)}]}
