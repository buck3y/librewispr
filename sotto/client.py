"""Talks to the OpenAI-compatible server: speech-to-text and transcript clean-up."""
from __future__ import annotations

import json
import time

import httpx

from . import audio, text
from .config import Config


class ServerError(Exception):
    """Message is shown to the user."""


class Client:
    def __init__(self, config: Config):
        self.config = config
        self.http = httpx.Client(timeout=httpx.Timeout(30, connect=3), limits=httpx.Limits(keepalive_expiry=120))
        self.llm_ready = True

    def _url(self, path: str) -> str:
        return self.config["server_url"].rstrip("/") + path

    def _headers(self) -> dict:
        key = self.config.api_key()
        return {"Authorization": f"Bearer {key}"} if key else {}

    def check(self) -> dict:
        """Is the server up, and may we use the LLM right now? Also warms the connection."""
        guard = self.config["llm_guard"]
        self.llm_ready = bool(self.config["llm_model"])
        try:
            if guard and self.llm_ready:
                base = self.config["server_url"].rstrip("/").removesuffix("/v1")
                r = self.http.get(base + "/running", headers=self._headers(), timeout=3)
                self.llm_ready = r.is_success and any(
                    m.get("model") == guard and m.get("state") == "ready" for m in r.json().get("running", []))
            else:
                r = self.http.get(self._url("/models"), headers=self._headers(), timeout=3)
            if r.status_code in (401, 403):
                self.config.forget_key()
                return {"ok": False, "message": "The server rejected the API key"}
            return {"ok": r.is_success, "llm": self.llm_ready, "message": "" if r.is_success else f"The server answered {r.status_code}"}
        except httpx.HTTPError:
            self.llm_ready = False
            return {"ok": False, "unreachable": True, "message": "Can't reach the speech server"}

    def models(self) -> list[str]:
        r = self.http.get(self._url("/models"), headers=self._headers(), timeout=5)
        r.raise_for_status()
        return sorted(m["id"] for m in r.json()["data"])

    def transcribe(self, pcm: bytes) -> str:
        if len(pcm) < audio.RATE * 2 * 0.2:
            return ""
        wav = audio.wav_bytes(pcm)
        for attempt in (1, 2):
            try:
                r = self.http.post(self._url("/audio/transcriptions"), headers=self._headers(),
                                   data={"model": self.config["stt_model"], "response_format": "json"},
                                   files={"file": ("speech.wav", wav, "audio/wav")})
            except httpx.TimeoutException:
                raise ServerError("The speech server took too long") from None
            except httpx.HTTPError:
                if attempt == 1:
                    continue  # a kept-alive connection that went stale
                raise ServerError("Can't reach the speech server") from None
            if r.status_code in (401, 403):
                self.config.forget_key()
                if attempt == 1:
                    continue
                raise ServerError("The server rejected the API key")
            if not r.is_success:
                raise ServerError(f"Speech-to-text failed ({r.status_code})")
            t = str(r.json().get("text", "")).strip()
            return "" if text.re.fullmatch(r"\W*(blank_audio|silence|no speech|music)?\W*", t, text.re.I) else t
        return ""

    def polish(self, raw: str, category: str, style: str, words: list[str], before: str = "") -> str | None:
        """Cleaned text, or None when the LLM is unavailable, slow or produced something suspicious."""
        limit = len(raw.split()) * 3 + 80
        body = {"model": self.config["llm_model"], "messages": text.messages(raw, category, style, words, before),
                "temperature": 0, "max_tokens": limit, "stream": True}
        out: list[str] = []
        begun = time.monotonic()
        # A busy GPU queues us. Give up if nothing arrives in 3 s, or if the whole reply drags on.
        deadline = begun + 4 + limit / 40
        try:
            with self.http.stream("POST", self._url("/chat/completions"), headers=self._headers(), json=body,
                                  timeout=httpx.Timeout(3, connect=2)) as r:
                if not r.is_success:
                    return None
                for line in r.iter_lines():
                    if time.monotonic() > deadline:
                        return None
                    if not line.startswith("data:") or line.endswith("[DONE]"):
                        continue
                    choice = (json.loads(line[5:]).get("choices") or [{}])[0]
                    out.append((choice.get("delta") or {}).get("content") or "")
                    if choice.get("finish_reason") == "length":
                        return None
        except (httpx.HTTPError, ValueError):
            return None
        clean = text.tidy("".join(out))
        return clean if text.plausible(raw, clean, words) else None
