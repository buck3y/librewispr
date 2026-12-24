#!/usr/bin/env python3
"""A stand-in for a coding agent, for a terminal that takes it for Claude Code: standin.py SOTTO LOG
It writes down every line it gets. "ASK question" and "RUN command" make it run LibreWispr's hook, with the input Claude Code would give it, and write down the answer."""
import json
import os
import subprocess
import sys
import threading

sotto, log = sys.argv[1:]


def note(what):
    with open(log, "a") as f:
        f.write(what + "\n")


def hook(event, **more):
    q = {"session_id": log, "transcript_path": "/nowhere.jsonl", "cwd": os.getcwd(), "hook_event_name": event, **more}
    out = subprocess.run([sotto, "hook", "claude-code"], input=json.dumps(q), capture_output=True, text=True).stdout
    if event == "PermissionRequest":
        note("HOOK " + (out.strip() or "nothing"))


hook("SessionStart", source="startup")
sys.stdout.write("\x1b[?2004h")  # like the real ones: pasted text comes marked
note("READY")
for line in sys.stdin:
    line = line.replace("\x1b[200~", "").replace("\x1b[201~", "").strip()
    if line.startswith("ASK "):
        given = {"questions": [{"question": line[4:], "header": "?", "options": [{"label": "Keep it"}, {"label": "Drop it"}]}]}
        threading.Thread(target=hook, args=("PermissionRequest",), kwargs={"tool_name": "AskUserQuestion", "tool_input": given}).start()
    elif line.startswith("RUN "):
        threading.Thread(target=hook, args=("PermissionRequest",), kwargs={"tool_name": "Bash", "tool_input": {"command": line[4:]}}).start()
    else:
        note("GOT " + line)
