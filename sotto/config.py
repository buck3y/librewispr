"""Settings, stored as JSON in ~/.config/sotto/config.json (mode 0600)."""
from __future__ import annotations

import copy
import json
import os
import subprocess
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "sotto"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "sotto"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "sotto"

DEFAULTS: dict = {
    # Any OpenAI-compatible server (llama-swap, LocalAI, speaches, vLLM, ...).
    "server_url": "http://localhost:8080/v1",
    # A literal key, "$ENV_VAR", or "!command" whose output is the key.
    "api_key": "",
    "stt_model": "stt",
    "llm_model": "",
    # llama-swap only: clean up with the LLM only while this model is already loaded, so that
    # dictating never swaps a GPU model out from under someone else. Empty = always call the LLM.
    "llm_guard": "",
    "cleanup": True,
    "hotkey": "Control_R",
    "mic": "",          # PulseAudio/PipeWire source name; empty = system default
    "mic_command": "",  # advanced: a command that writes 16 kHz mono s16le PCM to stdout
    # Used only when the server can't be reached. {wav} is the recording; the transcript is read from stdout.
    "offline_command": "",
    "sounds": True,
    "idle_pill": True,
    "history": True,
    "appearance": "light",  # light | dark
    "name": "",
    "styles": {"chat": "casual", "work": "casual", "email": "formal", "prompts": "casual", "other": "formal"},
}


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or CONFIG_DIR / "config.json"
        self.data = copy.deepcopy(DEFAULTS)
        self._key: str | None = None
        try:
            stored = json.loads(self.path.read_text())
        except FileNotFoundError:
            stored = {}
        styles = {**DEFAULTS["styles"], **stored.pop("styles", {})}
        self.data.update({k: v for k, v in stored.items() if k in DEFAULTS})
        self.data["styles"] = styles

    def __getitem__(self, key: str):
        return self.data[key]

    def set(self, key: str, value) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        self.data[key] = value
        if key == "api_key":
            self._key = None
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f, indent=2)
        tmp.replace(self.path)

    def api_key(self) -> str:
        if self._key is None:
            raw = str(self.data["api_key"]).strip()
            if raw.startswith("!"):
                r = subprocess.run(raw[1:], shell=True, capture_output=True, text=True, timeout=10)
                raw = r.stdout.strip()
            elif raw.startswith("$"):
                raw = os.environ.get(raw[1:], "")
            self._key = raw
        return self._key

    def forget_key(self) -> None:
        """Re-read the key next time (it may have been rotated)."""
        self._key = None
