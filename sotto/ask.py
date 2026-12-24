"""`sotto ask`: ask in a terminal what was said. It needs no window and no running app.

Finding always happens here. If the app is running, it lends its model and its microphone, so that nothing is in memory twice."""
from __future__ import annotations

import json
import os
import select
import shutil
import sys
import textwrap
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from . import agent, audio, recall
from .client import Client, ServerError
from .config import DATA_DIR, Config
from .learn import Personal
from .memory import Memory, Moment
from .recall import Recall
from .system import WINDOWS

USAGE = """usage: sotto ask [QUESTION] [--voice | --card] [--passages] [--json]

  sotto ask "what did we decide about pricing?"
  sotto ask             a conversation: type a question, or press Enter to ask out loud. Each one may lean on the last: "and who does that?"
                        A number opens that source, with what was said around it
  --voice               ask out loud
  --card                ask out loud, with the answer on a card in the app. For a key binding of your desktop
  --passages            only what was said, without a model writing an answer
  --json                for programs: the answer, and its sources with date, file and place

Run by a program, without a terminal, it leaves out recordings that are marked as private.
"""


PAUSE_MS = 1800  # without a keyboard to end it, a question is over after a pause this long


def _wait_for_enter(over: Callable[[], bool]) -> None:
    """Until Enter is pressed, or until it's over anyway. Nothing may be left waiting for the keyboard: it would swallow the next line."""
    while not over():
        if WINDOWS:
            import msvcrt
            if msvcrt.kbhit() and msvcrt.getwch() in "\r\n":
                return
            time.sleep(0.05)
        elif select.select([sys.stdin], [], [], 0.1)[0]:
            sys.stdin.readline()
            return


def kinds_now(path: Path | None = None) -> Callable[[], list[str]]:
    """What may be searched, by the settings as they are at the moment. A switch may be changed in the app while a conversation goes on here, and there's only one index."""
    return lambda: recall.kinds(Config(path))


