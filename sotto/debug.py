"""SOTTO_DEBUG=1 prints what happens and how long it takes."""
from __future__ import annotations

import os
import sys
import time

_T0 = time.monotonic()


def log(*what) -> None:
    """Never text, titles or keys."""
    if os.environ.get("SOTTO_DEBUG"):
        print(f"{time.monotonic() - _T0:8.3f}", *what, file=sys.stderr, flush=True)
