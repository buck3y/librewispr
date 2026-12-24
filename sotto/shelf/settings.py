"""config.toml, and styles/KIND.md with the user's own wishes. Remarks, order and spacing are theirs: a change made in Sotto replaces one value and nothing else."""
from __future__ import annotations

import json
import re
import tomllib

from ..config import DEFAULTS
from .words import Mistake, lines

# What only makes sense on one computer: it stays there, and out of the file.
HERE = ("mic", "paste_token", "setup_done", "dictionary_seen", "capture_known")
WISHES = ("style_notes", "notes_style")  # these have files of their own
TABLES = ("styles", "capture")
CHOICES = {"stt_source": ("builtin", "server"), "llm_source": ("builtin", "server"), "theme": ("system", "light", "dark"), "notes_kind": ("lecture", "meeting", "talk")}
START = """# The settings of Sotto. Change what you like: it's noticed at once.
# A line with # in front shows what a setting is when you leave it alone.
# What belongs to one computer, such as its microphone, isn't in here.
"""
GROUPS = {
    "Dictating": {
        "hotkey": "the key you hold while you talk",
        "language": 'what you speak, such as "en" or "de"; empty works it out',
        "sound": "felt, drop, wood or off",
        "press_enter": 'saying "press enter" at the end presses it',
        "project_names": "in terminals, spell names the way the project does",
        "tool_names": "in terminals, editors and AI chats, spell kubectl and the like right",
        "learn": "pick up your words from what you say and correct",
        "paste_long": "type a long recording where it was started",
        "idle_pill": "show the pill when nobody is talking",
        "paste_key": "Alt+Shift+Z, or Control+Command+V on a Mac, pastes the last dictation again",
        "mic_command": "a command that writes 16 kHz mono s16le sound, instead of a microphone",
    },
    "Turning speech into text": {
        "stt_source": "builtin: a model on this computer. server: the one at stt_url",
        "stt_local": "which model on this computer",
        "stt_url": "",
        "stt_model": "",
        "stt_key": 'better "$VARIABLE" or "!command" than the key itself',
        "offline_command": "used when that server is away. {wav} is the recording",
    },
    "Tidying up": {
        "cleanup": "ums, false starts, commas",
        "llm_source": "builtin: a model on this computer. server: the one at llm_url",
        "llm_local": "",
        "llm_url": "",
        "llm_model": "",
        "llm_key": "",
        "llm_guard": "llama-swap only: tidy up only while this model is loaded",
    },
    "What is kept": {
        "history": "keep what you've said",
        "keep_days": "delete it after this many days. 0 keeps it",
        "keep_audio": "keep the sound of long recordings, not just the text",
    },
    "Long recordings": {
        "notes_folder": "write them here as Markdown too",
        "inbox": "a folder whose new recordings become text by themselves",
        "notes_kind": "lecture, meeting or talk",
        "notes_write": "write notes from them",
        "notes_speakers": "tell the voices in them apart, if the model for it is there",
        "notes_clock": "show the time of day, not the time since they began",
        "notes_key": "with the dictation key: take notes of the window in front",
        "computer_sound": "hear what the computer plays as well",
        "capture_folder": '"auto" is Documents/Sotto; empty is only in Sotto',
        "offer_calls": "when a call starts, ask whether to take notes",
    },
    "Looks": {"theme": "system, light or dark", "name": "what Sotto calls you"},
}
KNOWN = [k for keys in GROUPS.values() for k in keys]


def _toml(value: object) -> str:
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {_toml(v)}" for k, v in value.items()) + " }"
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")  # JSON's strings, numbers and true/false are TOML's too


def _line(text: list[str], key: str) -> int:
    return next((n for n, line in enumerate(text, 1) if re.match(rf"\s*[\"']?{re.escape(key)}[\"']?\s*=", line)), 1)


def flat(settings: dict) -> dict[str, object]:
    """The settings that the file has, with those in tables as "styles.chat"."""
    return {k: settings[k] for k in KNOWN} | {f"{t}.{k}": v for t in TABLES for k, v in settings[t].items()}


