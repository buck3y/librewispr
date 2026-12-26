"""Settings, stored as JSON in the user's config folder, readable only by them."""
from __future__ import annotations

import copy
import errno
import json
import os
import subprocess
from contextlib import suppress
from pathlib import Path

from .system import MAC, folder

CONFIG_DIR, DATA_DIR, CACHE_DIR = folder("CONFIG"), folder("DATA"), folder("CACHE")

DEFAULTS: dict = {
    # Speech to text: "builtin" runs a model inside LibreWispr, "server" uses any OpenAI-compatible API.
    "stt_source": "builtin",
    "stt_local": "cohere",
    "stt_coming": "",  # the one that takes its place as soon as it's downloaded
    "measured": {},    # how long the models take on this computer, and which of them run better without its graphics chip: best.py
    "language": "",  # what the user speaks, as "en" or "de"; empty = work it out from the sound
    "stt_url": "",
    "stt_key": "",  # keys: a literal key, "$ENV_VAR", or "!command" whose output is the key
    "stt_model": "",
    # Clean-up: any OpenAI-compatible chat API. Without one, LibreWispr only removes fillers and stutters.
    "cleanup": True,
    "llm_source": "builtin",  # "builtin" runs a small model on this computer, "server" uses the address below
    "llm_local": "text-edit-2b",
    "llm_url": "",
    "llm_key": "",
    "llm_model": "",
    # llama-swap only: use the clean-up model only while this model is already loaded, so that
    # dictating never swaps a GPU model out from under someone else. Empty = always call it.
    "llm_guard": "",
    # Used when the speech server can't be reached and no built-in model is downloaded.
    # {wav} is the recording; the transcript is read from stdout.
    "offline_command": "",
    "hotkey": "Alt_R" if MAC else "Control_R",  # MacBooks have no right Ctrl
    "paste_token": "",  # Wayland: the desktop's record that it may let LibreWispr press the paste keys
    "mic": "",          # empty = system default
    "mic_ready": True,  # stays open for two minutes after a dictation, so that the next one has its first sound
    "mic_command": "",  # advanced: a command that writes 16 kHz mono s16le PCM to stdout
    "paste_key": True,  # Alt + Shift + Z, or Control + Command + V on a Mac, pastes the last dictation again
    "fit": True,  # macOS and Windows: look at what stands around the cursor, so that the words fit into it
    "press_enter": False,  # "press enter" at the end of a dictation presses it
    "sound": "felt",  # felt | drop | wood | off
    "hush": False,    # mute what other programs play while somebody dictates
    "idle_pill": True,
    "history": True,
    "project_names": True,  # in terminals: spell file and function names the way the open project does
    "tool_names": True,     # in terminals, editors and AI chats: "cube control" is kubectl
    "learn": True,         # pick up the user's words from their dictations and corrections
    "dictionary_seen": -1,  # the newest word when the Dictionary page was last open; -1 = never
    "overnight": False,    # go over the corrections while the computer is idle, and learn how the user likes things written
    "keep_days": 0,        # delete history and recordings after this many days; 0 = keep forever
    "computer_sound": False,  # long recordings also hear what the computer plays (Linux)
    "keep_audio": False,   # keep the sound of long recordings, not just their text
    "paste_long": True,    # when a long recording ends, type it into the window it was started in
    "notes_folder": "",    # long recordings are also written here as Markdown, while they run; empty = only in LibreWispr
    "inbox": "",           # a folder whose new recordings become text by themselves
    "notes_kind": "lecture",  # lecture | meeting | talk
    "notes_model": "",     # which of the downloaded models writes notes on this computer; empty = the best one
    "notes_write": True,   # write notes from a long recording, if there's a model that can
    "notes_clock": False,  # show the time of day in recordings, not the time since they began
    "notes_speakers": True,  # tell the voices in them apart, if the model for it is there
    "notes_style": "",     # the user's own instructions for them
    "notes_key": "n",      # with the dictation key: take notes of the window in front
    "notice_fixes": True,  # a word that is put right just after a dictation is offered for the dictionary
    "picture_along": False,  # a picture that was just copied is pasted into a coding agent before the words (0.9.3 did it unasked, as "picture_first")
    "hide_key": "h",       # with the dictation key: the pill drops out of sight, or comes back
    "hide_told": False,    # it was said once how to get it back
    "fix_key": "j",        # with the dictation key: put the last text right. Why J is in docs/editing.md
    # What to take in when a window is captured, for each kind, as chosen last. The window itself is never remembered.
    "capture": {"lecture": {"screen": True, "sound": True, "voice": False}, "meeting": {"screen": True, "sound": True, "voice": True}},
    "capture_folder": "auto",  # where its file goes: a folder, "auto" for Documents/LibreWispr, or empty for only in LibreWispr
    "capture_known": [],   # the kinds that have been captured before: the card with the choices is only shown the first time
    "offer_calls": False,  # when a call starts, ask whether to take notes
    "calls_asked": False,  # whether that is wanted was asked once
    # Asking about what was said. What is switched off isn't in the index at all.
    "ask_key": "?",        # with the dictation key: ? | m | a, or empty for none
    "memory_dictations": True,
    "memory_recordings": True,
    "memory_agents": True,  # what was said to coding agents and in terminals
    "memory_write": True,  # let the general model write an answer from the passages found. Off shows only those
    "read_aloud": False,   # read answers aloud, with a voice that the system has
    "theme": "system",  # system | light | dark
    "name": "",
    "setup_done": False,
    "updates": "",         # look for a new version once a day: yes | no, or empty while nobody has been asked
    "updates_seen": {},    # when GitHub was last asked, what it said, and which version was put away
    "tidied": {},          # when it was last looked for what is older than keep_days, and from when on that may delete something
    "night_seen": 0,       # when the news about what was learned was last put away
    "style_notes": {},     # the user's own instructions for each kind of app
    "styles": {"chat": "casual", "work": "casual", "email": "formal", "prompts": "casual", "other": "formal"},
}


