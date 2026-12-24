"""Sotto Desktop. `sotto-desktop` opens the app; whatever else is typed after it goes to the CLI, a project of its own that this one brings along.

In the installed copies this is the only program, so `sotto` there leads here too."""
import sys


def install() -> int:
    from PySide6.QtGui import QGuiApplication

    from . import app
    _qt = QGuiApplication(sys.argv[:1])
    print(f"Added {app.install_menu_entry()}")
    return 0


def open_app(hidden: bool) -> int:
    import time

    from sotto_cli import wire
    try:
        there = wire.hello()["window"] and wire.connect(1, here=True)
    except (wire.NotRunning, TimeoutError):
        there = None
    if there:
        there.close()
        wire.tell("show", here=True)
        return 0
    if there is False:  # the engine by itself. This app has the same one, so it takes over
        wire.tell("quit", here=True)

    from .config import CACHE_DIR
    from .system import one_at_a_time
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    lock, end = one_at_a_time(), time.monotonic() + 10
    while not lock.tryLock(200) and time.monotonic() < end:
        pass
    from . import app
    return app.App(sys.argv[:1], hidden=hidden).run()


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("-psn")]  # macOS adds this when opened from Finder
    cmd = args[0] if args and args[0] != "--hidden" else "run"
    if cmd == "worker":
        from .localstt import worker
        return worker()
    if cmd in ("engine", "serve"):  # `sotto-desktop engine …` is `sotto-engine …`
        from .alone import main as engine
        return engine(args[cmd == "engine":])
    if cmd == "selftest":
        from .selftest import run
        return run(args[1:])
    if cmd == "install" and sys.platform.startswith("linux"):
        return install()
    from sotto_cli import places

    from .system import cli_command, command
    places.app_by, places.started_by = command(), cli_command()
    if cmd == "--version":
        from . import __version__
        print(f"Sotto Desktop {__version__}, from {places.short(command()[0])}")
    if cmd == "run":
        return open_app("--hidden" in args)
    from sotto_cli.__main__ import main as cli
    return cli(args)


if __name__ == "__main__":
    sys.exit(main())