def parse(data: bytes) -> dict[str, object]:
    """What the file says, and the usual for what it doesn't say. Whatever this version doesn't know is left out."""
    text = lines(data)
    try:
        said = tomllib.loads("\n".join(text))
    except tomllib.TOMLDecodeError as e:
        at = re.search(r"\(at line (\d+), column \d+\)", str(e))
        raise Mistake(int(at[1]) if at else len(text), re.sub(r"\s*\(at .*", "", str(e)).lower()) from None
    usual = flat(DEFAULTS)
    out = dict(usual)
    for key, value in ({k: v for k, v in said.items() if k not in TABLES} | {f"{t}.{k}": v for t in TABLES if isinstance(said.get(t, {}), dict) for k, v in said.get(t, {}).items()}).items():
        if key not in usual:
            continue
        like, name = usual[key], key.split(".")[-1]
        if type(value) is not type(like) or key in CHOICES and value not in CHOICES[key]:
            can = " or ".join(filter(None, [", ".join(map(_toml, CHOICES[key][:-1])), _toml(CHOICES[key][-1])])) if key in CHOICES else {bool: "true or false", int: "a number", str: "in quotes"}.get(type(like), "a table")
            raise Mistake(_line(text, name), f"{name} has to be {can}")
        out[key] = {k: value.get(k, v) for k, v in like.items()} if isinstance(like, dict) else value
    return out


def fresh() -> bytes:
    out = [START]
    for title, keys in GROUPS.items():
        out.append(f"\n# {title}\n")
        for key, says in keys.items():
            out.append(f"# {key} = {_toml(DEFAULTS[key])}{f'  # {says}' if says else ''}\n")
    out.append("\n# How it writes, by where you are: formal, casual, very_casual or off. Your own wishes go in the files in styles/\n[styles]\n")
    out += [f"# {k} = {_toml(v)}\n" for k, v in DEFAULTS["styles"].items()]
    out.append("\n# What to take in when you take notes of a window\n[capture]\n")
    out += [f"# {k} = {_toml(v)}\n" for k, v in DEFAULTS["capture"].items()]
    return "".join(out).encode()


def _put(text: list[str], key: str, value: object) -> list[str]:
    """The file with one value replaced, wherever it is written now."""
    table, _, name = key.rpartition(".")
    starts = [i for i, line in enumerate(text) if re.match(r"\s*\[", line)] + [len(text)]
    begin, end = 0, starts[0]
    if table:
        at = next((i for i, line in enumerate(text) if re.match(rf"\s*\[\s*{table}\s*\]", line)), None)
        if at is None:
            return [*text, *[""] * bool(text and text[-1].strip()), f"[{table}]", f"{name} = {_toml(value)}"]
        begin, end = at + 1, next(s for s in starts if s > at)
    new = f"{name} = {_toml(value)}"
    for pattern in (rf"(\s*)[\"']?{name}[\"']?\s*=\s*(.*)$", rf"(\s*)#\s?{name}\s*=\s*(.*)$"):
        for i in range(begin, end):
            if m := re.match(pattern, text[i]):
                remark = re.match(r"(?:\"(?:\\.|[^\"\\])*\"|'[^']*'|\{.*\}|[^#\"'{])*?(\s*#.*)$", m[2])
                return [*text[:i], m[1] + new + (remark[1] if remark else ""), *text[i + 1:]]
    while end > begin and not text[end - 1].strip():
        end -= 1
    return [*text[:end], new, *text[end:]]


def render(want: dict[str, object], now: bytes | None) -> bytes:
    now = now if now is not None else fresh()
    said = parse(now)
    if all(said.get(k) == v for k, v in want.items()):
        return now
    nl = "\r\n" if b"\r\n" in now else "\n"
    text = lines(now)
    for key, value in want.items():
        if said.get(key) == value:
            continue
        text = _put(text, key, value)
        said[key] = value
        try:
            fits = parse("\n".join(text).encode()) == said
        except Mistake:
            fits = False
        if not fits:  # written over several lines, or in another way that TOML allows
            raise Mistake(_line(lines(now), key.split(".")[-1]), f"this is written in a way that Sotto can't change. Put {key.split('.')[-1]} = {_toml(value)} there by hand")
    return "\n".join(text).replace("\n", nl).encode()
