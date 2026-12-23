"""Speech-to-text inside the app: NVIDIA Parakeet through sherpa-onnx, on the CPU."""
from __future__ import annotations

import hashlib
import os
import shutil
import tarfile
import threading
from collections.abc import Callable
from pathlib import Path

import httpx
import numpy as np

from .config import DATA_DIR

_BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
MODELS = {
    "parakeet-v3": {
        "label": "Parakeet v3", "detail": "Most accurate. 25 European languages, picked up automatically.", "mb": 488,
        "file": "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
        "sha256": "a2bc508667e1016024d4a335627c1f3d866a0b9e70a2279fed299b18e756e3d1"},
    "parakeet-small": {
        "label": "Parakeet small", "detail": "For older or low-memory computers. English only.", "mb": 108,
        "file": "sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000-int8",
        "sha256": "f628312e9fdf8686374cb01a69425c41732529d540860311f16f37cbc32cfe9b"},
}


class DownloadError(Exception):
    """Message is shown to the user."""


def root() -> Path:
    return Path(os.environ.get("SOTTO_MODELS", DATA_DIR / "models"))


def folder(name: str) -> Path:
    return root() / MODELS[name]["file"]


def installed(name: str) -> bool:
    return name in MODELS and (folder(name) / "tokens.txt").exists()


def remove(name: str) -> None:
    shutil.rmtree(folder(name), ignore_errors=True)


def download(name: str, progress: Callable[[float, str], None], stopped: Callable[[], bool] = lambda: False) -> None:
    """Fetch, verify and unpack a model. Interrupted downloads carry on where they stopped."""
    m = MODELS[name]
    root().mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root()).free < m["mb"] * 3_000_000:
        raise DownloadError(f"Not enough disk space. This needs about {m['mb'] * 3 // 1000 + 1} GB free")
    part = root() / (m["file"] + ".part")
    try:
        have = part.stat().st_size if part.exists() else 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        with httpx.stream("GET", _BASE + m["file"] + ".tar.bz2", headers=headers, follow_redirects=True, timeout=30) as r:
            if r.status_code != 416:  # 416: the file was already complete
                r.raise_for_status()
                if r.status_code != 206:
                    have = 0
                total = have + int(r.headers.get("content-length", 0)) or m["mb"] * 1_000_000
                with open(part, "ab" if have else "wb") as f:
                    for chunk in r.iter_bytes(1 << 18):
                        if stopped():
                            return
                        f.write(chunk)
                        have += len(chunk)
                        progress(0.9 * have / total, "Downloading")
    except httpx.HTTPError:
        raise DownloadError("The download was interrupted. Try again to carry on") from None
    progress(0.9, "Checking")
    with open(part, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != m["sha256"]:
        part.unlink()
        raise DownloadError("The download was damaged. Please try again")
    progress(0.92, "Unpacking")
    tmp = root() / (m["file"] + ".unpacking")
    shutil.rmtree(tmp, ignore_errors=True)
    with tarfile.open(part, "r:bz2") as t:
        t.extractall(tmp, filter="data")
    remove(name)
    (tmp / m["file"]).rename(folder(name))
    shutil.rmtree(tmp, ignore_errors=True)
    part.unlink()
    progress(1.0, "Ready")


class Recognizer:
    """Loads a model on first use and keeps it in memory. Safe to call from several threads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._name = ""
        self._rec = None

    def load(self, name: str) -> None:
        with self._lock:
            self._load(name)

    def _load(self, name: str) -> None:
        if self._name == name:
            return
        import sherpa_onnx
        d = folder(name)

        def find(part: str) -> str:
            return str(next(iter(sorted(d.glob(f"{part}*.onnx")))))
        self._rec = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=find("encoder"), decoder=find("decoder"), joiner=find("joiner"), tokens=str(d / "tokens.txt"),
            model_type="nemo_transducer", num_threads=max(2, min(6, (os.cpu_count() or 4) // 2)))
        self._name = name

    def transcribe(self, name: str, pcm: bytes) -> str:
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        with self._lock:
            self._load(name)
            s = self._rec.create_stream()
            s.accept_waveform(16000, samples)
            self._rec.decode_stream(s)
            return s.result.text.strip()
