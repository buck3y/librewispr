"""What `sotto doctor` asks the engine: does everything here work, and if not, what helps?"""
from __future__ import annotations

import shutil

from sotto_cli import places

from . import desktop
from .system import LINUX, microphones


def run(core) -> list[dict]:
    out = []

    def check(what: str, ok: bool, says: str, fix: str = "") -> None:
        out.append({"what": what, "ok": ok, "says": says, **({"fix": fix} if fix and not ok else {})})
    permission = desktop.permission()
    key = core.engine.hotkeyLabel
    check("The key", not permission, permission.replace("`", "") or f"{key}. {core.engine.replyLabel} answers an agent" if permission or core.engine.replyLabel else f"{key}. This desktop has no reply key", "See the message above, then start the engine again")
    recorder = not LINUX or shutil.which("parecord") or shutil.which("pw-record")
    found, chosen = [m for m in microphones() if m["value"]], core.config["mic"]
    if core.config["mic_command"]:
        check("The microphone", True, "a command of your own")
    elif not recorder:
        check("The microphone", False, "there is no program to record with", "sudo apt install pulseaudio-utils")
    else:
        check("The microphone", bool(found), f"{next((m['label'] for m in found if m['value'] == chosen), 'the one your system uses')}" if found else "none was found",
              "Is it plugged in? And does another program hear it?")
    state = core.client.check()
    check("Hearing you", state["ok"], state["message"] or (core.config["stt_local"] if core.config["stt_source"] == "builtin" else core.config["stt_url"]), "sotto models")
    tidy = {"": "a model does it", "standby": "the server is away, and the model on this computer does it", "off": "switched off", "none": "no model for it, so only ums and stutters go"}.get(state["clean"], state["clean"])
    out.append({"what": "Tidying up", "ok": True if state["clean"] in ("", "standby") else None, "says": tidy})
    if core.shelf:
        state = core.shelf.state
        wrong = "; ".join([*state["trouble"].values(), *state["notices"]])
        out.append({"what": "Your folder", "ok": not wrong, "says": wrong or places.short(core.shelf.home) + (f", {state['left']} to write" if state["left"] else "")})
    return out
