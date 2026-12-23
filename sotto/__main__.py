import sys

USAGE = """usage: sotto [command]

  run [--hidden]   start the app (default; opens the window if it is already running)
  toggle           start or stop hands-free dictation
  cancel           throw away the current dictation
  show             open the window
  quit             stop the app
  install          add Sotto to the applications menu
"""


def main() -> int:
    args = sys.argv[1:]
    cmd = args[0] if args and args[0] != "--hidden" else "run"
    if cmd in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    from . import app
    if cmd in ("toggle", "cancel", "show", "quit"):
        if app.send(cmd):
            return 0
        print("Sotto isn't running", file=sys.stderr)
        return 1
    if cmd == "install":
        from pathlib import Path

        from PySide6.QtGui import QGuiApplication
        _qt = QGuiApplication(sys.argv[:1])
        path = Path.home() / ".local/share/applications/sotto.desktop"
        app.write_desktop_file(path, "run")
        print(f"Added {path}")
        return 0
    if cmd != "run":
        print(USAGE, file=sys.stderr)
        return 2
    if app.send("show"):
        return 0
    return app.App(sys.argv[:1], hidden="--hidden" in args).run()


if __name__ == "__main__":
    sys.exit(main())
