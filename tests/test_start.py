"""There is only ever one copy, and it never fails to start without a word."""
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from sotto import app, start
from sotto.system import WINDOWS

HOLD = "import sys, time; from pathlib import Path; from sotto.start import lock; f = lock(Path(sys.argv[1])); print(bool(f), flush=True); time.sleep(60)"


def short():
    """A name for a socket. On a Mac, the path has room for 104 characters, and the folder of the tests takes 78."""
    return f"st-{time.time_ns() // 1000 % 10**9}"


def soon(what, seconds=10):
    end = time.monotonic() + seconds
    while not (got := what()) and time.monotonic() < end:
        time.sleep(0.02)
    return got


def test_one_copy_has_the_place_and_a_crash_leaves_nothing_behind(tmp_path):
    place = tmp_path / "data" / "running"
    other = subprocess.Popen([sys.executable, "-c", HOLD, str(place)], stdout=subprocess.PIPE, text=True)
    assert other.stdout.readline().strip() == "True" and start.lock(place) is None
    other.kill()  # it never got to clean up
    other.communicate()
    mine = soon(lambda: start.lock(place))
    assert mine and start.lock(place) is None
    mine.close()
    start.lock(place).close()


def test_no_room_for_the_file_is_no_other_copy(tmp_path):
    (tmp_path / "data").write_text("a file where the folder should be")
    assert start.lock(tmp_path / "data" / "running")


@pytest.fixture
def place(tmp_path, monkeypatch):
    monkeypatch.setattr(start, "DATA_DIR", tmp_path)
    monkeypatch.setattr(start, "WAIT_S", 1)
    return tmp_path / "running"


def test_a_second_start_waits_until_the_first_has_come_up(place):
    first, answers = start.lock(place), [None, None, b"here"]
    assert start.alone(lambda what, wait: answers.pop(0)) is None and not answers
    first.close()


def test_a_copy_that_is_closing_is_waited_for_and_replaced(place):
    old, answers = start.lock(place), [b"", b"", b"", None]  # it hangs up, however often it's asked

    def ask(what, wait):
        if len(answers) == 1:
            old.close()
            return None
        return answers.pop(0)
    mine = start.alone(ask)
    assert mine and start.lock(place) is None
    mine.close()


def test_a_copy_that_hangs_is_said_and_not_waited_for_for_ever(place, monkeypatch):
    first, said = start.lock(place), []
    monkeypatch.setattr(start, "say", lambda why: said.append(why) or 1)
    monkeypatch.setattr(app, "send", lambda what, wait: None)
    assert start.run(["librewispr"]) == 1 and "doesn't answer" in said[0]
    first.close()


def test_an_older_version_that_knows_no_lock_is_noticed(place):
    asked = []
    assert start.alone(lambda what, wait: asked.append(what) or b"") is None and asked == ["show", "show"]
    answers = [b"", None]  # but this one was just closing
    mine = start.alone(lambda what, wait: answers.pop(0))
    assert mine
    mine.close()


@pytest.fixture
def running(monkeypatch):
    """The part of the app that answers other programs, without the rest."""
    monkeypatch.setattr(app, "SOCKET", short())
    qt, shown = QApplication.instance() or QApplication([]), []
    a = SimpleNamespace(qt=qt, shown=shown, show=lambda: shown.append(True), engine=SimpleNamespace(**dict.fromkeys(("toggle", "cancel", "pasteLast", "typeLast"))), notes=SimpleNamespace(toggle=None),
                        fix=SimpleNamespace(open=None), _words_changed=None)
    a._command, a._obey = lambda: app.App._command(a), lambda *q: app.App._obey(a, *q)
    app.App._listen(a)
    yield a
    if hasattr(a, "sock"):
        a.sock.close()


def asks(a, what, name=""):
    """Another copy, in a program of its own."""
    code = "import sys; from sotto import app; app.SOCKET = sys.argv[1]; print(app.send(sys.argv[2], 10), flush=True)"
    return subprocess.Popen([sys.executable, "-c", code, name or app.SOCKET, what], stdout=subprocess.PIPE, text=True)


def test_the_running_copy_answers_and_opens_its_window(running):
    for what, windows in (("here", 0), ("show", 1)):  # one that is started hidden, as at login, opens nothing
        other = asks(running, what)
        assert soon(lambda: running.qt.processEvents() or other.poll() is not None, 30)
        assert other.communicate()[0].strip() == "b'here'" and len(running.shown) == windows


def test_a_copy_that_quits_at_that_moment_doesnt_answer(running):
    running.show = running.qt.quit  # the two arrive together
    other = asks(running, "show")
    QTimer.singleShot(30_000, running.qt.quit)
    running.qt.exec()
    running.sock.close()
    del running.sock  # as when the program has ended
    assert other.communicate(timeout=20)[0].strip() == "b''"


