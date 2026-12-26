"""`librewispr serve`: this computer's models for other programs and computers, behind the API that OpenAI made common.

A strong computer at home can listen for a thin laptop, and anything with a field for an "OpenAI-compatible" address can use LibreWispr's models:
Home Assistant, Open WebUI, note apps, or LibreWispr itself on another machine. Nothing that is sent is kept or logged."""
from __future__ import annotations

import argparse
import hmac
import io
import json
import os
import re
import secrets
import select
import socket
import socketserver
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

from . import __version__, audio, locallm, localstt
from .config import DATA_DIR

PORT = 8645
MOST = 200 << 20  # bytes in one request: several hours of compressed speech
_HOME = {"127.0.0.1", "localhost", "::1"}


def form(kind: str, body: bytes) -> dict[str, bytes]:
    """The fields of a multipart form. A file is only its bytes: the name a client gives it is nobody's business."""
    m = re.search(r'boundary="?([^";,]+)"?', kind)
    out: dict[str, bytes] = {}
    if not m:
        return out
    for part in (b"\r\n" + body).split(b"\r\n--" + m[1].encode())[1:-1]:
        head, _, value = part.partition(b"\r\n\r\n")
        if name := re.search(rb'\bname=(?:"([^"]*)"|([^\s;]+))', head):
            out[(name[1] or name[2] or b"").decode("utf-8", "replace")] = value
    return out


