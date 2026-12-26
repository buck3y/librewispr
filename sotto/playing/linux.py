"""Linux: PulseAudio, or PipeWire speaking its language. A stream of one app can be recorded by itself."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

_ENV = {**os.environ, "LC_ALL": "C"}  # events in English, and points in the numbers of the JSON
_RAW = ["parecord", "--raw", "--rate=16000", "--channels=1", "--format=s16le", "--latency-msec=40", "--client-name=LibreWispr"]


def available() -> bool:
    return bool(shutil.which("parecord"))


def permission() -> str:
    return ""


def ask_permission() -> None:
    pass


def _list(what: str) -> list[dict] | None:
    """None if the sound system doesn't answer. That is something else than nothing."""
    try:
        r = subprocess.run(["pactl", "-f", "json", "list", what], capture_output=True, text=True, timeout=3, env=_ENV)
        return None if r.returncode else json.loads(r.stdout or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _streams() -> list[dict] | None:
    """What is being played, with everything known about the programs behind it. Some of that is only in the list of clients."""
    clients, streams = _list("clients"), _list("sink-inputs")
    if clients is None or streams is None:
        return None
    clients = {str(c.get("index")): c.get("properties", {}) for c in clients}
    return [{**s, "properties": {**clients.get(str(s.get("client")), {}), **s.get("properties", {})}} for s in streams]


def _parents(pid: int) -> list[int]:
    out: list[int] = []
    while pid > 1 and pid not in out:
        out.append(pid)
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return out


def choose(streams: list[dict], pid: int, name: str, parents: Callable[[int], list[int]] = _parents) -> list[int]:
    """Which of the streams being played belong to this app. Browsers play from a child of the process that owns the window. In a sandbox the
    numbers mean something else, so the app's name counts too."""
    plain = re.sub(r"\W|_", "", name.lower())

    def mine(s: dict) -> bool:
        p = s.get("properties", {})
        if pid and any(pid in parents(int(p.get(k) or 0)) for k in ("application.process.id", "pipewire.sec.pid")):
            return True
        names = (re.sub(r"\W|_", "", str(p.get(k, "")).lower()) for k in ("application.process.binary", "application.name", "application.id"))
        return len(plain) > 2 and any(len(n) > 2 and (n in plain or plain in n) for n in names)
    return [s["index"] for s in streams if mine(s)]


def mic_in_use() -> bool:
    ours, sources = str(os.getpid()), {s["index"]: s["name"] for s in _list("sources") or []}
    return any(not sources.get(s.get("source"), "").endswith(".monitor") and s.get("properties", {}).get("application.name") != "LibreWispr"
               and s.get("properties", {}).get("application.process.id") != ours and not s.get("corked") for s in _list("source-outputs") or [])


def speakers() -> str:
    """The speakers in use, or "" if they are muted already or no other program plays anything."""
    try:
        name = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=3, env=_ENV).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""
    here = next((s for s in _list("sinks") or [] if s.get("name") == name), None)
    if not here or here.get("mute"):
        return ""
    playing = [s for s in _streams() or [] if not s.get("corked") and not s.get("mute")]
    return name if {s["index"] for s in playing} - set(choose(playing, os.getpid(), "LibreWispr")) else ""


def mute(speakers: str, on: bool) -> None:
    try:
        if subprocess.run(["pactl", "set-sink-mute", speakers, str(int(on))], capture_output=True, timeout=3, env=_ENV).returncode:
            raise OSError("these speakers aren't there")
    except subprocess.TimeoutExpired as e:
        raise OSError("the sound system doesn't answer") from e


class _Stream(threading.Thread):
    def __init__(self, which: str, lane, ended: Callable[[], None]):
        super().__init__(name="sotto-playing", daemon=True)
        self._proc = subprocess.Popen([*_RAW, which], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        self._lane, self._ended = lane, ended
        self.start()

    def run(self) -> None:
        while data := self._proc.stdout.read1(4096):
            self._lane.put(data)
        self._proc.wait()
        self._lane.over = True
        self._ended()

    def stop(self) -> None:
        if self._proc.poll() is None:
            self._proc.terminate()


class Playing:
    def __init__(self, pid: int = 0, name: str = "", window: int = 0):
        self.pid, self.name = pid, name
        self.alone = False
        self._streams: dict[int, _Stream] = {}  # by the number of what is recorded; -1 is everything
        self._news, self._stopped = threading.Event(), False
        self._events: subprocess.Popen | None = None

    def start(self, new_lane: Callable) -> None:
        self._new_lane = new_lane
        threading.Thread(target=self._follow, name="sotto-streams", daemon=True).start()
        if self.pid or self.name:
            threading.Thread(target=self._listen, name="sotto-streams-news", daemon=True).start()

    def _listen(self) -> None:
        """Streams come and go: a browser opens a new one every time a video goes on after a pause."""
        while not self._stopped:
            try:
                self._events = subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True, env=_ENV)
            except OSError:
                return
            if self._stopped:
                self._events.terminate()
            for line in self._events.stdout:
                if "sink-input" in line and "'change'" not in line:
                    self._news.set()
            self._events.wait()
            time.sleep(1)  # the sound system has been started again. What happened meanwhile, nobody has told
            threading.Timer(1, self._news.set).start()

    def _follow(self) -> None:
        while not self._stopped:
            self._news.clear()
            streams = _streams() if self.pid or self.name else []
            mine = choose(streams or [], self.pid, self.name)
            self.alone = self.alone or bool(mine)  # once heard, silence means that it's silent
            want = {-1} if not self.alone else {*mine} if streams is not None else set(self._streams)  # no answer: what is being recorded goes on
            for n in want - set(self._streams):
                try:
                    self._streams[n] = _Stream("--device=@DEFAULT_MONITOR@" if n < 0 else f"--monitor-stream={n}", self._new_lane(), lambda n=n: self._over(n))
                except OSError:
                    pass
            if -1 in self._streams and -1 not in want:
                time.sleep(0.3)  # the new one takes a moment to start: better a word twice than a word lost
            for n in [n for n in self._streams if n not in want]:
                self._streams.pop(n).stop()
            self._news.wait(None if streams is not None and (self._streams or self.alone) else 2)
        for s in list(self._streams.values()):
            s.stop()

    def _over(self, n: int) -> None:
        if self._streams.pop(n, None):  # it ended by itself: the app closed it, or it moved to other speakers
            threading.Timer(0.3, self._news.set).start()

    def stop(self) -> None:
        self._stopped = True
        self._news.set()
        if self._events:
            self._events.terminate()
