"""The model server must not outlive LibreWispr."""
import json
import os
import subprocess
import sys
import threading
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
        # A dead LibreWispr's server, its other number now used by some other program, this LibreWispr's own, and one of a LibreWispr that still runs.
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


@pytest.mark.skipif(sys.platform == "win32", reason="uses a script as the server")
def test_quitting_does_not_wait_for_a_model_that_is_still_loading(tmp_path, monkeypatch):
    engine = tmp_path / "llama-server"
    engine.write_text(f"#!{sys.executable}\nimport time; time.sleep(60)")
    engine.chmod(0o755)
    for name, fake in (("root", lambda: tmp_path), ("_engine", lambda since=0: engine), ("installed", lambda name: True)):
        monkeypatch.setattr(locallm, name, fake)
    server, got = locallm.LocalServer(), []
    loading = threading.Thread(target=lambda: got.append(server.ensure("text-edit-0.8b")))
    loading.start()
    while not server.running:
        time.sleep(0.01)
    t = time.monotonic()
    server.close()
    loading.join(5)
    assert time.monotonic() - t < 2 and got == [False] and not server.running
    assert not server.ensure("text-edit-0.8b"), "and it doesn't start again"


def test_the_engine_may_not_fill_the_memory_with_earlier_prompts(tmp_path, monkeypatch):
    """llama.cpp's own default is 8 GB of main memory, on top of the model."""
    started = []

    class Ended:
        pid, returncode, stdin = 1, 1, None

        def __init__(self, cmd, **_):
            started.append(cmd)

        def poll(self):
            return 1

        kill = wait = lambda self, *_: 1
    monkeypatch.setattr(locallm.subprocess, "Popen", Ended)
    monkeypatch.setattr(locallm, "_engine", lambda since=0: tmp_path / "llama-server")
    monkeypatch.setattr(locallm, "root", lambda: tmp_path)
    for name in locallm._ALL:
        locallm.LocalServer()._launch(name)
        assert int(started[-1][started[-1].index("--cache-ram") + 1]) <= 512


@pytest.mark.skipif(sys.platform == "win32", reason="uses a script as the server")
def test_it_starts_behind_a_proxy(tmp_path, monkeypatch):
    """A proxy for the whole computer can't reach a server on this one. Asking it whether the engine is ready would take a minute, and then there was no built-in model."""
    engine = tmp_path / "llama-server"
    engine.write_text(f"#!{sys.executable}\nimport sys\nfrom http.server import BaseHTTPRequestHandler, HTTPServer\n"
                      "class H(BaseHTTPRequestHandler):\n def do_GET(self):\n  self.send_response(200); self.end_headers()\n"
                      "HTTPServer(('127.0.0.1', int(sys.argv[sys.argv.index('--port') + 1])), H).serve_forever()\n")
    engine.chmod(0o755)
    for name, value in (("root", lambda: tmp_path), ("_engine", lambda since=0: engine), ("_file", lambda name: tmp_path / "model"), ("installed", lambda name: True)):
        monkeypatch.setattr(locallm, name, value)
    for v in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    s = locallm.LocalServer()
    try:
        assert s.ensure("text-edit-2b")
    finally:
        s.close()


def test_the_best_notes_model_is_used_unless_another_was_chosen(monkeypatch):
    here = set()
    monkeypatch.setattr(locallm, "installed", lambda m: m in here)
    assert locallm.for_notes() == ""
    here.add("qwen3.5-4b")
    assert locallm.for_notes() == locallm.for_notes("qwen3.5-9b") == "qwen3.5-4b"  # the chosen one was deleted, or is still on its way
    here.add("qwen3.5-9b")
    assert locallm.for_notes() == "qwen3.5-9b" and locallm.for_notes("qwen3.5-4b") == "qwen3.5-4b"
    for memory, best in ((16, "qwen3.5-4b"), (31, "qwen3.5-9b")):
        monkeypatch.setattr(locallm, "memory_gb", lambda m=memory: m)
        assert locallm.recommended_for_notes() == best
