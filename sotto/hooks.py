"""`librewispr hook AGENT`: what coding agents run when they need the user, when they no longer do, and when they start and finish.

The agent gives its news as JSON on standard input. This passes it on to the running app and, while the user has a card to answer, waits for the
answer and prints it the way that agent wants it. It must never get in an agent's way: when anything is wrong, it prints nothing and exits with 0.

To add an agent: one function that puts its news in LibreWispr's words, one that puts LibreWispr's answer in the agent's, and a line in AGENTS."""
from __future__ import annotations

import json
import os
import signal
import socket
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import agent, route

QUICK_S = 2      # seconds for news that needs no answer, and for the app to say that it has put up a card
LONG = 2000      # characters. More than fits on a card is cut here, and marked as cut


# --- Claude Code, https://code.claude.com/docs/en/hooks.md ----------------------------------------------------

def _permission(tool: str, given: dict) -> dict:
    """What it wants to do, word for word. An agent's own description of it is left out, because it could say anything."""
    if tool == "Bash" and not [k for k, v in given.items() if v and k not in ("command", "description", "timeout")]:
        return {"event": "permission", "does": "run", "text": str(given.get("command", ""))}
    lines = [f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in given.items() if k != "description"]
    return {"event": "permission", "does": tool, "text": "\n".join(lines)}


def _claude_news(q: dict) -> dict | None:
    event, tool, given = q.get("hook_event_name"), str(q.get("tool_name", "")), q.get("tool_input") or {}
    if event == "PermissionRequest" and not os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):  # `claude -p` in a script has nobody to ask
        if tool != "AskUserQuestion":
            return _permission(tool, given)
        return {"event": "asks", "questions": [{"text": str(x["question"]), "options": [str(o["label"]) for o in x.get("options", [])]} for x in given["questions"]]}
    return {"event": {"PostToolUse": "answered", "Stop": "finished", "SessionStart": "started"}[event]} if event in ("PostToolUse", "Stop", "SessionStart") else None


def _decision(got: dict, **more) -> dict:
    decision = {"behavior": "allow", **more} if got.get("allow") else {"behavior": "deny", "message": got.get("why") or "The user said no."}
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}


def _claude_answer(q: dict, got: dict) -> dict | None:
    given = q.get("tool_input") or {}
    if "answers" in got:
        return _decision({"allow": True}, updatedInput={**given, "answers": dict(zip([x["question"] for x in given["questions"]], got["answers"]))})
    if "allow" in got:
        return _decision(got, **({"updatedInput": given} if q.get("tool_name") == "ExitPlanMode" else {}))  # it ignores a plain yes to a plan
    return None


class _ClaudeMovedOn:
    """Was it answered in the terminal? Claude Code leaves this hook running then, so look for the result in the session's own log.
    That log has no fixed format, so not finding anything means nothing: the next `finished` clears the card as well."""

    def __init__(self, q: dict):
        self.tool, self.given, self.id, self.at = q.get("tool_name"), q.get("tool_input"), "", 0
        path = Path(str(q.get("transcript_path") or os.devnull))
        self.path = path.with_suffix("") / "subagents" / f"agent-{q['agent_id']}.jsonl" if q.get("agent_id") else path
        try:
            self.at = max(0, self.path.stat().st_size - 200_000)
        except OSError:
            pass
        if self():  # that was the same command, earlier on
            self.id = ""

    def __call__(self) -> bool:
        done = False
        try:
            with self.path.open("rb") as f:
                f.seek(self.at)
                new = f.read()
        except OSError:
            return False
        new = new[:new.rfind(b"\n") + 1]
        self.at += len(new)
        for line in new.splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            content = (d.get("message") or {}).get("content") if isinstance(d.get("message"), dict) else None
            for b in content if isinstance(content, list) else []:
                if b.get("type") == "tool_use" and b.get("name") == self.tool and b.get("input") == self.given:
                    self.id, done = b.get("id"), False
                elif self.id and b.get("type") == "tool_result" and b.get("tool_use_id") == self.id:
                    done = True
            if self.id and d.get("type") == "call-started" and d.get("toolUseId") == self.id:
                done = True
        return done


# --- Codex, https://developers.openai.com/codex/hooks ---------------------------------------------------------

def _codex_news(q: dict) -> dict | None:
    if q.get("hook_event_name") == "PermissionRequest":
        return _permission(str(q.get("tool_name", "")), q.get("tool_input") or {})
    return {"event": {"Stop": "finished", "SessionStart": "started"}[q["hook_event_name"]]} if q.get("hook_event_name") in ("Stop", "SessionStart") else None