class Models:
    """The models that are downloaded here, loaded when somebody asks and gone again after a while."""

    def __init__(self):
        self.speech, self.small, self.big = localstt.Recognizer(), locallm.LocalServer(), locallm.LocalServer()
        self.busy = {self.small: threading.Lock(), self.big: threading.Lock()}  # each answers one after the other: a second model would end the first one mid-sentence

    @staticmethod
    def listening() -> list[str]:
        return [m for m in localstt.MODELS if localstt.installed(m)]

    @staticmethod
    def writing() -> list[str]:
        return [m for m in (*locallm.MODELS, *locallm.NOTES_MODELS) if locallm.installed(m)]

    def hear(self, model: str, sound: bytes, language: str, gone=lambda: False) -> list[dict]:
        out = []
        for start, pcm in audio.pieces(audio.FileSource(io.BytesIO(sound))):
            if gone():
                raise ConnectionAbortedError
            if words := " ".join(self.speech.transcribe(model, pcm, language).split()):
                out.append({"start": round(start, 2), "end": round(start + len(pcm) / (audio.RATE * 2), 2), "text": words})
        return out

    @contextmanager
    def writer(self, model: str):
        server = self.big if model in locallm.NOTES_MODELS else self.small
        with self.busy[server]:
            yield server if server.ensure(model) else None

    def close(self) -> None:
        for m in (self.speech, self.small, self.big):
            m.close()


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version = f"LibreWispr/{__version__}", "", "HTTP/1.1"
    timeout = 120  # a client that says nothing
    models: Models
    key = ""
    _read = False

    def log_message(self, *a):
        pass

    def _json(self, code: int, value) -> None:
        self._send(code, json.dumps(value, ensure_ascii=False).encode(), "application/json")

    def _send(self, code: int, body: bytes, kind: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _no(self, code: int, why: str) -> None:
        if not self._read:  # hanging up on somebody who is still talking would lose them this answer
            left = self.headers.get("Content-Length", "")
            left = int(left) if left.isdigit() and int(left) <= MOST else 0
            while left > 0 and (got := self.rfile.read(min(left, 1 << 16))):
                left -= len(got)
        self.close_connection = True
        self._json(code, {"error": {"message": why, "type": "invalid_request_error"}})

    def _may(self) -> bool:
        """With a key: whoever has it. Without one: only programs on this computer, and no web page that got a browser to ask for it."""
        if self.key:
            given = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
            if hmac.compare_digest(given.encode(), self.key.encode()):
                return True
            self._no(401, "Wrong or missing API key")
            return False
        host = re.sub(r":\d+$", "", self.headers.get("Host", "")).strip("[]")
        if host not in _HOME or self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site"):
            self._no(403, "Only for programs on this computer. Start `librewispr serve` with a key to use it from elsewhere")
            return False
        return True

    def do_GET(self) -> None:
        self._read = False
        path = self.path.partition("?")[0].rstrip("/")
        if path == "/health":
            return self._json(200, {"status": "ok"})
        if not self._may():
            return None
        if path != "/v1/models":
            return self._no(404, "There's nothing here. Try /v1/models")
        return self._json(200, {"object": "list", "data": [{"id": m, "object": "model", "created": 0, "owned_by": "sotto"} for m in (*self.models.listening(), *self.models.writing())]})

    def do_POST(self) -> None:
        self._read = False  # one connection can bring several requests
        if not self._may():
            return None
        path = self.path.partition("?")[0].rstrip("/")
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._no(411, "Say how long the request is, with Content-Length")
        if size > MOST or size < 0:
            return self._no(413, f"At most {MOST >> 20} MB")
        if path not in ("/v1/audio/transcriptions", "/v1/chat/completions"):
            return self._no(404, "LibreWispr answers /v1/audio/transcriptions, /v1/chat/completions and /v1/models")
        body, self._read = self.rfile.read(size), True
        return self._hear(body) if path.endswith("transcriptions") else self._write(body)

    def _hear(self, body: bytes) -> None:
        fields = form(self.headers.get("Content-Type", ""), body)
        said = {k: v.decode("utf-8", "replace").strip() for k, v in fields.items() if k != "file"}
        there = self.models.listening()
        if "file" not in fields:
            return self._no(400, "Send the sound as a form field named file")
        if not there:
            return self._no(503, "No speech model is downloaded on that computer")
        model = said.get("model", "")
        model = model if model in there else there[0]  # many programs can only say "whisper-1"
        kind = said.get("response_format") or "json"
        if kind not in ("json", "text", "verbose_json"):
            return self._no(400, "response_format can be json, text or verbose_json")
        language = said.get("language", "")
        if language and not re.fullmatch(r"[a-z]{2,3}", language):
            return self._no(400, "language is two letters, like en")
        try:
            parts = self.models.hear(model, fields["file"], language, self._gone)
        except RuntimeError as e:
            return self._no(400, str(e))
        except localstt.SpeechError as e:
            return self._no(500, str(e))
        words = " ".join(p["text"] for p in parts)
        if kind == "text":
            return self._send(200, (words + "\n").encode(), "text/plain; charset=utf-8")
        more = {"task": "transcribe", "language": language, "duration": parts[-1]["end"] if parts else 0, "segments": [{"id": i, **p} for i, p in enumerate(parts)]} if kind == "verbose_json" else {}
        return self._json(200, {"text": words, **more})

    def _gone(self) -> bool:
        """Has the other side hung up? An hour of sound shouldn't be worked through for nobody."""
        try:
            return bool(select.select([self.connection], [], [], 0)[0]) and not self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return True

    def _write(self, body: bytes) -> None:
        try:
            model = json.loads(body)["model"]
        except (ValueError, KeyError, TypeError):
            return self._no(400, "Send JSON with a model")
        if model not in self.models.writing():
            return self._no(404, f"That model isn't downloaded here. There is: {', '.join(self.models.writing()) or 'none'}")
        with self.models.writer(model) as s:
            return self._pass_on(s, body) if s else self._no(503, "The model couldn't start")

    def _pass_on(self, s: locallm.LocalServer, body: bytes) -> None:
        begun = False
        try:
            with httpx.stream("POST", f"{s.url}/chat/completions", content=body, headers={"Authorization": f"Bearer {s.key}", "Content-Type": "application/json"}, timeout=httpx.Timeout(300, connect=5), trust_env=False) as r:
                self.close_connection = begun = True  # its end is the end of the answer
                self.send_response(r.status_code)
                self.send_header("Content-Type", r.headers.get("content-type", "application/json"))
                self.send_header("Connection", "close")
                self.end_headers()
                for chunk in r.iter_bytes():
                    self.wfile.write(chunk)
                    self.wfile.flush()
        except httpx.HTTPError:
            if not begun:
                self._no(502, "The model stopped working")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows that would let two programs share the port

    def server_bind(self) -> None:
        """Without asking what this computer is called, as Python's own does. Nobody needs that here, and on a Mac the answer can take half a minute."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exc_info()[1], (OSError, TimeoutError)):  # somebody hung up
            super().handle_error(request, client_address)


def _key() -> str:
    """One key for this computer, made the first time and readable only by the user."""
    if key := os.environ.get("SOTTO_SERVE_KEY", "").strip():
        return key
    path = DATA_DIR / "serve.key"
    try:
        if key := path.read_text().strip():
            return key
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = "sotto-" + secrets.token_urlsafe(24)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(key + "\n")
    return key


def _fetch(name: str) -> None:
    kind = localstt if name in localstt.MODELS else locallm
    if kind.installed(name):
        return
    shown = [-1]

    def progress(share: float, stage: str) -> None:
        if (now := int(share * 20)) != shown[0]:
            shown[0] = now
            print(f"{name}: {stage.lower()}, {now * 5}%", file=sys.stderr, flush=True)
    kind.download(name, progress, lambda: False)


def _address() -> str:
    """This computer's address in the home network. Nothing is sent to find it out."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "THIS-COMPUTER"


def serve(args: list[str]) -> int:
    ask = argparse.ArgumentParser(prog="librewispr serve", description="This computer's models for other programs, with the API that OpenAI made common.")
    ask.add_argument("--lan", action="store_true", help="also for other computers in the network, with a key")
    ask.add_argument("--host", default="", help=argparse.SUPPRESS)
    ask.add_argument("--port", type=int, default=PORT, help=f"default {PORT}")
    ask.add_argument("--get", action="append", default=[], metavar="MODEL", choices=[*localstt.MODELS, *locallm.MODELS, *locallm.NOTES_MODELS], help="download a model first; can be repeated")
    a = ask.parse_args(args)
    host = a.host or ("0.0.0.0" if a.lan else "127.0.0.1")
    try:
        for name in a.get:
            _fetch(name)
    except localstt.DownloadError as e:
        print(e, file=sys.stderr)
        return 1
    models = Models()
    if not models.listening() and not models.writing():
        print(f"There are no models on this computer yet. Download one in LibreWispr, or start with: librewispr serve --get {'parakeet-en' if 'parakeet-en' in localstt.available() else localstt.available()[0]}", file=sys.stderr)
        return 1
    handler = type("Handler", (Handler,), {"models": models, "key": "" if host in _HOME else _key()})
    try:
        server = Server((host, a.port), handler)
    except OSError as e:
        print(f"Can't use port {a.port}: {e.strerror}", file=sys.stderr)
        return 1
    print(f"Address:  http://{'127.0.0.1' if host in _HOME else _address()}:{server.server_port}/v1")
    print(f"API key:  {handler.key or 'none needed on this computer'}")
    print(f"Models:   {', '.join([*models.listening(), *models.writing()])}")
    print("Ctrl+C stops it.", flush=True)
    threading.Thread(target=_warm, args=(models,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
        models.close()
    return 0


def _warm(models: Models) -> None:
    """Have the first speech model ready before the first question."""
    time.sleep(0.2)
    if there := models.listening():
        try:
            models.speech.transcribe(there[0], bytes(audio.RATE), "")
        except localstt.SpeechError:
            pass
