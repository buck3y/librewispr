import sys

USAGE = """usage: sotto [command]

  run [--hidden]   start the app (default; opens the window if it is already running)
  toggle           start or stop hands-free dictation
  record           start or stop a long recording
  paste            type the last dictation again
  cancel           throw away the current dictation
  transcribe FILE  print the text of a 16 kHz mono WAV file, using the running app
  show             open the window
  quit             stop the app
  install          add Sotto to the applications menu (Linux, when running from source)
"""


def install() -> int:
    from pathlib import Path

    from PySide6.QtGui import QGuiApplication

    from . import app, system
    _qt = QGuiApplication(sys.argv[:1])
    share = Path.home() / ".local/share"
    icon = share / "icons/hicolor/256x256/apps/sotto.png"
    icon.parent.mkdir(parents=True, exist_ok=True)
    app.draw_icon(256).save(str(icon))
    path = share / "applications/sotto.desktop"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(system.desktop_entry(["run"], str(icon)))
    print(f"Added {path}")
    return 0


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
    if cmd == "worker":
        from .localstt import worker
        return worker()
    if cmd == "selftest":
        from .selftest import run
        return run(args[1:])
    if cmd == "install" and sys.platform.startswith("linux"):
        return install()
    from . import app
    if cmd in ("toggle", "record", "paste", "cancel", "show", "quit"):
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
