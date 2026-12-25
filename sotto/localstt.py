"""Speech-to-text on this computer's processor: Cohere Transcribe or NVIDIA Parakeet."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from importlib.util import find_spec
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Listener
from pathlib import Path

import httpx
import numpy as np

from . import audio, computer, line
from .config import DATA_DIR
from .system import FROZEN, WINDOWS, memory_gb

# Pinned to exact versions: "files" are fetched one by one from a fixed Hugging Face commit, "archive" is one .tar.bz2.
MODELS = {
    "cohere-2b": {
        "label": "Cohere Transcribe, full size", "detail": "The most accurate by far. 14 languages. For Macs with Apple silicon, and computers with a graphics chip and 16 GB of memory.",
        "mb": 2266, "engine": "llama"},  # its files are listed in locallm.py, whose engine runs it
    "cohere-nano": {
        "label": "Cohere Nano", "detail": "The fastest with a graphics chip, and nearly as accurate. 14 languages.", "mb": 473, "engine": "llama"},
    "cohere": {
        "label": "Cohere Transcribe", "detail": "Accurate, and runs on any fairly recent computer. 14 languages.", "mb": 954,
        "folder": "sherpa-onnx-cohere-transcribe-2.0-nano-int8",
        "base": "https://huggingface.co/csukuangfj/sherpa-onnx-cohere-transcribe-2.0-nano-int8/resolve/e8087fbfca7657daa7b26e19b91f4c4ce4f366ac/",
        "files": {"cohere-encoder.int8.onnx": "7625f9d004119645e2060e4838ac89eeece62b7908d69b210a4d33af56723104",
                  "cohere-decoder.int8.onnx": "2cf352c3c11f894d5bee528a5adbaa66751dd541655996085e3fb0d7a52ed706",
                  "tokens.txt": "21ab6cd6f8e45f78021764f2e904e66434ff3a82508463a7f0a218eada320899"}},
    "parakeet-en": {
        "label": "Parakeet Unified", "detail": "Good for computers without a graphics chip, and nearly as accurate. English only.", "mb": 663,
        "folder": "sherpa-onnx-nemo-parakeet-unified-en-0.6b-int8-non-streaming",
        "base": "https://huggingface.co/csukuangfj2/sherpa-onnx-nemo-parakeet-unified-en-0.6b-int8-non-streaming/resolve/8c3a10fb13408c7a7054f6898958bf1c64a8d6c7/",
        "files": {"encoder.int8.onnx": "6716910b7a0833997fec7a410494c995d70124001a0e9b66d6370d6aced577e0",
                  "decoder.int8.onnx": "a5e223392c90e75f8144cdb5eb95af7625db389e39edef2bd1a9c872b3298fe6",
                  "joiner.int8.onnx": "869f43f7d24595c55581ad3bf249a935fb8a71389fbdaa7504b9f46f93140f8a",
                  "tokens.txt": "dc0b4584ab2e4ddbf888425c076c61b736e7356a015250db7d307e6f1a8188ff"}},
    "ribbon": {
        "label": "Ribbon 1", "detail": "25 European languages, picked up automatically. Good with technical words.", "mb": 508,
        "folder": "sherpa-onnx-ribbon-1-int8",
        "archive": "https://huggingface.co/OpenWhispr/ribbon-1/resolve/54e728bc1eaa755c71c825240fd751088f534d08/onnx/sherpa-onnx-ribbon-1-int8.tar.bz2",
        "sha256": "fddc7856f0d0bba14ce162963c0cb56001d0f1358c6fb56eb475161bf5e1c39c"},
    "parakeet-v3": {
        "label": "Parakeet v3", "detail": "An earlier choice for the same languages.", "mb": 672, "retired": True,
        "folder": "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
        "base": "https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/resolve/47ae16ffe8296c615b38407145d645adf5f9e8c0/",
        "files": {"encoder.int8.onnx": "269c3819b33395c9a85b68afa6378d76cb52ccb2f38cb9e657285c23e0a1ebe8",
                  "decoder.int8.onnx": "0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5",
                  "joiner.int8.onnx": "cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98",
                  "tokens.txt": "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d"}},
    "parakeet-small": {
        "label": "Parakeet small", "detail": "For older or low-memory computers. English only.", "mb": 108,
        "folder": "sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000-int8",
        "archive": "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000-int8.tar.bz2",
        "sha256": "f628312e9fdf8686374cb01a69425c41732529d540860311f16f37cbc32cfe9b"},
}
# Which languages they know. Cohere's are listed once more in cohere.py, which can't be read everywhere.
COHERE = ("ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh")
RIBBON = ("bg", "cs", "da", "de", "el", "en", "es", "et", "fi", "fr", "hr", "hu", "it", "lt", "lv", "mt", "nl", "pl", "pt", "ro", "ru", "sk", "sl", "sv", "uk")
LANGUAGES = {"ar": "Arabic", "bg": "Bulgarian", "zh": "Chinese", "hr": "Croatian", "cs": "Czech", "da": "Danish", "nl": "Dutch", "en": "English", "et": "Estonian", "fi": "Finnish", "fr": "French",
             "de": "German", "el": "Greek", "hu": "Hungarian", "it": "Italian", "ja": "Japanese", "ko": "Korean", "lv": "Latvian", "lt": "Lithuanian", "mt": "Maltese", "pl": "Polish", "pt": "Portuguese",
             "ro": "Romanian", "ru": "Russian", "sk": "Slovak", "sl": "Slovenian", "es": "Spanish", "sv": "Swedish", "uk": "Ukrainian", "vi": "Vietnamese"}
# Not for speech: tells voices apart in long recordings. What runs it is in speakers.py.
SPEAKERS = {"speakers": {
    "label": "Tell speakers apart", "detail": "Shows who said what in long recordings, on this computer. For up to eight people.", "mb": 83,
    "folder": "nemotron-3-diarization-q4",
    "base": "https://huggingface.co/onnx-community/Nemotron-3-Diarization-ONNX/resolve/353b6f8ad2cac3580e982d7fbdf0a010786b0406/onnx/",
    "files": {"model_q4.onnx_data": "4513ed877d7cb83944bcb27c747221a7180e03f790d1c703e50af01792b7b8f4",
              "model_q4.onnx": "3e5e93dfd8289770343c402079d36034faa4a2eac260f66115f85ba9a2de41b2"}}}
AT_ONCE_MS = 900    # for the six seconds of the sample. A large model that is this quick also hears short dictations to the end, because it mishears less
KEEPS_UP_MS = 3000  # a large model that takes longer still has a lot to hear when somebody stops talking
IDLE_S = 12 * 3600 if memory_gb() >= 15.5 else 1800  # as in locallm.py: only where memory is short is it given back after half an hour of quiet


class DownloadError(Exception):
    """Message is shown to the user."""


def root() -> Path:
    return Path(os.environ.get("SOTTO_MODELS", DATA_DIR / "models"))


def folder(name: str) -> Path:
    return root() / (MODELS.get(name) or SPEAKERS[name])["folder"]


def available() -> list[str]:
    """Models that can run here. ONNX Runtime no longer supports Intel Macs, which rules Cohere out there."""
    from . import locallm
    return [m for m in MODELS if (m != "cohere" or find_spec("onnxruntime")) and (not _llama(m) or locallm.available(m))
            and (not MODELS[m].get("retired") or installed(m))]


def _llama(name: str) -> bool:
    return MODELS.get(name, {}).get("engine") == "llama"


def installed(name: str) -> bool:
    if _llama(name):
        from . import locallm
        return locallm.installed(name)
    if name in SPEAKERS:
        return bool(find_spec("onnxruntime")) and all((folder(name) / f).exists() for f in SPEAKERS[name]["files"])
    return name in MODELS and (folder(name) / "tokens.txt").exists()


def remove(name: str) -> None:
    if _llama(name):
        from . import locallm
        return locallm.remove(name)
    shutil.rmtree(folder(name), ignore_errors=True)


def system_language() -> str:
    """The one this computer is set to, as "en" or "de"."""
    from PySide6.QtCore import QLocale
    name = QLocale.system().name().partition("_")[0].lower()
    return "en" if name in ("c", "posix", "") else name


def knows(name: str, language: str) -> bool:
    return language in (COHERE if name.startswith("cohere") else RIBBON if name in ("ribbon", "parakeet-v3") else ("en",))


def together(name: str) -> tuple[str, ...]:
    """The models behind one choice, in the order in which they are fetched. Next to the large one, a quick one hears the last words, and dictation works as soon as that is there."""
    from . import locallm
    return (locallm.QUICK, name) if name == locallm.SPEECH and locallm.ROOMY else (name,)


def missing(name: str) -> list[str]:
    return [m for m in together(name) if not installed(m)]


def label(name: str) -> str:
    return ", with ".join(MODELS[m]["label"] for m in reversed(together(name)))


def recommended(language: str = "", times: dict[str, int] | None = None) -> str:
    """The best fit for this computer and the language somebody speaks, or else the one it is set to. times: how long the models took here, once that has been measured."""
    language = language or system_language()
    name = _suits(language)
    return times and faster(name, language, times, whole=True) or name


def _suits(language: str) -> str:
    """Going by what the computer has. docs/models.md has the table behind this."""
    can, chip = available(), computer.graphics()
    if language in RIBBON and language not in COHERE:
        return "ribbon"
    if chip and chip.good and "cohere-2b" in can:
        return "cohere-2b" if len(together("cohere-2b")) > 1 and chip.gb >= 5.5 else "cohere-nano"  # 3 GB for the two, 2 for the clean-up
    if "cohere" in can and ((os.cpu_count() or 0) >= 8 or language in COHERE and language not in RIBBON):  # slowly is better than not at all
        return "cohere"
    return "parakeet-en" if language == "en" else "ribbon"


class Pace:
    """How quick the large model is at this moment. While other programs use the graphics chip, the same computer takes three times as long, and it's better to know that beforehand."""

    def __init__(self):
        self.sample_ms = 450  # for the six seconds of the sample, while nothing else is going on. best.py has measured it
        self._slower, self._at = 1.0, 0.0

    def _usual(self, seconds: float) -> float:
        return self.sample_ms / 1000 * (0.35 + 0.108 * seconds)

    @property
    def _now(self) -> float:
        """How many times as long as usual. What was a while ago counts less."""
        return 1 + (self._slower - 1) * 0.5 ** ((time.monotonic() - self._at) / 30)

    def expects(self, seconds: float) -> float:
        return self._usual(seconds) * self._now

    def took(self, seconds: float, needed: float) -> None:
        self._slower, self._at = (self._now + min(6.0, max(0.7, needed / self._usual(seconds)))) / 2, time.monotonic()