def migrate(stored: dict) -> dict:
    """0.1 had one server for both jobs."""
    if "server_url" in stored:
        url, key = stored.pop("server_url"), stored.pop("api_key", "")
        stored = {"stt_source": "server", "stt_url": url, "stt_key": key, "llm_url": url, "llm_key": key,
                  "stt_model": "stt", "setup_done": True, **stored}
    if stored.pop("sounds", True) is False:
        stored.setdefault("sound", "off")
    if stored.get("llm_url"):  # up to 0.3 there was no built-in clean-up
        stored.setdefault("llm_source", "server")
    if stored.pop("appearance", "") == "dark":  # up to 0.3, "light" was only ever the default
        stored.setdefault("theme", "dark")
    return stored


KEPT = "config.kept.json"  # the same once more, for when an older version has written config.json, or when that can't be read
DAMAGED = "config.damaged.json"  # what couldn't be read, for whoever wants to look into it
SECRETS = {"stt_key", "llm_key", "paste_token"}  # those are in one place only


def fits(value, default) -> bool:
    """Is that the kind of value it should be? A number may be whole or not, and a switch may be 0 or 1."""
    number = (bool, int, float)
    return isinstance(value, number if isinstance(default, number) else type(default))


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or CONFIG_DIR / "config.json"
        self.data = copy.deepcopy(DEFAULTS)
        self._keys: dict[str, str] = {}
        self.damaged = self.unsaved = ""  # what to tell the user: the file couldn't be read, or not be written the last time
        stored = self._read()
        if stored:
            stored = {**self._dropped(set(stored)), **stored}
        styles = {**DEFAULTS["styles"], **stored.pop("styles", {})}
        self.data.update({k: v for k, v in stored.items() if k in DEFAULTS})
        self.data["styles"] = styles
        self._others = {k: v for k, v in stored.items() if k not in DEFAULTS}  # of a newer version. They are kept
        if self.damaged:
            with suppress(OSError):  # until this works, the damaged one stays where it is
                self.save()

    def _read(self) -> dict:
        """The settings as they were written. After a power cut or a slip while editing them by hand, those of the second file."""
        raw = None
        try:
            raw = self.path.read_bytes()
            stored = json.loads(raw.decode("utf-8-sig"))  # some editors on Windows put a mark in front
            if not isinstance(stored, dict):
                raise ValueError
            return {k: v for k, v in migrate(stored).items() if k not in DEFAULTS or fits(v, DEFAULTS[k])}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError, AttributeError):
            with suppress(OSError):
                if raw:
                    self.path.with_name(DAMAGED).write_bytes(raw)
                    self.path.with_name(DAMAGED).chmod(0o600)  # it may have keys in it
            kept = self._dropped(set())
            self.damaged = ("LibreWispr uses its second copy. It has no API keys in it: if you use one, enter it again on the Models page." if kept else
                            "They couldn't be read, so they are as they were at the very beginning.")
            return kept

    def _dropped(self, there: set[str]) -> dict:
        """Settings that an older version didn't know and so left out when it wrote the file. This one writes all of them, so a missing one was dropped."""
        try:
            kept = json.loads(self.path.with_name(KEPT).read_text(encoding="utf-8"))
            return {k: v for k, v in kept.items() if k in DEFAULTS and k not in there and fits(v, DEFAULTS[k])}
        except (OSError, ValueError, AttributeError):
            return {}

    def __getitem__(self, key: str):
        return self.data[key]

    def update(self, values: dict) -> None:
        for k in values:
            if k not in DEFAULTS:
                raise KeyError(k)
        self.data.update(values)
        self._keys.clear()
        try:
            self.save()
            self.unsaved = ""
        except OSError as e:  # it holds for now, and everything that follows from it goes on
            why = "The disk is full" if e.errno in (errno.ENOSPC, errno.EDQUOT) else f"{self.path} can't be written"
            self.unsaved = f"{why}, so your settings only last until LibreWispr closes"

    def set(self, key: str, value) -> None:
        self.update({key: value})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for path, what in ((self.path, {**self._others, **self.data}), (self.path.with_name(KEPT), {k: v for k, v in self.data.items() if k not in SECRETS})):
            tmp = path.with_suffix(".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(what, f, indent=2)
                f.flush()
                os.fsync(fd)  # or a power cut can leave an empty file in its place
            tmp.replace(path)

    def secret(self, name: str) -> str:
        """The value of stt_key or llm_key, looked up once."""
        if name not in self._keys:
            raw = str(self.data[name]).strip()
            if raw.startswith("!"):
                try:
                    raw = subprocess.run(raw[1:], shell=True, capture_output=True, text=True, timeout=10).stdout.strip()
                except subprocess.TimeoutExpired:  # such as a password manager waiting to be unlocked: go on without, and ask again next time
                    return ""
            elif raw.startswith("$"):
                raw = os.environ.get(raw[1:], "")
            self._keys[name] = raw
        return self._keys[name]

    def forget_secrets(self) -> None:
        """Look keys up again next time (one may have been rotated)."""
        self._keys.clear()
