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
        pid, returncode, stdin, _handle = 1, 1, None, 0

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
        assert "--sleep-idle-seconds" not in started[-1], "the engine would fall asleep by a clock of its own, and somebody would wait until it's awake"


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


# --- one clock, and more than one chance ------------------------------------------------------------------------

@pytest.fixture
def engine(tmp_path, monkeypatch):
    """A stand-in for llama.cpp's server. Files in its folder say how it behaves: "no room" (on the graphics chip), "loading" and "deaf"."""
    if sys.platform == "win32":
        pytest.skip("uses a script as the server")
    path = tmp_path / "llama-server"
    path.write_text(f"#!{sys.executable} -S\n" + """import os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
ThreadingHTTPServer.server_bind = TCPServer.server_bind  # or it looks for the computer's name first, which takes many seconds on a Mac
here = lambda name: os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), name))
chip = "none" not in sys.argv
print("chip" if chip else "processor", file=open(__file__ + ".log", "a"))
if chip and here("no room"): sys.exit(1)
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        while here("deaf"): pass
        self.send_response(503 if here("loading") else 200); self.end_headers()
    def log_message(self, *a): pass
ThreadingHTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
""")
    path.chmod(0o755)
    for name, value in (("root", lambda: tmp_path), ("_engine", lambda since=0: path), ("_file", lambda name: tmp_path / "model"), ("installed", lambda name: True), ("ON_PROCESSOR", set())):
        monkeypatch.setattr(locallm, name, value)
    made = []

    def server(**options):
        made.append(locallm.LocalServer(**options))
        return made[-1]
    server.folder = tmp_path
    server.starts = lambda: (tmp_path / "llama-server.log").read_text().split()
    yield server
    for s in made:
        s.close()


def until(what, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not what():
        time.sleep(0.01)
    return what()


def test_a_model_never_leaves_while_somebody_waits_for_it(engine):
    """Notes on a slow computer take longer than the five minutes after which the model goes when nobody uses it."""
    s = engine(idle=0.4)
    assert s.ensure("qwen3.5-4b")
    with s.busy():
        time.sleep(0.7)
        assert s.running
    time.sleep(0.2)
    assert s.running and until(lambda: not s.running, 1), "the time without use begins after the answer"
    assert s.ensure("qwen3.5-4b")
    with s.busy():
        s.stop()
        assert not s.running, "but whoever says so ends it at once"


def test_one_failure_with_the_graphics_chip_is_not_for_ever(engine, monkeypatch):
    (engine.folder / "no room").touch()
    s = engine()
    assert s.ensure("cohere-2b") and s.on_processor
    (engine.folder / "no room").unlink()
    assert s.ensure("cohere-2b") and s.on_processor and engine.starts() == ["chip", "processor"], "not at once"
    assert any(getattr(t, "interval", 0) == locallm.AGAIN_S + 1 for t in threading.enumerate()), "but later, by itself"
    monkeypatch.setattr(locallm, "AGAIN_S", -1)  # and this is later
    with s.busy():
        s._try_again()
        assert s.ensure("cohere-2b") and s.on_processor, "nobody loses an answer over it"
    s._try_again()
    assert s.running and not s.on_processor and engine.starts() == ["chip", "processor", "chip"]


def test_a_driver_that_always_crashes_is_tried_three_times(engine, monkeypatch):
    monkeypatch.setattr(locallm, "AGAIN_S", -1)
    monkeypatch.setattr(locallm.LocalServer, "_try_again", lambda self: None)
    (engine.folder / "no room").touch()
    s = engine()
    for _ in range(5):
        assert s.ensure("cohere-2b") and s.on_processor
    assert engine.starts() == ["chip", "processor"] * 3


def test_a_slow_load_is_no_failure(engine, monkeypatch):
    slow = 3 if sys.platform == "darwin" else 1  # GitHub's Macs take a while to start anything
    monkeypatch.setattr(locallm, "SILENT_S", 0.6 * slow)
    (engine.folder / "loading").touch()
    threading.Timer(1.5 * slow, (engine.folder / "loading").unlink).start()
    s, begun = engine(), time.monotonic()
    assert s.ensure("cohere-2b") and not s.on_processor and time.monotonic() - begun > 1.4 * slow and engine.starts() == ["chip"]
    monkeypatch.setattr(locallm, "SILENT_S", 0.3)
    (engine.folder / "deaf").touch()
    assert not engine().ensure("cohere-2b"), "one that says nothing at all hangs"


def test_two_models_that_need_the_same_engine_fetch_it_once(tmp_path, monkeypatch):
    fetched, both = [], ("text-edit-2b", "text-edit-0.8b")

    def fetch(url, to, sha, step, stopped):
        part = to.with_name(to.name + ".part")
        with open(part, "x") as f:  # two of them into one file would damage each other's
            time.sleep(0.5)
            f.write("x")
        fetched.append(to.name)
        part.rename(to)

    class Packed:
        def __init__(self, path):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def extractall(self, to, **_):
            to.mkdir()
            (to / ("llama-server.exe" if locallm.WINDOWS else "llama-server")).write_text("")
    monkeypatch.setattr(locallm, "root", lambda: tmp_path)
    monkeypatch.setattr(locallm, "_fetch", fetch)
    monkeypatch.setattr(locallm, "_runtime", lambda: (13683, "x.tar.gz", "", 1))
    monkeypatch.setattr(locallm.tarfile, "open", Packed)
    both_at_once = [threading.Thread(target=locallm.download, args=(name, lambda *a: None)) for name in both]
    for t in both_at_once:
        t.start()
    time.sleep(0.05)
    locallm.download("text-edit-2b", lambda *a: None, stopped=lambda: True)
    assert not fetched, "Cancel doesn't wait for the other one"
    for t in both_at_once:
        t.join(5)
    assert all(map(locallm.installed, both)) and sum("bin" in name for name in fetched) == 1


def test_a_model_is_used_once_before_anybody_needs_it(engine):
    s, done = engine(), []
    s.first = lambda: done.append(s.running)
    assert s.ensure("cohere-2b") and s.ensure("cohere-2b") and done == [True]
    s.stop()
    with s.busy():
        assert s.ensure("cohere-2b") and done == [True], "somebody waits already, so it's their turn at once"