def short_s(times: dict[str, int]) -> int:
    """Of two models, the large one hears dictations up to so many seconds by itself. Most are shorter than eight. Where it's slow, only a few words."""
    from . import locallm
    return 8 if times.get(locallm.SPEECH, 0) <= AT_ONCE_MS else 3


def _last(name: str, times: dict[str, int], whole: bool) -> str:
    """Whom somebody waits for with this choice. Of two, it's the quick one, unless the large one is just as good as done, or doesn't keep up."""
    quick, took = together(name)[0], times.get(name, 0)
    return quick if (whole or installed(quick)) and (not took or AT_ONCE_MS < took < KEEPS_UP_MS) else name


def wait(name: str, times: dict[str, int], whole: bool = False) -> int:
    """How many ms somebody waits for a sentence, or 0 if that hasn't been measured. whole: with everything that belongs to this choice, also if some of it isn't here yet."""
    last = _last(name, times, whole)
    return times.get(last) or whole and round(times.get(name, 0) * computer.usual(last) / computer.usual(name)) or 0


def faster(name: str, language: str, times: dict[str, int], whole: bool = False) -> str:
    """If somebody waits long with this one: the most accurate model that would be clearly faster here, or "". One that isn't here yet is judged by how it compares on another computer."""
    from . import locallm
    now, last, chip = wait(name, times, whole), _last(name, times, whole), computer.graphics()
    if now <= computer.SLOW_MS:
        return ""

    def takes(m: str) -> float:
        return times.get(m) or computer.usual(m) * now / computer.usual(last)
    return next((m for m in available() if m not in (name, locallm.SPEECH) and not MODELS[m].get("retired") and knows(m, language)
                 and (times.get(m) or not _llama(m) or chip and chip.good and m not in locallm.ON_PROCESSOR) and takes(m) < min(now * computer.CLEARLY, max(now / 2, computer.SLOW_MS))), "")


