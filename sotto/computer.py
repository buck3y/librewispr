"""What this computer has, and how long the models take on it. docs/models.md says how a model is chosen from that.

Which graphics chip there is, only its driver knows, and some drivers crash or never answer. So a program of its own asks it, and nothing waits for that."""
from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from .system import FROZEN, MAC, WINDOWS, memory_gb

ASK_S = 15          # a driver gets this long to answer. Usually it's a tenth of a second
SLOW_MS = 1000      # who waits longer than this for a sentence is told about a faster model
CLEARLY = 0.7       # another model has to take less than this share of the time to be worth a word, and then be under a second or at least twice as fast
SAMPLE = Path(__file__).parent / "data" / "sample.wav"
SAID = "Could you send me the notes from this morning? I'd like to read them before we meet again on Thursday afternoon."
# For the clean-up: always another one, because the engine remembers what it was asked last.
SPOKEN = ("um so I think we uh start at nine no wait ten and then we have lunch together", "so can we uh meet on tuesday no wait wednesday at three thirty in the afternoon",
          "um please tell her that the uh package arrives on monday no sorry on friday morning", "I uh looked at the second page and um it needs a new picture and a shorter title")


# --- the graphics chip ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Graphics:
    name: str
    own: bool   # has memory of its own
    gb: float   # that memory, or the computer's
    good: bool  # likely to run a speech model faster than the processor does


_known: Graphics | None = None
_asked = threading.Event()


def graphics() -> Graphics | None:
    """The best graphics chip, as far as it's known by now. Never waits."""
    if MAC:  # Metal comes with the system. There are no speech models for the graphics chips of Intel Macs
        return Graphics("Apple silicon", False, memory_gb(), True) if platform.machine() == "arm64" else None
    return _known


def ask() -> Graphics | None:
    """Find out, and wait for it. One that crashes its driver, or doesn't answer, is no use for models either."""
    global _known
    if not MAC and not _asked.is_set():
        _known = best(_question())
        _asked.set()
    return graphics()


def best(found: list[dict]) -> Graphics | None:
    """One with memory of its own comes first, because the engine takes that too."""
    able = []
    for f in found:
        if f["kind"] not in (1, 2) or f["version"] < (1, 2) or not f["halves"]:  # built in or a card. Everything else is the processor in disguise, or a virtual machine's
            continue
        own = f["kind"] == 2
        gb = f["gb"] if own else memory_gb()
        able.append(Graphics(f["name"], own, gb, gb >= 2.8 if own else f["dots"]))
    return max(able, key=lambda g: (g.good, g.own, g.gb), default=None)


def _program(path: str) -> list[str]:
    return [sys.executable, *([] if FROZEN else ["-m", "sotto"]), "graphics", path]


def _question() -> list[dict]:
    """Ask Vulkan, in a program of its own. It answers in a file, because on Windows a program without a window has no output."""
    fd, path = tempfile.mkstemp(prefix="librewispr-")
    os.close(fd)
    try:
        quiet = {"creationflags": 0x08000000} if WINDOWS else {}
        p = subprocess.Popen(_program(path), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **quiet)
        try:
            if p.wait(ASK_S):
                return []
        except subprocess.TimeoutExpired:
            p.kill()  # and don't wait for the end of it: stuck in a driver, there may be none
            return []
        return [{**f, "version": tuple(f["version"])} for f in json.loads(Path(path).read_text(encoding="utf-8"))]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    finally:
        with suppress(OSError):
            os.unlink(path)


def answer(path: str) -> int:
    """`librewispr graphics FILE`: that program. Started by ask(), never by hand."""
    if WINDOWS:
        ctypes.windll.kernel32.SetErrorMode(0x3)  # a driver that crashes does so without a window about it
    Path(path).write_text(json.dumps(_vulkan()), encoding="utf-8")
    return 0


