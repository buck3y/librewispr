"""There is only ever one copy, and it never fails to start without a word."""
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from sotto import app, start

HOLD = "import sys, time; from pathlib import Path; from sotto.start import lock; f = lock(Path(sys.argv[1])); print(bool(f), flush=True); time.sleep(60)"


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
def running(tmp_path, monkeypatch):
    """The part of the app that answers other programs, without the rest."""
    monkeypatch.setattr(app, "SOCKET", f"sotto-test-{tmp_path.name}"[:40])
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
