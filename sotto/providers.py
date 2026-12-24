"""Ready-made settings for well-known servers. Everything here speaks the OpenAI API."""
from __future__ import annotations

from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

RECOMMENDED_OLLAMA = "qwen3.5:4b"

SPEECH = [
    {"id": "server", "name": "My own server", "url": "http://localhost:8080/v1", "key": False, "models": [], "note": "llama-swap, LocalAI, speaches, vLLM and others"},
    {"id": "openai", "name": "OpenAI", "url": "https://api.openai.com/v1", "key": True, "models": ["gpt-transcribe"], "note": "platform.openai.com/api-keys"},
    {"id": "groq", "name": "Groq", "url": "https://api.groq.com/openai/v1", "key": True, "models": ["whisper-large-v3-turbo", "whisper-large-v3"], "note": "console.groq.com/keys"},
]
CLEANUP = [
    {"id": "ollama", "name": "Ollama", "url": "http://localhost:11434/v1", "key": False, "models": [RECOMMENDED_OLLAMA], "note": "ollama.com/download"},
    {"id": "lmstudio", "name": "LM Studio", "url": "http://localhost:1234/v1", "key": False, "models": [], "note": "lmstudio.ai"},
    {"id": "server", "name": "My own server", "url": "http://localhost:8080/v1", "key": False, "models": [], "note": "llama.cpp, llama-swap, vLLM and others"},
    {"id": "openai", "name": "OpenAI", "url": "https://api.openai.com/v1", "key": True, "models": [], "note": "platform.openai.com/api-keys"},
    {"id": "anthropic", "name": "Anthropic", "url": "https://api.anthropic.com/v1", "key": True, "models": ["claude-haiku-5-5"], "note": "platform.claude.com/keys/api-keys"},
    {"id": "groq", "name": "Groq", "url": "https://api.groq.com/openai/v1", "key": True, "models": [], "note": "console.groq.com/keys"},
    {"id": "openrouter", "name": "OpenRouter", "url": "https://openrouter.ai/api/v1", "key": True, "models": [], "note": "openrouter.ai/keys"},
]


def is_local(url: str) -> bool:
    """On this computer or the home network, as opposed to a cloud service."""
    host = urlsplit(url).hostname or ""
    return (host in ("localhost", "::1") or host.endswith((".local", ".lan", ".internal", ".ts.net")) or "." not in host
            or host.startswith(("127.", "10.", "192.168.", "100.")) or any(host.startswith(f"172.{n}.") for n in range(16, 32)))


def headers(url: str, key: str) -> dict:
    if not key:
        return {}
    if urlsplit(url).hostname == "api.anthropic.com":
        return {"x-api-key": key, "Authorization": f"Bearer {key}", "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {key}"}


def find_local() -> dict:
    """Which model apps are running on this computer? {"ollama": [models], "lmstudio": [models]}"""
    found = {}
    for id_, url in (("ollama", "http://127.0.0.1:11434/v1"), ("lmstudio", "http://127.0.0.1:1234/v1")):
        try:
            r = httpx.get(url + "/models", timeout=1.5, trust_env=False)
            if r.is_success:
                found[id_] = sorted(m["id"] for m in r.json().get("data") or [] if "embed" not in m["id"])
        except (httpx.HTTPError, ValueError, KeyError):
            pass
    return found


def pull_ollama(model: str, progress: Callable[[float, str], None]) -> str:
    """Ask Ollama to download a model. Returns an error message, or ""."""
    import json
    try:
        with httpx.stream("POST", "http://127.0.0.1:11434/api/pull", json={"model": model}, timeout=httpx.Timeout(120, connect=3), trust_env=False) as r:
            if not r.is_success:
                return f"Ollama answered {r.status_code}"
            for line in r.iter_lines():
                d = json.loads(line) if line.strip() else {}
                if d.get("error"):
                    return str(d["error"])
                if d.get("total"):
                    progress(d.get("completed", 0) / d["total"], "Downloading")
        return ""
    except (httpx.HTTPError, ValueError):
        return "Lost contact with Ollama. Try again to carry on"