def _vulkan() -> list[dict]:
    try:
        vk = ctypes.CDLL("vulkan-1.dll" if WINDOWS else "libvulkan.so.1")
    except OSError:
        return []
    P = ctypes.c_void_p

    def make(kind: int, size: int, then=None):
        """One of Vulkan's structures: which one it is, a pointer to the next, and its content, still empty."""
        room = ctypes.create_string_buffer(size)
        struct.pack_into("=IxxxxQ", room, 0, kind, ctypes.addressof(then) if then else 0)
        return room
    app = make(0, 48)
    struct.pack_into("=I", app, 44, 1 << 22 | 3 << 12)  # Vulkan 1.3
    create = make(1, 64)
    struct.pack_into("=Q", create, 24, ctypes.addressof(app))
    instance = P()
    if vk.vkCreateInstance(create, None, ctypes.byref(instance)):
        return []
    n = ctypes.c_uint32()
    vk.vkEnumeratePhysicalDevices(instance, ctypes.byref(n), None)
    devices = (P * n.value)()
    vk.vkEnumeratePhysicalDevices(instance, ctypes.byref(n), devices)
    out = []
    for d in devices[:n.value]:
        about = ctypes.create_string_buffer(2048)
        vk.vkGetPhysicalDeviceProperties(P(d), about)
        api, _, _, _, kind = struct.unpack_from("=5I", about)
        version, halves, dots = (api >> 22 & 0x7F, api >> 12 & 0x3FF), False, False
        if version >= (1, 2):
            sixteen = make(1000083000, 64)  # numbers of 16 bits, without which llama.cpp does nothing
            vk.vkGetPhysicalDeviceFeatures2(P(d), make(1000059000, 512, sixteen))
            halves = bool(struct.unpack_from("=I", sixteen, 16)[0])
        if version >= (1, 3):
            quick = make(1000280001, 256)  # many small numbers multiplied at once. Built-in chips that can are from about 2020 or later
            vk.vkGetPhysicalDeviceProperties2(P(d), make(1000059001, 2048, quick))
            dots = bool(struct.unpack_from("=I", quick, 16 + 4 * 4)[0])
        memory = ctypes.create_string_buffer(1024)
        vk.vkGetPhysicalDeviceMemoryProperties(P(d), memory)
        heaps = [struct.unpack_from("=QI", memory, 264 + 16 * i) for i in range(min(16, struct.unpack_from("=I", memory, 260)[0]))]
        out.append({"name": about.raw[20:276].split(b"\0")[0].decode("utf-8", "replace"), "kind": kind, "version": version, "halves": halves, "dots": dots,
                    "gb": round(max((size for size, flags in heaps if flags & 1), default=0) / 2**30, 1)})
    return out


# --- how long the models take ---------------------------------------------------------------------------

# ms for the sample on the laptop in docs/models.md: with its graphics chip, and with its processor. Only for guessing how much faster a model would be that isn't here yet.
USUAL = {"cohere-2b": (470, 3600), "cohere-nano": (200, 710), "cohere": (0, 450), "parakeet-en": (0, 330), "ribbon": (0, 320), "parakeet-v3": (0, 330), "parakeet-small": (0, 120),
         "text-edit-2b": (790, 2570), "text-edit-0.8b": (450, 1080)}


def usual(name: str) -> int:
    """With whatever would run it here."""
    from . import locallm
    chip = graphics()
    return USUAL[name][0] if USUAL[name][0] and chip and chip.good and name not in locallm.ON_PROCESSOR else USUAL[name][1]


class Taken(Exception):
    """Somebody has begun to talk, and needs the computer."""


def heard_right(heard: str) -> bool:
    """Is it the sample, apart from a word or two? A graphics driver can also calculate wrongly, and then something else comes out."""
    said, got = (re.findall(r"\w+", t.lower()) for t in (SAID, heard))
    return SequenceMatcher(None, said, got, autojunk=False).ratio() > 0.75


