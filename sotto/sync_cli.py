"""`librewispr sync`: the same as Settings > Devices, for the terminal. It asks the running app, which does the work."""
from __future__ import annotations

import sys
import time

from .agent import NotRunning, ask

USAGE = """usage: librewispr sync [command]

  (nothing)                          how it stands: devices, what syncs, last time
  setup LINK                         start, with the invitation from your server. Or: setup ADDRESS INVITATION
  connect [--type]                   let another device in. Shows a QR code and a link, or with --type a short code
  join LINK                          join your other devices, with what "connect" shows there. Or: join ADDRESS CODE
  recover ADDRESS                    get back in with the recovery phrase. It asks for the words
  history on|off, recordings on|off  sync these too. Each device has its own switch
  now                                sync right away
  remove NAME                        take a device away. It can't read anything that comes later
  phrase                             make a new recovery phrase. The old one stops working
  address ADDRESS                    the server has moved
  stop [--delete]                    stop on this device. With --delete, everything on the server goes too

Add --name NAME to setup, join or recover to call this device something else than the computer's name.
Sync is new and hasn't been independently audited. More: https://github.com/librewispr-org/librewispr-app/blob/main/docs/sync.md
"""


class Failed(Exception):
    pass


def _do(act: str = "", **more) -> dict:
    """Asks for something, waits until it's done, and returns how things are then."""
    got = ask({"do": "sync", "act": act, **more})
    state = got.get("sync") or {"refused": got.get("error", "LibreWispr didn't answer")}
    if state.get("refused"):
        raise Failed(state["refused"])
    while state["busy"]:
        time.sleep(0.2)
        state = ask({"do": "sync"}).get("sync") or state
    if state["error"] and act:
        raise Failed(state["error"])
    return state


