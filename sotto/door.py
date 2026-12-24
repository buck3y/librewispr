"""The socket: what `sotto` commands, coding agents and key bindings ask for. The protocol is described, and checked, in the CLI's project (docs/protocol.md).

A request {"do": "listen"} is answered by do_listen. Every do_… is on the list of what this Sotto can do, so a new one needs nothing but itself. Those about what is
kept, such as words and recordings, are in library.py.
Only programs run by the same user can reach this socket."""
from __future__ import annotations

import errno
import getpass
import itertools
import json
import os
import threading
import time
import wave
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from sotto_cli import places
from sotto_cli import project as names
from sotto_cli.wire import PROTOCOL

from . import audio, checkup, locallm, localstt, project, settings, text
from .capture import the_screen
from .client import ServerError
from .library import Library
from .shelf import moving

SOCKET = f"sotto-{getpass.getuser()}{os.environ.get('DISPLAY', '')}"  # one for each display
Reply = Callable[[dict], None]


class Door(QObject, Library):
    _said = Signal(int, str, bool)  # from any thread: who asked, the answer, and whether that was all
    _then = Signal(object)  # something to do on the interface's own thread, where the database belongs
    used = Signal()

    def __init__(self, core):
        super().__init__()
        self.core = core
        self.config, self.store, self.engine, self.notes, self.cards, self.client = core.config, core.store, core.engine, core.notes, core.cards, core.client
        self.can = sorted(n.removeprefix("do_") for n in dir(self) if n.startswith("do_"))
        self._asking: dict[int, QLocalSocket] = {}
        self._serial = itertools.count(1)
        self._released = 0.0
        self._said.connect(self._answer)
        self._then.connect(lambda do: do())
        self.server = QLocalServer()

    address = property(lambda s: s.server.fullServerName())

    def listen(self) -> None:
        QLocalServer.removeServer(SOCKET)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.listen(SOCKET)
        self.server.newConnection.connect(self._command)

    def _command(self) -> None:
        while c := self.server.nextPendingConnection():
            self._read(c)

    def _read(self, c: QLocalSocket) -> None:
        """A request ends with its line. It can come in pieces, and nothing here waits for them."""
        got = bytearray()

        def more() -> None:
            got.extend(c.readAll().data())
            if got and (not got.startswith(b"json") or got.endswith(b"\n")):
                c.readyRead.disconnect(more)
                self._carry_out(c, got.decode("utf-8", "replace").strip())
        c.readyRead.connect(more)
        c.disconnected.connect(c.deleteLater)
        more()

    def _carry_out(self, c: QLocalSocket, cmd: str) -> None:
        self.used.emit()
        if cmd.startswith("json\t"):
            return self._request(c, cmd[5:])
        if cmd.startswith("transcribe\t"):
            return self._transcribe(self._ask(c), cmd.split("\t", 1)[1])
        c.disconnectFromServer()
        if cmd.startswith(("press", "release")):
            return self._bound_key(*cmd.split(" ")[:2])
        fn = {"show": self.core.show, "toggle": self.engine.toggle, "cancel": self.engine.cancel, "record": self.notes.toggle, "paste": self.engine.pasteLast, "type": self.engine.typeLast, "words": self._reread, "quit": self.core.qt.quit}.get(cmd)
        if fn:
            fn()

    def _reread(self) -> None:
        """An older `sotto words` has written to the dictionary from outside."""
        self.store.reread()
        self.core.changed()

    def _bound_key(self, what: str, at: str = "") -> None:
        """`sotto press` and `sotto release`, run by a desktop's key bindings. Each is a program of its own, so after a quick tap
        the release can overtake the press. The time each one was started puts them back in order."""
        try:
            when = float(at or time.monotonic())
        except ValueError:
            return
        if what == "release":
            self._released = when
            self.engine._on_key("up", when)
        elif what == "press":
            self.engine._on_key("down", when)
            if self._released > when:
                self.engine._on_key("up", self._released)

    # --- answers ------------------------------------------------------------------------------------------------
    def _ask(self, c: QLocalSocket) -> int:
        key = next(self._serial)  # never used again, so a late answer can't reach somebody else
        self._asking[key] = c
        c.disconnected.connect(lambda: self._asking.pop(key, None))
        return key

    def _answer(self, key: int, answer: str, last: bool) -> None:
        if c := self._asking.get(key):
            c.write(answer.encode())
            c.flush()
            if last:
                del self._asking[key]
                c.disconnectFromServer()

    def _request(self, c: QLocalSocket, body: str) -> None:
        key = self._ask(c)

        def reply(answer: dict, last: bool = True) -> None:
            self._said.emit(key, json.dumps(answer, ensure_ascii=False) + "\n", last)
        reply.gone = c.disconnected.connect  # to be told when the one who asked hangs up
        try:
            q = json.loads(body)
            what = q.get("do")
            if what not in self.can:
                return reply({"error": "Sotto doesn't know that request", "unknown": what})
            getattr(self, f"do_{what}")(q, reply)
        except (AttributeError, ValueError, KeyError, TypeError):
            reply({"error": "That request wasn't understood"})

    def _later(self, reply: Reply, work: Callable[[], dict]) -> None:
        def run():
            try:
                reply(work())
            except (ServerError, localstt.DownloadError) as e:
                reply({"error": str(e)})
            except Exception as e:
                reply({"error": f"Something went wrong: {type(e).__name__}"})
        threading.Thread(target=run, daemon=True).start()

    def do_hello(self, q: dict, reply: Reply) -> None:
        reply({"protocol": PROTOCOL, "name": self.core.name, "version": self.core.version, "window": self.core.has_window, "can": self.can})

    # --- talking ------------------------------------------------------------------------------------------------
    def do_listen(self, q: dict, reply: Reply) -> None:
        if not self.engine.listen(str(q.get("folder", "")), reply):
            reply({"error": "The microphone is already in use"})

    def do_stop(self, q: dict, reply: Reply) -> None:
        self.engine.stop()
        reply({"text": ""})

    def do_cancel(self, q: dict, reply: Reply) -> None:
        self.engine.cancel(silent=True)
        reply({"text": ""})

    def do_type(self, q: dict, reply: Reply) -> None:
        """The last dictation again, key by key, for windows that take no paste."""
        self.engine.typeLast()
        reply({"text": ""})

    def do_record(self, q: dict, reply: Reply) -> None:
        notes, to = self.notes, str(q.get("to", ""))
        if q.get("stop"):
            was = notes.active
            notes.stop()
            return reply({"text": "Stopped"} if was else {"error": "Nothing is being recorded"})
        if notes.active and (to or q.get("slides")):
            to and notes.save_to(notes.current, to)
        elif notes.active:
            return reply({"error": "Already recording. Add --to to give it a file, or --stop to end it"})
        else:
            notes.start(to, str(q.get("kind", "")))
        if q.get("slides") and notes.active and not notes.watch_named(str(q["slides"])):
            return reply({"error": f"Recording, but there's no window called \"{q['slides']}\" to read slides from"})
        info = self.store.note(notes.current) if notes.active else None
        reply({"text": f"Recording to {info['file']}" if info["file"] else "Recording"} if info else {"error": "Can't open the microphone"})

    def _heard(self, pcm: bytes, personal, snippets: list[dict]) -> dict:
        """The same models, dictionary and clean-up as for a dictation. Runs in a thread, so what comes from the database is handed in."""
        self.client.check(warm=True)
        raw = self.client.transcribe(pcm)
        out = self.client.clean(raw, "other", "formal", personal)[0] if raw else ""
        return {"text": text.expand_snippets(out, snippets), "raw": raw}

    def do_transcribe(self, q: dict, reply: Reply) -> None:
        """Any audio or video file, of any length. The text comes piece by piece, as it is ready."""
        personal, snippets, stopped = self.store.personal(), self.store.snippets(), threading.Event()
        reply.gone(stopped.set)

        def work() -> dict:
            if not Path(str(q["path"])).is_file():
                return {"error": "No such file"}
            try:
                for start, pcm in audio.pieces(audio.FileSource(str(q["path"]))):
                    if stopped.is_set():
                        break
                    if got := self._heard(pcm, personal, snippets)["text"]:
                        reply({"at": round(start, 1), "said": got}, False)
            except RuntimeError as e:
                return {"error": str(e)}
            return {"text": ""}
        self._later(reply, work)

    def _transcribe(self, key: int, path: str) -> None:
        """The plain command: one short WAV file. Commands from before the protocol had a version cut longer ones into pieces themselves."""
        personal, snippets = self.store.personal(), self.store.snippets()

        def work() -> dict:
            try:
                with wave.open(path) as f:
                    if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (16000, 1, 2):
                        raise ValueError
                    pcm = f.readframes(f.getnframes())
            except (OSError, EOFError, ValueError, wave.Error):
                return {"error": "Needs a 16 kHz mono 16-bit WAV file"}
            return self._heard(pcm, personal, snippets)
        self._later(lambda answer: self._said.emit(key, json.dumps(answer), True), work)

    # --- taking notes of a window -------------------------------------------------------------------------------
    def do_windows(self, q: dict, reply: Reply) -> None:
        if not self.core.capture.sees:
            return reply({"error": "On this desktop, Sotto can't see other windows. It can still take notes of the sound"})
        reply({"windows": [{"id": w["id"], "app": w["app"], "title": w["title"]} for w in self.engine.desktop.windows()]})

    def do_capture(self, q: dict, reply: Reply) -> None:
        """With a window named, it starts at once. `choose` in the answer: several fit, and somebody has to say which."""
        capture, name = self.core.capture, str(q.get("window", "")).lower()
        if q.get("stop") or capture.running and not name and not q.get("id"):
            was = capture.running
            self.notes.stop() if was else None
            return reply({"text": "Stopped"} if was else {"error": "Nothing is being captured"})
        if self.notes.active:
            return reply({"error": "Already recording. Stop it first"})
        if q.get("screen"):
            said = capture.begin(target=the_screen(), kind=str(q.get("kind", "")), to=str(q.get("to", "")), clear=True)
            return reply({"text": said} if capture.running else {"error": said})
        if not capture.sees and (name or q.get("id")):
            return reply({"error": "On Wayland, Sotto can't see other windows. Leave the name out to take notes of the sound"})
        there = self.engine.desktop.windows() if capture.sees else []
        found = [w for w in there if w["id"] == q["id"]] if q.get("id") else [w for w in there if name in f"{w['title']} {w['app']}".lower()] if name else []
        if (name or q.get("id")) and not found:
            return reply({"error": f"There's no window called \"{q.get('window', '')}\"" if name else "That window is gone"})
        front = self.engine.desktop.focused() if q.get("typed") else None
        if front and front.get("terminal") and not found:  # the window in front is the terminal the command was typed in
            found = [w for w in there if w["id"] != front.get("window")]
            if not found:
                return reply({"error": "There's no other window. For everything on this screen: sotto capture --screen"})
        if len(found) > 1:
            if self.core.has_window:
                capture.choose([w["id"] for w in found])
                return reply({"text": "Click the window you mean"})
            return reply({"choose": [{"id": w["id"], "app": w["app"], "title": w["title"]} for w in found]})
        said = capture.begin(found[0]["id"] if found else 0, str(q.get("kind", "")), str(q.get("to", "")), clear=bool(name or q.get("id")))
        if capture.running and capture.offersModel and not self.core.has_window:
            said += f"\nTo write notes from it, Sotto needs a model once, {capture.modelSize}: sotto models get {capture.model}"
        reply({"text": said} if capture.running or capture.isOpen else {"error": said})

    # --- sync ---------------------------------------------------------------------------------------------------
    def do_sync(self, q: dict, reply: Reply) -> None:
        reply({"sync": self.core.devices.request(q)})

    # --- coding agents ------------------------------------------------------------------------------------------
    def do_session(self, q: dict, reply: Reply) -> None:
        """An agent says which folder it works in."""
        project.tell(str(q["id"]), str(q["folder"]), str(q.get("terminal", "")), q.get("names"), bool(q.get("ended")))
        reply({"text": ""})

    def do_hook(self, q: dict, reply: Reply) -> None:
        if w := q.pop("where", None):
            self.do_session(w, lambda answer: None)
            q["terminal"] = str(w.get("terminal", ""))

        def answer(got: dict) -> None:  # set aside, the hook stays connected for as long as the agent's own prompt is open
            reply(got, "later" not in got or bool(q.get("hides")))
        card = self.cards.news(q, answer)
        if not card:
            return reply({})
        reply.gone(lambda: self.cards.drop(card))
        reply({"card": True}, False)  # so that the agent knows it's worth waiting
        self.cards.settle(card)

    def do_ask_by_voice(self, q: dict, reply: Reply) -> None:
        aside = {"error": "The user set this question aside. Ask it in the conversation instead."}
        card = self.cards.news({**q, "event": "asks", "questions": [{"text": q["question"]}]}, lambda got: reply({"text": got["answers"][0]} if "answers" in got else aside))
        reply.gone(lambda: self.cards.drop(card))

    def do_recap(self, q: dict, reply: Reply) -> None:
        where, back = Path(str(q.get("folder", ""))).resolve(), max(1, int(q.get("back") or 1))

        def recap() -> None:
            found = self.store.sessions(str(names.top(where) or where))
            reply({"text": self.store.recap(found[back - 1])} if len(found) >= back else {"error": "Nothing has been dictated in this project yet"})
        self.core.devices.then(recap)  # the last session may have been on another device, a minute ago

    do_recall_session = do_recap

    # --- the folder with everything -------------------------------------------------------------------------------
    def do_folder(self, q: dict, reply: Reply) -> None:
        """`check`: read all of it again. `move`: to another place. `keep` or `forget`: what to do about things that were suddenly missing. `again`: make a new folder.
        `index`: make a new index from the folder, at the next start."""
        shelf = self.core.shelf
        if not shelf:
            return reply({"error": "There was no room to set it up, so Sotto still uses the old places. It tries again at the next start"})

        def job(mirror) -> dict:
            says = ""
            if q.get("move"):
                mirror.move(Path(str(q["move"])))
            elif q.get("keep") or q.get("forget"):
                names = [n for n in mirror.trouble if n in (str(q.get("keep") or q.get("forget")), *([n] if q.get("keep") == "all" or q.get("forget") == "all" else []))]
                for name in names:
                    mirror.decide(name, keep=bool(q.get("keep")))
                mirror.round(look=True, last=True)
            elif q.get("again"):
                mirror.again()
                mirror.round(look=True, last=True)
            elif q.get("index"):
                if not mirror.round(look=True, last=True) or mirror.left():
                    raise OSError(errno.EBUSY, "Not everything is in the folder yet. " + (next(iter(mirror.trouble.values()), "") or "Try again in a moment"))
                moving.REMAKE.touch()
            elif q.get("check"):
                says = mirror.check()
            return {"path": str(mirror.home), "trouble": mirror.trouble, "notices": mirror.notices[-5:], "left": mirror.left(), "says": says, "old": [str(p) for p in moving.old()]}
        if set(q) & {"check", "move", "keep", "forget", "again", "index"}:
            return self._later(reply, lambda: shelf.ask(job))
        reply({"path": str(shelf.home), "says": "", "old": [str(p) for p in moving.old()], **shelf.state})

    # --- settings and models ------------------------------------------------------------------------------------
    def do_settings(self, q: dict, reply: Reply) -> None:
        for key, value in q.get("set", {}).items():
            if why := settings.change(self.core, str(key), value):
                return reply({"error": why})
        reply({"settings": settings.shown(self.config), "file": str(places.home() / "config.toml") if self.core.shelf else str(self.config.path)})

    def do_models(self, q: dict, reply: Reply) -> None:
        rows = settings.models(self.config)
        name = q.get("get") or q.get("use") or q.get("remove")
        if not name:
            return reply({"models": rows})
        row = next((m for m in rows if m["id"] == name), None)
        if not row:
            return reply({"error": f"There is no model called {name}"})
        kind = localstt if row["for"] in ("speech", "speakers") else locallm
        if "get" in q:
            stopped = threading.Event()
            reply.gone(stopped.set)

            def fetch() -> dict:
                if not row["installed"]:
                    kind.download(name, lambda part, stage: reply({"progress": part, "stage": stage}, False), stopped.is_set)
                self.core.models_changed()
                return {"text": f"{row['label']} is here"}
            return self._later(reply, fetch)
        if "remove" in q:
            if row["for"] == "speakers":
                self.client.ear.stop()
            elif kind is locallm:
                (self.client.local_big if row["for"] == "notes" else self.client.local_llm).stop()
            kind.remove(name)
            self.core.models_changed()
            return reply({"text": f"{row['label']} is gone"})
        if not row["installed"]:
            return reply({"error": f"{row['label']} isn't on this computer yet. Get it first"})
        if row["for"] != "notes":
            self.core.configure({"stt_source": "builtin", "stt_local": name, "setup_done": True} if row["for"] == "speech" else {"notes_speakers": True} if row["for"] == "speakers"
                                else {"cleanup": True, "llm_source": "builtin", "llm_local": name})
        reply({"text": f"{row['label']} is used from now on"})

    def do_microphone(self, q: dict, reply: Reply) -> None:
        """Listen for a few seconds, keep nothing, and say whether anybody could be heard."""
        if self.engine.recorder or self.notes.active:
            return reply({"error": "The microphone is already in use"})

        def work() -> dict:
            try:
                source = audio.open_source(self.config["mic"], self.config["mic_command"])
            except (OSError, RuntimeError):
                return {"error": "Can't open the microphone"}
            trouble: list[str] = []
            rec = audio.Recorder(source, lambda pcm: None, lambda bands: reply({"level": max(bands) if rec.vad.spoke else 0.05}, False), trouble.append)
            rec.start()
            end = time.monotonic() + min(20.0, float(q.get("seconds") or 4))
            while time.monotonic() < end and not trouble and not (rec.vad.spoke and rec.vad.quiet_ms > 700):
                time.sleep(0.05)
            rec.stop()
            return {"error": trouble[0]} if trouble else {"error": "Your microphone is muted"} if rec.muted else {"text": "I can hear you", "spoke": True} if rec.vad.spoke else {"text": "I didn't hear anyone", "spoke": False}
        self._later(reply, work)

    def do_checkup(self, q: dict, reply: Reply) -> None:
        self._later(reply, lambda: {"checks": checkup.run(self.core)})
