"""Clean-up on this computer: a small model trained for dictation, run by llama.cpp's own server.

Both are downloaded when the user asks for them, checked against the checksums below, and kept next to the speech
models. The server listens on this computer only, behind a random key, and ends after a while without use."""
from __future__ import annotations

import os
import platform
import secrets
import shutil
import socket
import subprocess
import tarfile
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import httpx

from .localstt import DownloadError, _fetch, _Stopped, root
from .system import LINUX, MAC, WINDOWS

_HF = "https://huggingface.co/OpenWhispr/"
MODELS = {
    "text-edit-2b": {
        "label": "Text Edit 2B", "detail": "The best balance of quality and speed.", "mb": 1274,
        "url": _HF + "openwhispr-text-edit-2b-GGUF/resolve/c4bd05d030210d4da0389a15e17e991e0d932c1b/openwhispr-text-edit-2b-v1-Q4_K_M.gguf",
        "sha256": "2e5df29a27a68d005b2fc32cc65c879f36b0f3cedf1d38f2e82bc838b6723f98"},
    "text-edit-0.8b": {
        "label": "Text Edit 0.8B", "detail": "Smaller and faster, for computers with 8 GB of memory or less.", "mb": 529,
        "url": _HF + "openwhispr-text-edit-0.8b-GGUF/resolve/10d3c105d746f24f3ea7e18b151fef77ef62a39b/openwhispr-text-edit-0.8b-v1-Q4_K_M.gguf",
        "sha256": "ff8c0e370a6be9cc4e0cc7937fe2cc14a3257a657d73e72c688e6de5248733a2"},
}
_BUILD = "b12110"
_RUNTIMES = {  # each can use the graphics chip and falls back to the processor
    "linux-x86_64": ("ubuntu-vulkan-x64.tar.gz", "a5d741940956ec62e8783aee7e5a4c7c761af867d6f027c3277a51e1a3ac59b0", 35),
    "mac-arm64": ("macos-arm64.tar.gz", "4f5b8de12e0b9516658ca6a5764c6ffb3d7c659c3dd538556b1413c7b4050662", 16),
    "mac-x86_64": ("macos-x64.tar.gz", "c8094268b6bf62f4998f0e45656fd9f5e2d4afb6b1cd0044d761db64be1dd47d", 12),
    "windows-x86_64": ("win-vulkan-x64.zip", "9732a5e48887ca54d0bfe4af4324dc85fd56cd8cda19b52df3542fa6ebe6874f", 37),
}
IDLE_S = 1800


def _runtime() -> tuple[str, str, int] | None:
    machine = {"amd64": "x86_64", "aarch64": "arm64"}.get(platform.machine().lower(), platform.machine().lower())
    return _RUNTIMES.get(f"{'mac' if MAC else 'windows' if WINDOWS else 'linux'}-{machine}")


def available() -> bool:
    return _runtime() is not None


def _engine() -> Path | None:
    name = "llama-server.exe" if WINDOWS else "llama-server"
    return next((root() / f"llama-{_BUILD}").glob(f"**/{name}"), None)


def _file(name: str) -> Path:
    return root() / MODELS[name]["url"].rsplit("/", 1)[1]


def installed(name: str) -> bool:
    return name in MODELS and _file(name).exists() and _engine() is not None


def remove(name: str) -> None:
    _file(name).unlink(missing_ok=True)


def download(name: str, progress: Callable[[float, str], None], stopped: Callable[[], bool] = lambda: False) -> None:
    m, runtime = MODELS[name], _runtime()
    if not runtime:
        raise DownloadError("There's no version for this kind of computer yet")
    asset, sha, mb = runtime
    root().mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root()).free < (m["mb"] + mb) * 1_500_000:
        raise DownloadError(f"Not enough disk space. This needs about {(m['mb'] + mb) * 3 // 2000 + 1} GB free")
    done = 0

    def step(n: int) -> None:
        nonlocal done
        done += n
        progress(min(0.99, done / ((m["mb"] + mb) * 1_000_000)), "Downloading")

    try:
        if not _engine():
            packed = root() / f"llama-{_BUILD}-bin-{asset}"
            _fetch(f"https://github.com/ggml-org/llama.cpp/releases/download/{_BUILD}/{packed.name}", packed, sha, step, stopped)
            tmp = root() / f"llama-{_BUILD}.new"
            shutil.rmtree(tmp, ignore_errors=True)
            if asset.endswith(".zip"):
                with zipfile.ZipFile(packed) as z:
                    z.extractall(tmp)
            else:
                with tarfile.open(packed) as t:
                    t.extractall(tmp, filter="data")
            shutil.rmtree(root() / f"llama-{_BUILD}", ignore_errors=True)
            tmp.rename(root() / f"llama-{_BUILD}")
            packed.unlink()
        if not _file(name).exists():
            _fetch(m["url"], _file(name), m["sha256"], step, stopped)
    except _Stopped:
        return
    progress(1.0, "Ready")


class LocalServer:
    """llama-server, started when it's needed. Safe to call from several threads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._idle: threading.Timer | None = None
        self._cpu_only = False
        self._ready = threading.Event()
        self.name = ""
        self.url = ""
        self.key = ""

    def _launch(self, name: str) -> bool:
        engine = _engine()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.key, self.url, self.name = secrets.token_urlsafe(24), f"http://127.0.0.1:{port}/v1", name
        cmd = [str(engine), "--model", str(_file(name)), "--host", "127.0.0.1", "--port", str(port), "--ctx-size", "8192", "--parallel", "1",
               "--jinja", "--threads", str(max(2, min(8, (os.cpu_count() or 4) // 2))),
               "--spec-type", "ngram-cache", "--spec-draft-n-max", "32"]  # clean-up mostly copies, so guess ahead from the input
        cmd += ["--device", "none"] if self._cpu_only else ["--n-gpu-layers", "99"]
        env = {**os.environ, "LLAMA_API_KEY": self.key}
        if LINUX:
            env["LD_LIBRARY_PATH"] = str(engine.parent)
        quiet = {"creationflags": 0x08000000} if WINDOWS else {}
        self._proc = subprocess.Popen(cmd, env=env, cwd=engine.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **quiet)
        end = time.monotonic() + 60
        while time.monotonic() < end and self._proc.poll() is None:
            try:
                if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).is_success:
                    self._ready.set()
                    return True
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        self._end()
        return False

    def _end(self) -> None:
        if self._proc:
            self._proc.kill()
            self._proc.wait()
        self._proc = None
        self._ready.clear()

    def ready(self, name: str, wait: float) -> bool:
        """Like ensure(), but gives up waiting after a while. The start-up carries on, so the next try finds it ready."""
        if self._ready.is_set() and self.name == name and self.running:
            return self.ensure(name)
        threading.Thread(target=self.ensure, args=(name,), daemon=True).start()
        return self._ready.wait(wait) and self.name == name

    def ensure(self, name: str) -> bool:
        """Have `name` running and ready. False if it can't be."""
        with self._lock:
            if self._idle:
                self._idle.cancel()
            self._idle = threading.Timer(IDLE_S, self.stop)
            self._idle.daemon = True
            self._idle.start()
            if self._proc and self._proc.poll() is None and self.name == name:
                return True
            self._end()
            if not installed(name):
                return False
            try:
                if self._launch(name):
                    return True
                if not self._cpu_only:  # some graphics drivers crash it
                    self._cpu_only = True
                    return self._launch(name)
            except OSError:
                pass
            return False

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def stop(self) -> None:
        with self._lock:
            self._end()