def test_the_other_name_of_the_screen_leads_to_the_same_copy(running):
    app.presence.tell("idle", running.sock.fullServerName())
    other = asks(running, "here", "sotto-test-nobody:0.0")
    assert soon(lambda: running.qt.processEvents() or other.poll() is not None, 30) and other.communicate()[0].strip() == "b'here'"
    app.presence.gone()


@pytest.mark.skipif(sys.platform == "win32", reason="its pipes have no path")
def test_a_long_folder_for_temporary_files_doesnt_hide_the_app(running, tmp_path, monkeypatch):
    long = tmp_path / ("long" * 30)
    long.mkdir()
    running.sock.close()
    monkeypatch.setenv("TMPDIR", str(long))
    app.App._listen(running)
    assert running.sock.fullServerName() == f"/tmp/{app.SOCKET}" and running.sock.isListening()


def test_only_on_linux_the_socket_is_named_after_the_screen():
    """XQuartz sets DISPLAY on a Mac, for every program and to a path. With that in its name there was no socket, and a second start found nobody."""
    code = "import sotto.system as s; s.LINUX = False; from sotto import app; print(app.SOCKET)"
    said = subprocess.run([sys.executable, "-c", code], env={**os.environ, "DISPLAY": "/private/tmp/com.apple.launchd.x/org.xquartz:0"}, capture_output=True, text=True).stdout.strip()
    assert said.startswith("sotto-") and "/" not in said


COPY = """
import sys, time
from types import SimpleNamespace as Some
from PySide6.QtWidgets import QApplication
from sotto import app, start
from sotto.system import WINDOWS
app.SOCKET, slow = sys.argv[1], float(sys.argv[2])


class App:
    \"\"\"The real start and the real door, and nothing behind it.\"\"\"
    _listen, _command, _obey = app.App._listen, app.App._command, app.App._obey

    def __init__(self, argv, hidden):
        time.sleep(0.4)
        self.qt, self.show, self._words_changed = QApplication(argv), lambda: None, None
        self.engine = Some(toggle=None, cancel=None, pasteLast=None, typeLast=None)
        self.notes, self.fix = Some(toggle=None), Some(open=None)
        self._listen()
        print("up", flush=True)

    def run(self):
        code = self.qt.exec()
        self.sock.close()
        time.sleep(slow)
        print("closed", flush=True)
        return code


app.App = App
sys.exit(start.run(["librewispr"]))
"""


def test_several_starts_at_once_leave_one_copy_and_a_restart_leaves_one_too(tmp_path):
    name, copies = short(), []

    def go():
        copies.append(subprocess.Popen([sys.executable, "-c", COPY, name, "1.5"], stdout=(tmp_path / f"{len(copies)}.txt").open("w"), env={**os.environ, "XDG_DATA_HOME": str(tmp_path)}))
        return copies[-1]

    def runs():
        return [p for p in copies if p.poll() is None]
    try:
        for _ in range(4):
            go()
        assert soon(lambda: len(runs()) == 1, 60) and [p.poll() for p in copies].count(0) == 3
        time.sleep(0.5)
        first = runs()[0]
        assert [f.read_text() for f in tmp_path.glob("*.txt")].count("up\n") == 1
        quit_ = subprocess.run([sys.executable, "-c", "import sys; from sotto import app; app.SOCKET = sys.argv[1]; app.send('quit')", name])
        assert quit_.returncode == 0
        new = go()  # while the first is still closing
        assert soon(lambda: first.poll() is not None, 20) and soon(lambda: (tmp_path / "4.txt").read_text() == "up\n", 20) and new.poll() is None
        new.kill()  # a crash
        new.wait()
        go()
        assert soon(lambda: (tmp_path / "5.txt").read_text() == "up\n", 20) and len(runs()) == 1
    finally:
        for p in runs():
            p.kill()


@pytest.mark.skipif(WINDOWS, reason="there, the user's own folder is closed to others")
def test_on_a_new_computer_nobody_else_can_look_into_the_folder(tmp_path):
    from sotto import rescue
    start.lock(tmp_path / "a/sotto/running").close()
    store, trouble = rescue.opened(tmp_path / "b/sotto/sotto.db")
    store.db.close()
    assert not trouble and [(tmp_path / f"{x}/sotto").stat().st_mode & 0o077 for x in "ab"] == [0, 0]


def test_the_self_test_leaves_the_running_app_alone(running, tmp_path):
    """It took over the socket, and from then on no command and no agent reached the app."""
    door = app.SOCKET
    code = ("import sys\nfrom sotto import app, selftest\nseen = []\nclass App:\n    def __init__(self, *_): seen.append(app.SOCKET); raise SystemExit\napp.App = App\n"
            "selftest.run([])\nprint(seen[0], file=sys.stderr)")
    said = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60).stderr.strip().splitlines()[-1]
    assert said.startswith("sotto-selftest-") and said != door
