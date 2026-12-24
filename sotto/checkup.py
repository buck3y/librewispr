"""What `sotto doctor` asks the engine: does everything here work, and if not, what helps?"""
from __future__ import annotations

import shutil

from . import desktop
from .system import LINUX, microphones


def run(core) -> list[dict]:
    out = []

    def check(what: str, ok: bool, says: str, fix: str = "") -> None:
        out.append({"what": what, "ok": ok, "says": says, **({"fix": fix} if fix and not ok else {})})
    permission = desktop.permission()
    key = core.engine.hotkeyLabel
    check("The key", not permission, permission.replace("`", "") or f"{key}. {core.engine.replyLabel} answers an agent" if permission or core.engine.replyLabel else f"{key}. This desktop has no reply key", "See the message above, then start the engine again")
    recorder = not LINUX or shutil.which("parecord") or shutil.which("pw-record") or core.config["mic_command"]
    check("The microphone", bool(recorder), f"{max(0, len(microphones()) - 1) or 'no'} found, using {core.config['mic'] or 'the one your system uses'}" if recorder else "there is no program to record with", "sudo apt install pulseaudio-utils")
    state = core.client.check()
    check("Hearing you", state["ok"], state["message"] or (core.config["stt_local"] if core.config["stt_source"] == "builtin" else core.config["stt_url"]), "sotto models")
    tidy = {"": "a model does it", "standby": "the server is away, and the model on this computer does it", "off": "switched off", "none": "no model for it, so only ums and stutters go"}.get(state["clean"], state["clean"])
    out.append({"what": "Tidying up", "ok": True if state["clean"] in ("", "standby") else None, "says": tidy})
    return out