def _codex_answer(q: dict, got: dict) -> dict | None:
    return _decision(got) if "allow" in got else None


@dataclass(frozen=True)
class Agent:
    news: Callable[[dict], dict | None]          # its input, in LibreWispr's words
    answer: Callable[[dict, dict], dict | None]  # the user's answer, in its words
    wait: int                                    # seconds a card may stay up. The timeout in the agent's settings has to be longer
    hides: bool = False                          # its own prompt only appears once the hook has given up
    moved_on: Callable[[dict], Callable[[], bool]] = lambda q: lambda: False


AGENTS = {
    "claude-code": Agent(_claude_news, _claude_answer, 4 * 3600 - 60, moved_on=_ClaudeMovedOn),
    "codex": Agent(_codex_news, _codex_answer, 110, hides=True),
}
AGENTS["claude"] = AGENTS["claude-code"]  # what `librewispr connect` calls it


def _typed_lately(seconds: float = 20) -> bool:
    """Did someone just type in this terminal? Then they are looking at it, and a prompt that a hook hides should appear at once. Linux only."""
    pid = os.getppid()
    try:
        while pid > 1:
            with open(f"/proc/{pid}/stat") as f:
                rest = f.read().rsplit(")", 1)[1].split()
            if tty := int(rest[4]):
                return time.time() - os.stat(f"/dev/pts/{tty & 0xff | tty >> 12 & 0xfff00}").st_atime < seconds
            pid = int(rest[1])
    except (OSError, ValueError, IndexError):
        pass
    return False


class _State:
    """How this ends: with an answer, or because the agent no longer needs one."""

    def __init__(self):
        self.over = threading.Event()
        self.closing: Callable | None = None  # tells the app that the prompt is gone. Set while there is a card

    def leave(self, tell: bool = False) -> None:
        if tell and self.closing:
            try:
                self.closing()
            except Exception:
                pass
        self.over.set()


def _pass_on(who: Agent, name: str, q: dict, state: _State) -> None:
    news, where = who.news(q), agent.session(q, name)
    waits = news and news["event"] in ("asks", "permission")
    if not news or waits and who.hides and _typed_lately():
        if where:
            agent.ask(where, 1)
        return
    if len(news.get("text", "")) > LONG:
        news |= {"text": news["text"][:LONG], "cut": True}
    if where:
        news |= {"where": where}
    folder, pane = str(q.get("cwd") or os.getcwd()), route.my_pane()
    same = {"do": "hook", "agent": {"claude": "claude-code"}.get(name, name), "session": str(q.get("session_id", "")), "sub": str(q.get("agent_id") or ""), "folder": folder, "pane": pane,
            "ask": str(os.getpid()) if waits else "", "hides": who.hides}  # one agent can have several requests open
    words = b"json\t" + json.dumps({**news, **same, "name": route.my_name(folder) if waits else ""}).encode() + b"\n"  # the terminal is asked for the name, which can take a while
    c = agent.connect(None)
    (c.sendall if isinstance(c, socket.socket) else c.write)(words)
    lines = agent.lines(c)
    if not next(lines, {}).get("card"):
        return
    state.closing = lambda: agent.ask({**same, "event": "answered"}, 1)
    parent, end, moved_on = os.getppid(), time.monotonic() + who.wait, who.moved_on(q)

    def watch() -> None:
        while os.getppid() == parent and time.monotonic() < end:
            time.sleep(0.4)
            if moved_on():
                return state.leave(tell=True)
        state.leave()  # that closes the connection, and takes the card away
    threading.Thread(target=watch, daemon=True).start()
    got = next(lines, {})
    if out := who.answer(q, got):
        print(json.dumps(out), flush=True)
    elif got.get("later") and not who.hides:  # its own prompt is still open. Stay to see when that's answered: as long as the connection is open, so is the prompt
        state.over.wait()


def run(args: list[str]) -> int:
    who = AGENTS.get(args[0] if args else "")
    if sys.stdin.isatty():
        return 0
    if not who:
        return agent.hook(args)
    state = _State()
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=state.leave, args=(True,)).start())  # Claude Code, when its prompt was closed with Esc

    def work() -> None:
        try:
            _pass_on(who, args[0], json.loads(sys.stdin.buffer.read()), state)
        except Exception:  # whatever it is, the agent mustn't notice
            pass
        state.over.set()
    threading.Thread(target=work, daemon=True).start()
    if not state.over.wait(QUICK_S) and state.closing:
        while not state.over.wait(3600):
            pass
    sys.stdout.flush()
    os._exit(0)  # a connection that hangs mustn't hold this up