class Stopwatch:
    """Has each model hear the sample, or tidy up a sentence, three times. The one that is in memory anyway is used as it is, and any other goes again afterwards."""

    def __init__(self, client, busy: Callable[[], bool]):
        self.client, self._busy, self._halted, self._own = client, busy, False, None
        self.emptied = False  # models that were in memory had to make room

    def halt(self) -> None:
        """At once, also in the middle of loading a model."""
        self._halted = True
        self.client.hurry()
        if own := self._own:
            own.close()

    def _check(self) -> bool:
        if self._halted or self._busy():
            raise Taken
        return True

    def time(self, name: str) -> dict | None:
        """{"ms": 0 if it doesn't work, "processor": is it better off without the graphics chip}, or None if somebody came in between."""
        from . import locallm
        try:
            ms, right, processor = self._run(name)
            chip = graphics() if name in locallm._ALL else None
            if chip and (not right or processor or ms > USUAL[name][0] * 2):  # does it do better the other way? One that isn't far behind that laptop's graphics chip beats any processor
                self._room(23)
                other = self._run(name, not processor)
                if other[2] != processor and other[1] and (not right or other[0] < ms * (0.8 if other[2] else 1.25)):  # with nothing in it, the graphics chip: then the processor is free for others
                    ms, right, processor = other
            return {"ms": ms if right else 0, "processor": bool(chip) and processor}
        except Taken:
            return None

    def _run(self, name: str, processor: bool | None = None) -> tuple[int, bool, bool]:
        """ms, whether the words were right, and whether the processor did it."""
        from . import localstt
        speech = name in localstt.MODELS
        try:
            return (self._hear if speech else self._tidy)(name, processor)
        except (localstt.SpeechError, OSError):
            self._check()  # it was ended for somebody who talks
            return 0, False, bool(processor)
        finally:
            own, self._own = self._own, None
            if own:
                own.close()

    def _room(self, gb: float) -> None:
        """With less memory than this, not two of them at once."""
        if memory_gb() < gb:
            self.emptied = True
            for model in (self.client.local, self.client.local_quick, self.client.local_llm):
                model.stop()

    def _three(self, once: Callable[[int], bool]) -> tuple[int, bool]:
        """`once` says whether the words were right."""
        self._check()
        once(0)  # the first time, everything is still being set up
        took, good = [], True
        for n in (1, 2, 3):
            self._check()
            begun = time.perf_counter()  # on Windows, the other clock only moves every 16 ms
            good = once(n) and good
            took.append((time.perf_counter() - begun) * 1000)
            if took[0] > 8000:  # that says enough
                break
        self._check()
        return round(min(took)), good  # other programs only ever make it slower

    def _hear(self, name: str, processor: bool | None) -> tuple[int, bool, bool]:
        from . import localstt
        with wave.open(str(SAMPLE)) as f:
            pcm = f.readframes(f.getnframes())
        ear = next((e for e in (self.client.local, self.client.local_quick) if processor is None and e.has(name)), None)
        if not ear:
            self._room(15.5)
            ear = self._own = localstt.Recognizer(processor)
            self._check()

        def once(_: int) -> bool:
            got = ear.peek(name, pcm, "en", False, "", self._check)  # which stops for somebody who talks
            if got is None:
                raise Taken
            return heard_right(got)
        return (*self._three(once), ear.on_processor)

    def _tidy(self, name: str, processor: bool | None) -> tuple[int, bool, bool]:
        from . import locallm, text
        server = self.client.local_llm if processor is None and self.client.local_llm.running and self.client.local_llm.name == name else None
        if not server:
            self._room(15.5)
            server = self._own = locallm.LocalServer(processor=processor)
            self._check()
        if not server.ensure(name):
            self._check()
            return 0, False, bool(processor)

        def once(n: int) -> bool:
            asked = self.client._body(text.tuned_messages(SPOKEN[n], "other", "formal", []), 80, False, "http://127.0.0.1", "local")
            _, out = self.client._stream(asked, 80, first=60, local=server)
            return bool(out) and text.plausible(SPOKEN[n], text.tidy(out))
        return (*self._three(once), server.on_processor)
