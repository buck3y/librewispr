"""Models hold gigabytes: none may be left behind when LibreWispr is killed."""
import os
import subprocess
import sys
import time

import pytest

from sotto import children
from sotto.system import WINDOWS

SLEEP = [sys.executable, "-c", "import time; time.sleep(60)"] if WINDOWS else ["/bin/sleep", "60"]  # on a Mac, Python goes by another name once it runs


def alive(pid: int) -> bool:
    if WINDOWS:
        return str(pid) in subprocess.run(["tasklist", "/fi", f"PID eq {pid}", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


def gone(pid: int, within: float = 5) -> bool:
    end = time.monotonic() + within
    while time.monotonic() < end:
        if not alive(pid):
            return True
        time.sleep(0.05)
    return False


def test_a_killed_app_leaves_nothing_behind():
    app = subprocess.Popen([sys.executable, "-c", f"from sotto import children; import time; print(children.start({SLEEP!r}).pid, flush=True); time.sleep(60)"], stdout=subprocess.PIPE, text=True)
    pid = int(app.stdout.readline())
    time.sleep(0.3)
    assert alive(pid)
    app.kill()
    app.wait()
    assert gone(pid)


def test_ended_by_the_app():
    p = children.start(SLEEP)
    time.sleep(0.2)
    assert p.poll() is None
    children.end(p)
    assert p.returncode is not None


@pytest.mark.skipif(WINDOWS, reason="there's no nice")
def test_with_less_priority():
    p = children.start(["nice", "-n", "10", *SLEEP])
    time.sleep(0.3)
    assert os.getpriority(os.PRIO_PROCESS, p.pid) == min(19, os.nice(0) + 10)
    children.end(p)


def test_what_ends_by_itself_is_noticed():
    p = children.start([sys.executable, "-c", "raise SystemExit(3)"])
    assert p.wait(10) == 3
    children.end(p)