def _yes(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _show_words(state: dict) -> bool:
    """Returns whether they are on paper now."""
    words = state["words"].split()
    print("\nYour recovery phrase. Write these 12 words down, on paper:\n")
    for row in range(0, 12, 4):
        print("   " + "".join(f"{n + 1:3}. {words[n]:<10}" for n in range(row, row + 4)))
    print("\nIt's the only way back if you lose all your devices, and it gives access to everything, so keep it somewhere safe.\nIt won't be shown again. Nobody can reset it for you.\n" + "Until you say that you have it, the old one works.\n" * (state["replaces"] and not state["unwritten"]))
    while not (sure := _yes("Have you written it down?")) and sys.stdin.isatty():
        pass
    _do("written" if sure else "keep")
    return sure


def _meet(state: dict) -> None:
    """Both sides: wait for the other device, compare the numbers, wait until it's in."""
    try:
        while state["stage"] == "waiting":
            time.sleep(0.5)
            state = _do()
            if state["error"]:
                raise Failed(state["error"])
        if state["stage"] != "check":
            raise Failed(state["error"] or "It was stopped")
        print(f"\nBoth devices should show this number now:\n\n   {state['number']}\n")
        if not _yes("Does the other one show the same?"):
            _do("no")
            raise Failed("Stopped. If the numbers were different, someone may be in between. Don't try again on this network until you know why")
        state = _do("yes")
        print("Now say yes on the other device too, if you haven't.")
        while state["stage"]:
            time.sleep(0.5)
            state = _do()
        if state["error"]:
            raise Failed(state["error"])
    except KeyboardInterrupt:
        _do("no")
        raise


def _status(s: dict) -> None:
    if not s["on"]:
        print("Sync is off on this device. `librewispr sync help` shows how to start")
        return
    print(f"Syncing with {s['server']}" + (f", last time {s['last']}" if s["last"] else ""))
    print(f"History: {'on' if s['history'] else 'off'}. Recordings: {'on' if s['recordings'] else 'off'}. Words, snippets and styles always sync\n")
    for d in s["devices"]:
        print(f"  {d['name']}" + (" (this one)" if d["here"] else f", last synced {d['seen']}" if d["seen"] else ", hasn't synced yet"))
    if s["unwritten"]:
        print("\nYou haven't written down your 12 words yet. Without them, nobody can get your things back if you lose your devices. `librewispr sync phrase` shows you new ones")
    for n in s["notices"]:
        print(f"\nNote: {n}")
    if s["notices"] and sys.stdout.isatty():
        _do("noticed")
    if s["error"]:
        print(f"\n{s['error']}", file=sys.stderr)


def command(args: list[str]) -> int:
    args, name = list(args), ""
    if "--name" in args[:-1]:
        at = args.index("--name")
        name = args[at + 1]
        del args[at:at + 2]
    cmd, rest = (args[0], args[1:]) if args else ("", [])
    try:
        if not cmd:
            _status(_do())
        elif cmd == "setup" and len(rest) in (1, 2):
            _show_words(_do("setup", address=rest[0], code=rest[-1], name=name))
            print("Sync is on. Run `librewispr sync connect` to add another device")
        elif cmd == "connect" and rest in ([], ["--type"]):
            s = _do("connect", typed=bool(rest))
            if s["link"]:
                import segno
                segno.make(s["link"], error="l").terminal(compact=True)
                print(f"This is for a phone's camera. On another computer, run:\n\n   librewispr sync join '{s['link']}'\n")
            else:
                print(f"On the other device, run:\n\n   librewispr sync join {s['server']} {s['code']}\n")
            print("Or open Settings there, find Devices, and choose \"Join my other devices\". Works for 10 minutes.")
            _meet(s)
            print("It's in")
        elif cmd == "join" and len(rest) in (1, 2):
            _meet(_do("join", address=rest[0], code=rest[-1], name=name))
            print("This device is in. Everything arrives in a moment. History and recordings have their own switch: `librewispr sync history on`")
        elif cmd == "recover" and len(rest) == 1:
            _do("recover", address=rest[0], words=input("The 12 words: "), name=name)
            print("You're back in. If a device was lost or stolen, remove it now: `librewispr sync remove NAME`")
        elif cmd in ("history", "recordings") and rest in (["on"], ["off"]):
            _do(cmd, on=rest == ["on"])
            print(f"{cmd.capitalize()} {'now sync' if cmd == 'recordings' else 'now syncs'} on this device. Deleting something here deletes it everywhere" if rest == ["on"] else
                  "Off. What's already on the server and your other devices stays there")
        elif cmd == "now" and not rest:
            _status(_do("now"))
        elif cmd == "remove" and rest:
            wanted = " ".join(rest)
            found = [d for d in _do()["devices"] if d["name"].lower() == wanted.lower() or d["id"] == wanted]
            if len(found) != 1:
                raise Failed(f"There's no device called {wanted}" if not found else f"There are {len(found)} devices with that name. Use one of these instead: " + ", ".join(d["id"] for d in found))
            if found[0]["here"]:
                raise Failed("That's this device. Use `librewispr sync stop`")
            _do("remove", device=found[0]["id"])
            print(f"{found[0]['name']} is out, and there's a new key. What was already on it stays on it")
        elif cmd == "phrase" and not rest:
            try:
                if not _show_words(_do("phrase")):
                    raise Failed("Nothing was changed")
            except KeyboardInterrupt:
                _do("keep")
                raise
            print("The old phrase doesn't work any more")
        elif cmd == "address" and len(rest) == 1:
            print(f"Syncing with {_do('address', address=rest[0])['server']}")
        elif cmd == "stop" and rest in ([], ["--delete"]):
            _do("stop", delete=bool(rest))
            print("Stopped. Everything that's on this device stays here")
        else:
            print(USAGE, file=sys.stdout if cmd in ("help", "--help", "-h") else sys.stderr)
            return 0 if cmd in ("help", "--help", "-h") else 2
        return 0
    except NotRunning:
        print("LibreWispr isn't running", file=sys.stderr)
    except Failed as e:
        print(e, file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        print("Stopped", file=sys.stderr)
        return 130
    return 1
