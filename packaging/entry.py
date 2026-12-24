import multiprocessing
import os
import sys

if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
    # The packaged app points the loader at its own libraries. Programs it starts (parecord, llama-server) must use the system's.
    original = os.environ.pop("LD_LIBRARY_PATH_ORIG", "")
    os.environ.pop("LD_LIBRARY_PATH", None)
    if original:
        os.environ["LD_LIBRARY_PATH"] = original

from sotto.__main__ import main  # noqa: E402

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
