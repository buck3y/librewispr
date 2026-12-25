import sys
from contextlib import suppress

COMMANDS = ("toggle", "press", "release", "record", "paste", "type", "fix", "cancel", "show", "quit")
USAGE = """usage: librewispr [command]

  run [--hidden]   start the app (default; opens the window if it is already running)
  toggle           start or stop hands-free dictation
  press, release   the dictation key goes down or up, for key bindings on Linux desktops without a shortcut service
  record           start or stop a long recording
  record --to F    start one and write it to a Markdown file or a folder as you talk; also --lecture, --meeting, --memo, --stop,
                   and --slides "Zoom" to keep the slides shown in that window
  capture [WINDOW] take notes of a window: its sound, its slides, and the microphone for calls. Again, or with --stop, to end.
                   Also --to FILE, --lecture or --meeting. Without a name it takes the window in front
  paste            type the last dictation again
  type             the same key by key, for windows that take no paste, such as remote desktops
  fix              put the last text right on a small card, and learn from it
  cancel           throw away the current dictation
  listen           speak, press Enter, and print the text: claude "$(librewispr listen)"
  ask [QUESTION]   ask what you said, and get an answer with its sources; without a question, a conversation by typing or by voice
  recap [N]        print what you said in this project's last session: claude "$(librewispr recap)"
  sync             use the same words, snippets and history on all your devices: librewispr sync help
  handoff [N]      hand your last recording to an agent, notes and all: claude "$(librewispr handoff)"
  connect          plug LibreWispr into the coding agents on this computer: Claude Code, Codex, Antigravity, OpenCode, Pi and more
  disconnect       take it out of them again
  mcp, hook AGENT  what those agents run
  serve            let other programs use this computer's models, with OpenAI's API; --lan for other computers too
  words FILE       add words and snippets from a CSV or a list, for example from another dictation app; - reads what you pipe in
  words --save F   write yours to a CSV
  transcribe FILE  print the text of any audio or video file, of any length, using the running app; --times adds when it was said
  show             open the window
  quit             stop the app
  install          add LibreWispr to the applications menu (Linux, when running from source)
"""


def install() -> int:
    from PySide6.QtGui import QGuiApplication

    from . import app
    _qt = QGuiApplication(sys.argv[:1])
    print(f"Added {app.install_menu_entry()}")
    return 0


def words(args: list[str]) -> int:
    from pathlib import Path

    from . import app, bring
    from .store import Store
    store, save = Store(), args[0] == "--save"
    if len(args) != 1 + save:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        if save:
            Path(args[1]).expanduser().write_text(bring.write(store.words(), store.snippets()), encoding="utf-8")
            print(f"Saved {bring.Found(store.words(), store.snippets())} to {args[1]}")
            return 0
        found = store.bring(sys.stdin.read() if args[0] == "-" else Path(args[0]).expanduser().read_text(encoding="utf-8-sig", errors="replace"))
    except OSError as e:
        print(f"{e.filename or args[-1]}: {e.strerror}", file=sys.stderr)
        return 1
    app.send("words")  # the running app, if there is one
    print(f"Added {found}")
    return 0 if found.words or found.snippets else 1


def quick(cmd: str) -> bool:
    """Pass a command to the running app without loading Qt first, so that key bindings feel instant."""
    import getpass
    import os
    import socket
    import tempfile
    import time

    def elsewhere() -> str:  # it may have been started with another name for the same screen, :0.0 and not :0
        from . import presence
        return presence.door()
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(1)
        for door in (lambda: f"{tempfile.gettempdir()}/sotto-{getpass.getuser()}{os.environ.get('DISPLAY', '')}", elsewhere):
            try:
                s.connect(door())
                break
            except OSError:
                pass
        else:
            return False
        with suppress(OSError):  # it has it, and does it as soon as it can. Asking again would do it twice
            s.sendall(f"{cmd} {time.monotonic()}".encode() if cmd in ("press", "release") else cmd.encode())
            s.shutdown(socket.SHUT_WR)
            s.recv(1)
    return True


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("-psn")]  # macOS adds this when opened from Finder
    cmd = args[0] if args and args[0] != "--hidden" else "run"
    for stream, how in ((sys.stdout, "utf-8"), (sys.stderr, "utf-8"), (sys.stdin if cmd in ("words", "ask") else None, "utf-8-sig")):  # Windows would take its old code page, which lacks most letters
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding=how, errors="replace")
    if cmd in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    if cmd == "--version":
        from . import __version__
        print(__version__)
        return 0
    if cmd == "record" and len(args) > 1:
        from . import agent
        return agent.record(args[1:])
    if cmd == "ask":
        from . import ask
        return ask.run(args[1:])
    if cmd == "sync":
        from . import sync_cli
        return sync_cli.command(args[1:])
    if cmd == "capture":
        from . import agent
        return agent.capture(args[1:])
    if cmd in ("listen", "recap", "handoff", "mcp", "hook") or cmd == "transcribe" and len(args) > 1:
        from . import agent
        if cmd == "hook":
            from . import hooks
            return hooks.run(args[1:])
        return getattr(agent, cmd)(args[1:])
    if cmd in ("connect", "disconnect"):
        from . import connect
        return getattr(connect, cmd)(args[1:])
    if cmd == "serve":
        import signal

        from .serve import serve
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        return serve(args[1:])
    if cmd == "words" and len(args) > 1:
        return words(args[1:])
    if cmd in COMMANDS and sys.platform.startswith("linux"):
        if quick(cmd):
            return 0
        print("LibreWispr isn't running", file=sys.stderr)
        return 1
    if cmd == "graphics" and len(args) == 2:
        from .computer import answer
        return answer(args[1])
    if cmd == "worker":
        from .localstt import worker
        return worker()
    if cmd in ("finish-update", "install-update"):  # the parts of an update that the app can't do itself, see replace.py
        from . import replace
        return {"finish-update": replace.finish, "install-update": replace.administer}[cmd](args[1:])
    if cmd == "selftest":
        from .selftest import run
        return run(args[1:])
    if cmd == "install" and sys.platform.startswith("linux"):
        return install()
    from . import app
    if cmd in COMMANDS:
        if app.send(cmd) is not None:
            return 0
        print("LibreWispr isn't running", file=sys.stderr)
        return 1
    if cmd != "run":
        print(USAGE, file=sys.stderr)
        return 2
    from . import start
    return start.run(sys.argv[:1], hidden="--hidden" in args)


if __name__ == "__main__":
    sys.exit(main())