class Terminal:
    """Where questions come from and answers go."""

    def __init__(self, folder: Path | None = None):
        from .store import Store
        self.config, self.store = Config(), Store(folder and folder / "sotto.db")
        self.memory = Memory((folder or DATA_DIR) / "sotto.db", kinds_now())
        self.program = not (sys.stdin and sys.stdin.isatty() or sys.stdout and sys.stdout.isatty())  # such as an agent. A person has a terminal
        self.recall = Recall(Client(self.config), self.memory, for_agent=self.program)
        self.personal: Personal = self.store.personal()
        self.color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
        self.width = min(100, shutil.get_terminal_size().columns)

    # --- questions ---------------------------------------------------------------------------------------------
    def ask(self, question: str, write: bool = True) -> dict:
        try:
            got = agent.ask({"do": "recall", "question": question, "write": write, "program": self.program, "who": f"terminal {os.getppid()}"}, 300)
            if "error" not in got or got["error"] != "Sotto doesn't know that request":  # an older one is running
                return got
        except (agent.NotRunning, TimeoutError):
            pass
        self._note("Reading…" if write and self.recall.client.writer and self.config["memory_write"] else "")
        a = self.recall.ask(question, self.personal, write=write)
        self._note("")
        return {**recall.as_data(a), "text": recall.as_text(a)}

    def hear(self) -> str:
        """A question out loud: until Enter is pressed. The app's microphone and models if it's running, or our own."""
        done, got = threading.Event(), {}

        def through_app() -> None:
            try:
                got.update(agent.ask({"do": "listen", "asking": True}, None))
            except agent.NotRunning:
                got["error"] = None
            done.set()
        threading.Thread(target=through_app, daemon=True).start()
        if done.wait(0.3) and got.get("error", "") is None:
            return self._hear_here()
        self._note("Listening. Press Enter when you're done")
        if sys.stdin.isatty():
            _wait_for_enter(done.is_set)
            if not done.is_set():
                agent.ask({"do": "stop"})
        done.wait()  # without a keyboard, the pill's stop button ends it
        self._note("")
        if got.get("error"):
            raise ServerError(got["error"])
        return got.get("text", "")

    def _hear_here(self) -> str:
        client, heard = self.recall.client, []
        try:
            source = audio.open_source(self.config["mic"], self.config["mic_command"])
        except (OSError, RuntimeError):
            raise ServerError("Can't open the microphone") from None
        rec = audio.Recorder(source, heard.append, lambda bands: None, lambda why: None)
        rec.start()
        threading.Thread(target=lambda: (client.check(warm=True), self.recall.warm()), daemon=True).start()  # it can load while they talk
        self._note("Listening. Press Enter when you're done")
        try:
            if sys.stdin.isatty():
                _wait_for_enter(lambda: False)
            else:
                while not (rec.vad.spoke and rec.vad.quiet_ms >= PAUSE_MS) and rec.seconds < 60:
                    time.sleep(0.05)
        finally:
            heard.append(rec.stop())
        self._note("Listening to what you said…")
        try:
            return self.personal.fix(client.transcribe(b"".join(heard)))[0]
        finally:
            self._note("")

    # --- answers ------------------------------------------------------------------------------------------------
    def _note(self, words: str) -> None:
        """A line that goes away again."""
        if sys.stderr.isatty():
            sys.stderr.write(f"\r\033[K{words}")
            sys.stderr.flush()

    def _paint(self, words: str, code: str) -> str:
        return f"\033[{code}m{words}\033[0m" if self.color else words

    def _fill(self, words: str, indent: str = "") -> str:
        return textwrap.fill(words, self.width, initial_indent=indent, subsequent_indent=indent, break_on_hyphens=False)

    def show(self, got: dict) -> None:
        if got.get("error"):
            return print(got["error"], file=sys.stderr)
        if got["found"]:
            print(self._fill(" ".join(f"{s['text']} " + "".join(f"[{n}]" for n in s["sources"]) for s in got["sentences"])))
        else:
            print(self._fill(got["text"].split("\n", 1)[0]))
        for s in got["sources"]:
            print(f"\n{self._paint(f'[{s["n"]}]', '35')} {self._paint(s['label'], '1')}")
            print(self._paint(self._fill(s["extract"], "    "), "2"))
            if s["file"]:
                print(self._paint(f"    {recall.harmless(s['file'])}" + (f" at {s['at']}" if s["at"] else ""), "2"))

    def open(self, source: dict) -> None:
        """The moment an answer came from, with what was said around it. The terminal's own link."""
        shelf = self.memory.shelf
        found = [m for m in shelf.moments("notes" if source["source"] == "notes" else source["source"], source["id"], source["n_in"]) if (m.source, m.n) == (source["source"], source["n_in"])]
        if not found:
            return print("That has been deleted.")
        m: Moment = found[0]
        print(self._paint(recall.stamp(m), "1") + (f"\n{recall.harmless(m.file)}" if m.file else ""))
        for x in shelf.around(m, 3, 5):
            at = recall.clock(x.start) if x.recorded and x.start >= 0 else datetime.fromtimestamp(x.ts).strftime("%H:%M")
            body = recall.harmless(self._fill(" ".join(x.said.split()), " " * 10) if x.source != "notes" else textwrap.indent(x.text, " " * 10))
            print("\n" + self._paint(f"{'>' if x.n == m.n else ' '} {at:>7}", "35" if x.n == m.n else "2") + body[9:])

    def talk(self, voice: bool, write: bool) -> int:
        """Question after question, until an empty one can't be heard or Ctrl+D."""
        last: dict = {}
        try:
            import readline  # noqa: F401  arrow keys and earlier questions
        except ImportError:
            pass
        print(self._paint("Ask about anything you've said. Type, or press Enter to talk. Ctrl+D ends it.", "2"))
        while True:
            try:
                print()
                typed = "" if voice else input("> ").strip()
                voice = False
                if typed.isdigit() and last.get("sources") and 0 < int(typed) <= len(last["sources"]):
                    self.open(last["sources"][int(typed) - 1])
                    continue
                if not typed:
                    typed = self.hear()
                    if not typed:
                        print("Didn't catch that.")
                        continue
                    print(self._paint(f"“{typed}”", "35"))
                last = self.ask(typed, write)
                print()
                self.show(last)
            except ServerError as e:
                print(e)
            except (EOFError, KeyboardInterrupt):
                print()
                return 0

    def close(self) -> None:
        self.recall.client.local_big.stop()
        self.recall.client.local.stop()
        self.memory.close()


def run(args: list[str]) -> int:
    flags, words = {a for a in args if a.startswith("--")}, " ".join(a for a in args if not a.startswith("--")).strip()
    if flags - {"--voice", "--card", "--passages", "--json"}:
        print(USAGE, file=sys.stderr)
        return 0 if "--help" in flags else 2
    for stream in (sys.stdout, sys.stderr):  # people speak more languages than some terminals expect
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if "--card" in flags:
        try:
            got = agent.ask({"do": "ask_aloud"})
        except agent.NotRunning:
            got = {"error": "Sotto isn't running"}
        print(got["error"], file=sys.stderr) if "error" in got else None
        return int("error" in got)
    t = Terminal()
    try:
        if not t.memory.ready:
            print("This computer's SQLite has no full-text search", file=sys.stderr)
            return 1
        if not words and sys.stdin.isatty() and "--json" not in flags:
            return t.talk("--voice" in flags, "--passages" not in flags)
        if not words and "--voice" in flags:
            words = t.hear()
        words = words or (sys.stdin.read().strip() if not sys.stdin.isatty() else "")
        if not words:
            print("Didn't catch that" if "--voice" in flags else USAGE, file=sys.stderr)
            return 1
        got = t.ask(words, "--passages" not in flags)
        if "--json" in flags:
            got.pop("text", None)
            print(json.dumps(got, ensure_ascii=False, indent=1))
        else:
            t.show(got)
        return int(bool(got.get("error")) or not got["found"] and not got["sources"])
    except ServerError as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    finally:
        t.close()


def for_agent(question: str) -> str:
    """The MCP tool, when the app isn't running."""
    t = Terminal()
    try:
        return recall.for_agents(Recall(t.recall.client, t.memory, for_agent=True).ask(question, t.personal))
    finally:
        t.close()
