"""The settings as `sotto config` shows them. The window has pages of its own for these. What runs a command isn't here: that is only for the file itself."""
from __future__ import annotations

from importlib.util import find_spec
from pathlib import Path

from . import locallm, localstt, sounds, system
from .config import Config
from .desktop import HOTKEYS

SETTINGS = {
    "hotkey": ("the key you hold while you talk", HOTKEYS),
    "sound": ("the note when it starts and stops listening", sounds.CHOICES),
    "mic": ("the microphone; empty is the one your system uses", None),
    "language": ("what you speak, such as en or de; empty works it out", None),
    "cleanup": ("tidy up: ums, false starts, commas", None),
    "paste_key": ("Alt+Shift+Z pastes the last dictation again, on a Mac Control+Command+V", None),
    "press_enter": ("saying \"press enter\" at the end presses it", None),
    "project_names": ("in terminals, spell names the way the project does", None),
    "tool_names": ("in terminals, editors and AI chats, spell kubectl and the like right", None),
    "learn": ("pick up your words from what you say and correct", None),
    "history": ("keep what you've said", None),
    "keep_days": ("delete it after this many days; 0 keeps it", None),
    "keep_audio": ("keep the sound of long recordings, not just the text", None),
    "paste_long": ("type a long recording where it was started", None),
    "notes_folder": ("write long recordings here as Markdown too", None),
    "inbox": ("a folder whose new recordings become text by themselves", None),
    "notes_write": ("write notes from long recordings", None),
    "notes_speakers": ("tell apart who speaks in long recordings, with a model of its own", None),
    "notes_clock": ("show the time of day in recordings, not the time since they began", None),
    "stt_source": ("what hears you", {"builtin": "A model on this computer", "server": "The server at stt_url"}),
    "stt_url": ("a speech server, as in https://api.example.com/v1", None),
    "stt_model": ("the model it should use", None),
    "stt_key": ("its key: better as $VARIABLE than the key itself", None),
    "llm_source": ("what tidies up", {"builtin": "A model on this computer", "server": "The server at llm_url"}),
    "llm_url": ("a server for tidying up", None),
    "llm_model": ("the model it should use", None),
    "llm_key": ("its key: better as $VARIABLE than the key itself", None),
}


def shown(config: Config) -> list[dict]:
    out = []
    for key, (says, choices) in SETTINGS.items():
        value = config[key]
        if key in ("stt_key", "llm_key") and value and not value.startswith("$"):
            value = "set"  # never the key itself
        if key == "mic":
            choices = {m["value"]: m["label"] for m in system.microphones()}
        out.append({"key": key, "value": value, "says": says, **({"choices": choices} if choices else {})})
    out.append({"key": "at_login", "value": _login().on(), "says": "start the engine when you log in"})
    return out


def _login() -> system.Login:
    return system.Login("sotto-engine", [*system.engine_command(), "--stay"])


def change(core, key: str, value: object) -> str:
    """"" when it's done, otherwise why not."""
    if key == "at_login":
        on = _switch(value)
        return "Say on or off" if on is None else _login().set(on) or ""
    if key not in SETTINGS:
        return f"There is no setting called {key}"
    now, choices = core.config[key], SETTINGS[key][1]
    if isinstance(now, bool):
        value = _switch(value)
        if value is None:
            return "Say on or off"
    elif isinstance(now, int):
        if not str(value).isdigit():
            return "That has to be a number"
        value = int(str(value))
    elif choices and value not in choices:
        found = [k for k, label in choices.items() if str(value).lower() in (str(k).lower(), label.lower())]
        if not found:
            return f"{key} can be: " + ", ".join(k or "empty" for k in choices)
        value = found[0]
    else:
        value = str(value)
    if key in ("inbox", "notes_folder") and value:
        value = str(Path(value).expanduser().resolve())
        if not Path(value).is_dir():
            return f"There is no folder {value}"
        if key == "inbox":
            core.notes.inbox.begin(value)  # what is in there already stays as it is
    if key == "stt_url" and value and core.config["stt_source"] == "builtin":
        core.configure({"stt_source": "server"})
    core.configure({key: value})
    return ""


def _switch(value: object) -> bool | None:
    return {"on": True, "true": True, "yes": True, "1": True, "off": False, "false": False, "no": False, "0": False}.get(str(value).lower())


def models(config: Config) -> list[dict]:
    speech = [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "for": "speech", "installed": localstt.installed(k), "best": k == localstt.recommended(),
               "used": config["stt_source"] == "builtin" and config["stt_local"] == k} for k, m in localstt.MODELS.items() if k in localstt.available()]
    if find_spec("onnxruntime"):
        speech += [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "for": "speakers", "installed": localstt.installed(k), "best": False, "used": localstt.installed(k) and config["notes_speakers"]}
                   for k, m in localstt.SPEAKERS.items()]
    if not locallm.available():
        return speech
    return speech + [{"id": k, "label": m["label"], "detail": m["detail"], "mb": m["mb"], "for": kind, "installed": locallm.installed(k), "best": kind == "cleanup" and k == locallm.recommended(),
                      "used": config["cleanup"] and config["llm_source"] == "builtin" and config["llm_local"] == k if kind == "cleanup" else locallm.installed(k)}
                     for kind, rows in (("cleanup", locallm.MODELS), ("notes", locallm.NOTES_MODELS)) for k, m in rows.items()]