def most_accurate(language: str) -> str:
    """The first in the list that knows the language: it's in that order."""
    return next((m for m in available() if knows(m, language or system_language())), "")


class _Stopped(Exception):
    pass


def _fetch(url: str, to: Path, sha256: str, step: Callable[[int], None], stopped: Callable[[], bool]) -> None:
    """Download one file, carrying on where an earlier attempt stopped, and check it."""
    part = to.with_name(to.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    try:
        with httpx.stream("GET", url, headers={"Range": f"bytes={have}-"} if have else {}, follow_redirects=True, timeout=30) as r:
            if r.status_code != 416:  # 416: nothing left to fetch
                r.raise_for_status()
                if r.status_code != 206:
                    have = 0
                step(have)
                with open(part, "ab" if have else "wb") as f:
                    for chunk in r.iter_bytes(1 << 18):
                        if stopped():
                            raise _Stopped
                        f.write(chunk)
                        step(len(chunk))
    except httpx.HTTPError:
        raise DownloadError("The download was interrupted. Try again to carry on") from None
    with open(part, "rb") as f:
        good = hashlib.file_digest(f, "sha256").hexdigest() == sha256
    if not good:
        part.unlink()
        raise DownloadError("The download was damaged. Please try again")
    part.replace(to)


def download(name: str, progress: Callable[[float, str], None], stopped: Callable[[], bool] = lambda: False) -> None:
    """Fetch, verify and put a model in place."""
    m = MODELS.get(name) or SPEAKERS[name]
    if _llama(name):
        from . import locallm
        return locallm.download(name, progress, stopped)
    root().mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root()).free < m["mb"] * 3_000_000:
        raise DownloadError(f"Not enough disk space. This needs about {m['mb'] * 3 // 1000 + 1} GB free")
    done = 0

    def step(n: int) -> None:
        nonlocal done
        done += n
        progress(min(0.99, done / (m["mb"] * 1_000_000)), "Downloading")

    tmp = root() / (m["folder"] + ".new")
    try:
        if "archive" in m:
            packed = root() / (m["folder"] + ".tar.bz2")
            _fetch(m["archive"], packed, m["sha256"], step, stopped)
            progress(0.99, "Unpacking")
            shutil.rmtree(tmp, ignore_errors=True)
            with tarfile.open(packed, "r:bz2") as t:
                t.extractall(tmp, filter="data")
            packed.unlink()
            ready = tmp / m["folder"]
        else:
            tmp.mkdir(exist_ok=True)
            for f, sha in m["files"].items():
                if (tmp / f).exists():  # finished in an earlier attempt
                    step((tmp / f).stat().st_size)
                else:
                    _fetch(m["base"] + f, tmp / f, sha, step, stopped)
            ready = tmp
    except _Stopped:
        return
    remove(name)
    ready.rename(folder(name))
    shutil.rmtree(tmp, ignore_errors=True)
    progress(1.0, "Ready")


