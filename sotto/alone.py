"""`sotto-engine`: the engine by itself. Everything is loaded late, because the self-test has to choose other folders first."""
import sys


def main(args: list[str] | None = None) -> int:
    args = sys.argv[1:] if args is None else args
    if args[:1] == ["worker"]:
        from .localstt import worker
        return worker()
    if args[:1] == ["selftest"]:
        from .selftest import run
        return run(args[1:], window=False)
    if args[:1] == ["--version"]:
        from . import __version__
        print(__version__)
        return 0
    if args[:1] == ["serve"]:
        import signal

        from .serve import serve
        signal.signal(signal.SIGTERM, signal.default_int_handler)
        return serve(args[1:])
    from .headless import run as engine
    return engine("--stay" in args)


if __name__ == "__main__":
    sys.exit(main())
