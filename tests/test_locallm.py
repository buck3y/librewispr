"""The model server must not outlive Sotto."""
import json
import os
import subprocess
import sys
import time

import pytest

from sotto import locallm


@pytest.mark.skipif(sys.platform == "win32", reason="uses a script as the server")
def test_servers_left_by_a_crash_are_ended_and_others_are_not(tmp_path, monkeypatch):
    monkeypatch.setattr(locallm, "root", lambda: tmp_path)
    script = tmp_path / "llama-server"
    script.write_text("import time; time.sleep(60)")
    left, mine, other = (subprocess.Popen([sys.executable, str(script)]) for _ in range(3))
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    try:
        # A dead Sotto's server, its other number now used by some other program, this Sotto's own, and one of a Sotto that still runs.
        (tmp_path / "running.json").write_text(json.dumps([[left.pid, gone.pid], [unrelated.pid, gone.pid], [mine.pid, os.getpid()], [other.pid, os.getppid()]]))
        locallm._started(12345)
        assert left.wait(5) != 0
        time.sleep(0.2)
        assert mine.poll() is None and other.poll() is None and unrelated.poll() is None
        assert json.loads((tmp_path / "running.json").read_text()) == [[mine.pid, os.getpid()], [other.pid, os.getppid()], [12345, os.getpid()]]
        (tmp_path / "running.json").write_text("rubbish")
        locallm._started()
    finally:
        for p in (left, mine, other, unrelated):
            p.kill()
