import sys

COMMANDS = ("toggle", "press", "release", "record", "paste", "cancel", "show", "quit")
USAGE = """usage: sotto [command]

  run [--hidden]   start the app (default; opens the window if it is already running)
  toggle           start or stop hands-free dictation
  press, release   the dictation key goes down or up, for key bindings on Linux desktops without a shortcut service
  record           start or stop a long recording
  record --to F    start one and write it to a Markdown file or a folder as you talk; also --lecture, --meeting, --memo, --stop,
                   and --slides "Zoom" to keep the slides shown in that window
  capture [WINDOW] take notes of a window: its sound, its slides, and the microphone for calls. Again, or with --stop, to end.
                   Also --to FILE, --lecture or --meeting. Without a name it takes the window in front
  paste            type the last dictation again
  cancel           throw away the current dictation
  listen           speak, press Enter, and print the text: claude "$(sotto listen)"
  recap [N]        print what you said in this project's last session: claude "$(sotto recap)"
  mcp              let coding agents use Sotto: claude mcp add sotto -- sotto mcp
  transcribe FILE  print the text of a 16 kHz mono WAV file, using the running app
  show             open the window
  quit             stop the app
  install          add Sotto to the applications menu (Linux, when running from source)
"""


def install() -> int:
    from PySide6.QtGui import QGuiApplication

    from . import app
    _qt = QGuiApplication(sys.argv[:1])
    print(f"Added {app.install_menu_entry()}")
    return 0


def quick(cmd: str) -> bool:
    """Pass a command to the running app without loading Qt first, so that key bindings feel instant."""
    import getpass
    import os
    import socket
    import tempfile
    import time
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(1)
            s.connect(f"{tempfile.gettempdir()}/sotto-{getpass.getuser()}{os.environ.get('DISPLAY', '')}")
            s.sendall(f"{cmd} {time.monotonic()}".encode() if cmd in ("press", "release") else cmd.encode())
            s.shutdown(socket.SHUT_WR)
            s.recv(1)
        return True
    except OSError:
        return False


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("-psn")]  # macOS adds this when opened from Finder
    cmd = args[0] if args and args[0] != "--hidden" else "run"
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
    if cmd == "capture":
        from . import agent
        return agent.capture(args[1:])
    if cmd in ("listen", "recap", "mcp"):
        from . import agent
        if cmd == "recap":
            return agent.recap(args[1:])
        return agent.listen(args[1:]) if cmd == "listen" else agent.mcp()
    if cmd in COMMANDS and sys.platform.startswith("linux"):
        if quick(cmd):
            return 0
        print("Sotto isn't running", file=sys.stderr)
        return 1
    if cmd == "worker":
        from .localstt import worker
        return worker()
    if cmd == "selftest":
        from .selftest import run
        return run(args[1:])
    if cmd == "install" and sys.platform.startswith("linux"):
        return install()
    from . import app
    if cmd in COMMANDS:
        if app.send(cmd):
            return 0
        print("Sotto isn't running", file=sys.stderr)
        return 1
    if cmd == "transcribe" and len(args) == 2:
        import os
        got = app.ask("transcribe\t" + os.path.abspath(args[1]))
        if got is None or "error" in got:
            print(got["error"] if got else "Sotto isn't running", file=sys.stderr)
            return 1
        print(got["text"])
        return 0
    if cmd != "run":
        print(USAGE, file=sys.stderr)
        return 2
    if app.send("show"):
        return 0
    return app.App(sys.argv[:1], hidden="--hidden" in args).run()


if __name__ == "__main__":
    sys.exit(main())