class SpeechError(Exception):
    """The speech process failed. Message is shown to the user."""


_STOP = b"stop"


class _Look:
    """Listening to what somebody has said so far. Once more was said, nobody needs it any more."""
    over = False


class Recognizer:
    """Runs a model in a helper process, started when first needed and ended after a while without use.

    A process of its own gives back every byte when it ends, can't take the app down with it, and keeps the
    keyboard hook responsive while the processor is busy."""

    def __init__(self, processor: bool | None = None):
        """processor: as for locallm.LocalServer."""
        self._processor, self._has = processor, ""
        self._lock = threading.Lock()
        self._sending, self._peeking = threading.Lock(), False
        self._proc: subprocess.Popen | None = None
        self._pipe = None
        self._idle: threading.Timer | None = None
        self._big = None  # llama.cpp's server, for the models it runs
        self._looks: set[_Look] = set()  # those it's busy with
        self._here = threading.local()   # this thread's own
        self._closed = False
        self._door = None  # where the helper knocks while it's starting

    def _start(self) -> None:
        if self._closed:
            raise SpeechError("LibreWispr is closing")
        key = os.urandom(24)
        with Listener(authkey=key) as door:
            self._door = door.address
            env = {**os.environ, "SOTTO_WORKER": json.dumps([door.address, key.hex(), os.getpid()]), "SOTTO_MODELS": str(root())}
            quiet = {"creationflags": 0x08000000} if WINDOWS else {}
            cmd = [sys.executable, "worker"] if FROZEN else [sys.executable, "-m", "sotto", "worker"]
            self._proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **quiet)
            # accept() has no timeout of its own; if the helper dies at once, knock on the door ourselves.
            watch = threading.Timer(30, self._unblock, [door.address])
            watch.daemon = True
            watch.start()
            try:
                self._pipe = door.accept()
            except (OSError, EOFError, AuthenticationError):
                self._end()
                raise SpeechError("The speech model couldn't start") from None
            finally:
                self._door = None
                watch.cancel()

    @staticmethod
    def _unblock(address) -> None:
        try:
            Client(address, authkey=b"no").close()
        except (OSError, EOFError, AuthenticationError):
            pass

    def _end(self) -> None:
        if self._pipe:
            self._pipe.close()
        if self._proc:
            self._proc.kill()
            self._proc.wait()
        self._proc = self._pipe = None

    def _leave(self) -> None:
        """Nobody has used the helper for a while. The larger models have a clock of their own."""
        with self._lock:
            self._end()

    def stop(self) -> None:
        self._leave()
        if self._big:
            self._big.stop()

    def close(self) -> None:
        """LibreWispr is quitting. Whatever is being listened to is still on disk, so don't wait for it."""
        self._closed = True
        if proc := self._proc:
            proc.kill()
        if self._door:  # it's being started right now: stop waiting for it
            self._unblock(self._door)
        if self._big:
            self._big.close()
        self.stop()

    def has(self, name: str) -> bool:
        """Is this model in memory?"""
        return bool(self._big and self._big.running and self._big.name == name) if _llama(name) else self._has == name and self._proc is not None and self._proc.poll() is None

    def loaded(self, name: str) -> bool:
        """And can it answer at once? For llama.cpp's models."""
        return bool(self._big and self._big.loaded and self._big.name == name)

    @property
    def on_processor(self) -> bool:
        """What it used last, if that was one of llama.cpp's models."""
        return bool(self._big and self._big.on_processor)

    def _engine(self):
        from . import locallm
        with self._sending:  # two threads may come at once, and there must be only one
            if not self._big:
                self._big = locallm.LocalServer(IDLE_S, self._processor)
                self._big.first = self._get_going
        return self._big

    def _get_going(self) -> None:
        """Half a second of next to nothing: the first time, graphics chips need a few seconds, and nobody should have to wait for those."""
        hush = (np.random.default_rng(1).normal(size=audio.RATE // 2) * 20).astype("<i2").tobytes()
        self._here.over = None
        with suppress(httpx.HTTPError, ValueError, KeyError):
            self._transcribe(self._big, self._big.name, hush, "")

    def _server(self, name: str):
        big = self._engine()
        if self._proc:  # the smaller model isn't needed next to it
            with self._lock:
                self._end()
        if not big.ensure(name):
            raise SpeechError("The speech model couldn't start")
        return big

    def _listen(self, name: str, pcm: bytes, language: str, over: Callable[[], bool] | None = None) -> str:
        """Always the whole piece, from its first word. Going on from the words that were heard while it was still being spoken saves a tenth of a second,
        and keeps whatever was misheard then, or says a word twice where it goes on. As soon as nobody needs it any more (`over`), it raises line.TakenBack."""
        out, self._here.over = [], over
        for piece in audio.short(pcm):
            for attempt in (1, 2):
                with self._engine().busy():
                    s = self._server(name)
                    try:
                        out.append(self._transcribe(s, name, piece, language))
                        break
                    except (httpx.HTTPError, ValueError, KeyError):
                        s.stop()
                        if attempt == 2 or self._closed:
                            raise SpeechError("The speech model stopped working") from None
        return " ".join(filter(None, out))

    def _transcribe(self, s, name: str, pcm: bytes, language: str) -> str:
        about = {"headers": {"Authorization": f"Bearer {s.key}"}, "files": {"file": ("speech.wav", audio.wav_bytes(pcm), "audio/wav")}}
        data = {"model": name, "response_format": "json", "temperature": "0", **({"language": language} if language else {})}
        over = getattr(self._here, "over", None)
        if not over:
            r = httpx.post(f"{s.url}/audio/transcriptions", **about, data=data, timeout=httpx.Timeout(120, connect=5), trust_env=False)
            r.raise_for_status()
            return str(r.json()["text"]).strip()
        # Word by word, although only all of them count: before each one, the server notices that somebody has hung up. Otherwise it would look once a second.
        for row in line.ask(httpx.Request("POST", f"{s.url}/audio/transcriptions", **about, data={**data, "stream": "true"}), 120, over):
            if (row := row.removeprefix(b"data: ")).startswith(b"{") and "text" in (said := json.loads(row)):
                return str(said["text"]).strip()
        raise ValueError("no words")

    def _ask(self, request: dict, pcm: bytes, wanted: Callable[[], bool] = lambda: True):
        if self._big and self._big.running:  # nor the other way round
            self._big.stop()
        with self._lock:
            if self._idle:
                self._idle.cancel()
            try:
                for attempt in (1, 2):
                    try:
                        if not self._proc or self._proc.poll() is not None:
                            self._end()
                            self._start()
                        self._has = request["model"]
                        with self._sending:  # so that `hurry` comes either before this question or after it
                            if not wanted():
                                return None
                            self._pipe.send_bytes(json.dumps(request).encode())
                            self._pipe.send_bytes(pcm or b"-")
                            self._peeking = bool(request.get("peek"))
                        try:
                            if not self._pipe.poll(120):
                                raise EOFError
                            answer = json.loads(self._pipe.recv_bytes())
                        finally:
                            with self._sending:
                                self._peeking = False
                        break
                    except (OSError, EOFError):
                        self._end()
                        if attempt == 2 or self._closed:
                            raise SpeechError("The speech model stopped working") from None
            finally:
                self._idle = threading.Timer(IDLE_S, self._leave)
                self._idle.daemon = True
                self._idle.start()
        if "error" in answer:
            raise SpeechError(answer["error"])
        return answer["text"]

    def load(self, name: str) -> None:
        if _llama(name):
            self._server(name)
        else:
            self._ask({"model": name}, b"")

    def transcribe(self, name: str, pcm: bytes, language: str = "", clean: bool = False, talk: str = "", over: Callable[[], bool] | None = None) -> str:
        """`talk`: the name of a piece that `peek` has heard the beginning of. `over`: tells the larger models that nobody needs the words any more. Then they stop, and there are none."""
        if _llama(name):
            with suppress(line.TakenBack):
                return self._listen(name, pcm, language, over)
            return ""
        return self._ask({"model": name, "language": language, "clean": clean, "talk": talk}, pcm)

    def peek(self, name: str, pcm: bytes, language: str, clean: bool, talk: str, wanted: Callable[[], bool]) -> str | None:
        """What has been said so far, while somebody is still speaking. None if it was stopped by `hurry`, or not `wanted` any more."""
        if _llama(name):
            look = _Look()
            with self._sending:  # so that `hurry` comes either before this look or after it
                if not wanted():
                    return None
                self._looks.add(look)
            try:
                return self._listen(name, pcm, language, lambda: look.over)
            except line.TakenBack:
                return None
            finally:
                with self._sending:
                    self._looks.discard(look)
        return self._ask({"model": name, "language": language, "clean": clean, "talk": talk, "peek": True}, pcm, wanted)

    def hurry(self) -> None:
        """Something more important is waiting: a peek that is running ends at once."""
        with self._sending, suppress(OSError, AttributeError):
            for look in self._looks:
                look.over = True
            if self._peeking:
                self._peeking = False
                self._pipe.send_bytes(_STOP)

    def tell(self, pcm: bytes, memory: str, last: int, pauses: bool = False) -> list:
        """Who speaks when in the next piece of a recording, and the memory to hand in with the piece after it. See speakers.py."""
        return self._ask({"model": "speakers", "memory": memory, "last": last, "pauses": pauses}, pcm)


# --- inside the helper process --------------------------------------------------------------------------

def _open(name: str) -> Callable:
    d, threads = folder(name), max(2, min(6, (os.cpu_count() or 4) // 2))  # more than six get in each other's way while the computer does other things
    if name == "cohere":
        from .cohere import Cohere
        return _drafting(Cohere(d, threads))
    if name in SPEAKERS:
        from .speakers import Speakers
        return Speakers(d, threads).tell
    import sherpa_onnx

    def find(part: str) -> str:
        return str(next(iter(sorted(d.glob(f"{part}*.onnx")))))
    rec = sherpa_onnx.OfflineRecognizer.from_transducer(encoder=find("encoder"), decoder=find("decoder"), joiner=find("joiner"),
                                                        tokens=str(d / "tokens.txt"), model_type="nemo_transducer", num_threads=threads)

    def run(samples: np.ndarray, _language: str, _clean: bool, _talk: str = "", _halt=None) -> str:
        s = rec.create_stream()
        s.accept_waveform(16000, samples)
        rec.decode_stream(s)
        return s.result.text.strip()
    return run


def _drafting(model) -> Callable:
    """Keeps what was heard so far in a piece that is still being spoken. The next time, only what is new has to be written."""
    said: dict[str, list[int]] = {}

    def run(samples: np.ndarray, language: str, clean: bool, talk: str = "", halt=None) -> str:
        draft = said.get(talk, []) if talk else []
        try:
            return model.transcribe(samples, language, clean, draft, halt)
        finally:
            if talk:
                said.clear()
                said[talk] = max(model.tokens, draft, key=len) if halt and halt.over else model.tokens
    return run


class _Watch:
    """Listens for "stop" while the model works on something that only might be needed."""

    def __init__(self, pipe):
        from .cohere import Halt
        self.halt, self._done = Halt(), threading.Event()
        self._thread = threading.Thread(target=self._look, args=(pipe,), daemon=True)
        self._thread.start()

    def _look(self, pipe) -> None:
        with suppress(OSError):
            while not self._done.wait(0.005):
                if pipe.poll(0):
                    return self.halt.now()

    def end(self) -> None:
        self._done.set()
        self._thread.join()


def worker() -> int:
    """`librewispr worker`: started by Recognizer, never by hand."""
    address, key, parent = json.loads(os.environ.pop("SOTTO_WORKER"))
    pipe = Client(address, authkey=bytes.fromhex(key))
    current, model = "", None
    while True:
        try:
            if (first := pipe.recv_bytes()) == _STOP:  # it was finished already
                continue
            request, pcm = json.loads(first), pipe.recv_bytes()
        except (EOFError, OSError):  # the app is gone
            return 0
        watch = None
        try:
            if request["model"] != current:
                model = None  # free the old one first
                model, current = _open(request["model"]), request["model"]
            text, samples = "", np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768 if len(pcm) > 1 else None
            if "language" in request:
                watch = _Watch(pipe) if request.get("peek") and current == "cohere" else None
                text = model(samples, request["language"], request["clean"], request.get("talk", ""), watch and watch.halt)
            elif "memory" in request:
                text = model(samples, request["memory"], request["last"], request["pauses"])
            answer = {"text": text}
        except StopIteration:
            answer = {"error": "The speech model is incomplete. Delete it and download it again"}
        except Exception as e:
            answer = {"text": None} if watch and watch.halt.over else {"error": f"The speech model failed: {type(e).__name__}"}
        if watch:
            watch.end()
        pipe.send_bytes(json.dumps(answer).encode())
