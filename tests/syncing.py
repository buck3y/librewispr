"""For the tests of sync: the real server as a program of its own, and devices that each have their own folder."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from sotto.config import Config
from sotto.items import Styles
from sotto.sealed import phrase_of
from sotto.store import Store
from sotto.sync import ComeIn, LetIn, Sync

HERE = Path(__file__).parents[1]


class RealServer:
    def __init__(self, folder: Path, **settings):
        self.folder, self.settings, self.port = folder, settings, 0
        self.start()

    def env(self) -> dict:
        return {**os.environ, "PYTHONPATH": str(HERE / "server"), "SOTTO_DATA": str(self.folder), "SOTTO_PORT": str(self.port), "SOTTO_HOST": "127.0.0.1", **self.settings}

    def start(self) -> None:
        self.log = open(self.folder.with_suffix(".log"), "ab+")
        self.proc = subprocess.Popen([sys.executable, "-m", "sotto_server"], env=self.env(), stdout=subprocess.PIPE, stderr=self.log)
        self.port = int(re.search(rb"port (\d+)", self.proc.stdout.readline())[1])
        self.url = f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        self.proc.terminate()
        self.proc.wait(10)
        self.proc.stdout.close()
        self.log.close()

    def run(self, *args: str, **kw) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "sotto_server", *args], env=self.env(), capture_output=True, check=kw.pop("check", True), **kw)

    def invite(self) -> str:
        return re.search(rb"[0-9A-Z]{5}(-[0-9A-Z]{5}){3}", self.run("invite").stdout)[0].decode()


class Device:
    def __init__(self, folder: Path, name: str):
        self.folder, self.name = folder / name, name
        self.folder.mkdir(exist_ok=True)
        self.config, self.store = Config(self.folder / "config.json"), Store(self.folder / "sotto.db")
        self.notices: list[str] = []
        self.sync = Sync(self.folder, Styles(self.config), self.notices.append)

    def again(self) -> None:
        """As if Sotto was closed and opened."""
        self.sync.items.db.close()
        self.sync = Sync(self.folder, Styles(self.config), self.notices.append)

    def round(self) -> None:
        self.sync.round()
        self.store._personal = None

    def say(self, words: str, folder: str = "") -> None:
        self.store.add(words.lower(), words, "ghostty", 3, 500, True, True, folder)
        time.sleep(0.002)

    def new_phrase(self) -> str:
        words = phrase_of(os.urandom(16))
        self.sync.new_phrase(words)
        return words

    # what can be seen on it
    def words(self) -> dict:
        return {w["word"]: w["sounds"] for w in self.store.words()}

    def snippets(self) -> dict:
        return {s["trigger"]: s["text"] for s in self.store.snippets()}

    def said(self) -> list[str]:
        return [h["text"] for h in self.store.history()]


def let_in(there: Device, new: Device, by_link: bool = True) -> tuple[str, str]:
    from sotto.sync import read_link
    host = LetIn(there.sync, by_link)
    if by_link:
        link = read_link(host.link)
        guest = ComeIn(new.sync, link["server"], link["room"], new.name, link["key"])
    else:
        guest = ComeIn(new.sync, there.sync.server.address, host.code.lower(), new.name)
    for _ in range(4):
        host.look()
        guest.look()
    assert host.stage == guest.stage == "check"
    numbers = host.number, guest.number
    host.yes()
    guest.yes()
    for _ in range(4):
        guest.look()
        host.look() if host.stage != "done" else None
        if guest.stage == "done":
            break
    assert host.stage == guest.stage == "done"
    return numbers


def settle(*devices: Device) -> None:
    for _ in range(3):
        for d in devices:
            d.round()


def directly(server, folder: Path):
    """The same server without a network or limits, for tests that ask it thousands of things."""
    import io
    import json
    sys.path.insert(0, str(HERE / "server"))
    from sotto_server import api, store

    from sotto import sync
    app = api.Server(store.Store(folder))
    app.members = app.strangers = app.signups = type("Free", (), {"take": lambda *a: None})()

    def call(self, method, path, body=None, **query):
        raw, status = json.dumps(body).encode() if body is not None else b"", []
        env = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "&".join(f"{k}={v}" for k, v in query.items()), "CONTENT_LENGTH": str(len(raw)), "wsgi.input": io.BytesIO(raw),
               "HTTP_HOST": "localhost", "HTTP_AUTHORIZATION": f"Bearer {self.token}"}
        got = json.loads(b"".join(app(env, lambda s, h: status.append(int(s[:3])))))
        if call.lose():
            raise sync.Trouble("lost", "offline")
        if status[0] != 200:
            raise sync.Trouble(got["error"], got["error"])
        return got
    call.lose = lambda: False
    call.app = app
    return call
