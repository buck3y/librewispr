"""A picture that was just copied goes in before what is said to a coding agent. With real agents and a real clipboard: tests/tools/picture.py."""
import os
import shutil
import sys
import time

import pytest
from PySide6.QtCore import QMimeData, QObject, QTimer, Signal
from PySide6.QtGui import QColor, QImage

from sotto import config, picture, project, route
from test_paste import desk  # noqa: F401

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="looks into /proc")


@pytest.mark.parametrize("fronts, kind", [
    ([{5: "claude", 6: "sotto"}], "claude"),   # with a helper of its own
    ([{5: "2.1.356"}], "claude"),              # its file is named after its version
    ([{5: "claude.exe"}], "claude"),           # from npm, on every system
    ([{5: "bash"}], ""),
    ([{5: "aider"}], ""),                      # takes no pictures this way
    ([{5: "claude"}, {9: "bash"}], ""),        # two tabs, and it isn't sure which one is in front
    ([{5: "claude"}, {9: "claude"}], "claude"),
    ([{5: "herdr"}], "pi"), ([{5: "tmux: client"}], ""), ([{5: "ssh"}], ""), ([], "")])
def test_which_agent_is_in_front(monkeypatch, fronts, kind):
    monkeypatch.setattr(picture, "TAKES", {"claude", "pi"})
    monkeypatch.setattr(route, "in_front", lambda program, client: {"herdr": "pi"}.get(program, ""))
    desktop = type("Desktop", (), {"in_front": staticmethod(lambda target: fronts)})
    assert picture.agent(desktop, {"title": ""}) == kind


@pytest.mark.parametrize("title, kind", [("\u2733 Claude Code", "claude"), ("\u2802 Fix the upload", "claude"), ("runner \u2014 \u2733 Claude Code \u2014 claude \u2014 80\u00d724", "claude"),
                                         ("bash", ""), ("runner \u2014 -zsh \u2014 80\u00d724", ""), ("claude notes.txt", "")])
def test_with_several_tabs_the_title_says_it(title, kind):
    desktop = type("Desktop", (), {"in_front": staticmethod(lambda target: [{5: "claude"}, {9: "bash"}])})
    assert picture.agent(desktop, {"title": title}) == kind


@linux
def test_agents_behind_herdr_and_tmux(monkeypatch):
    says = {"herdr": '{"result": {"agents": [{"agent": "claude", "focused": false}, {"agent": "pi", "focused": true}]}}', "tmux": "7\tclaude\t/dev/pts/9\t0\n8\tbash\t/dev/pts/8\t0\n9\tclaude\t/dev/pts/7\t1\n"}
    monkeypatch.setattr(route, "_run", lambda name, *a, **k: (True, says[name]))
    me = os.getpid()
    monkeypatch.setattr(project.Path, "read_bytes", lambda self: b"herdr\0")
    assert route.in_front("herdr", me) == "pi"
    monkeypatch.setattr(project.Path, "read_bytes", lambda self: b"herdr\0--remote\0somewhere\0")
    assert route.in_front("herdr", me) == ""  # that one runs on another computer
    assert [route.in_front("tmux", n) for n in (7, 8, 9, 10)] == ["claude", "", "", ""]  # 9 is reading back
    says["herdr"] = "it answers differently now"
    monkeypatch.setattr(project.Path, "read_bytes", lambda self: b"herdr\0")
    assert route.in_front("herdr", me) == ""


@linux
def test_what_runs_in_the_foreground_of_a_terminal(tmp_path):
    import pty
    shutil.copy(shutil.which("sleep"), tmp_path / "claude")
    pid, fd = pty.fork()
    if not pid:
        os.execv(str(tmp_path / "claude"), ["claude", "20"])
    try:
        end = time.monotonic() + 3
        while not any("claude" in f.values() for f in project.in_front(os.getpid())) and time.monotonic() < end:
            time.sleep(0.02)
        assert {pid: "claude"} in project.in_front(os.getpid())
    finally:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
        os.close(fd)


def test_what_runs_in_the_foreground_on_a_mac(monkeypatch):
    lines = """    1     0     1     0 ??       launchd
  400     1   400     0 ??       Terminal
  401   400   401   403 ttys001  login
  402   401   402   403 ttys001  zsh
  403   402   403   403 ttys001  claude
  404   403   403   403 ttys001  node
  500     1   500     0 ??       iTermServer-3.5.1
  501   500   501   501 ttys002  zsh
"""
    says = {"-axo": lines, "-o": "node /opt/sotto-helper.js"}
    monkeypatch.setattr(project, "MAC", True)
    monkeypatch.setattr(project.subprocess, "run", lambda c, **k: type("Done", (), {"stdout": says[c[1]]}))
    monkeypatch.setattr(project.os, "stat", lambda path: type("Stat", (), {"st_atime": 100.0}))
    assert project.in_front(400) == [{403: "claude", 404: "sotto-helper"}]
    assert project.in_front(499, "iTermServer") == [{501: "zsh"}]


class Signals(QObject):
    dataChanged = Signal()


@pytest.fixture
def agent(desk, monkeypatch):  # noqa: F811
    """A terminal with an agent in it, which comes for the picture as soon as the keys for it are pressed."""
    w, board, order = desk, desk.board, []
    w.spaces = []
    w.sig, w.order, w.kind, w.on = Signals(), order, "claude", {"image/png": b"PICTURE"}
    board.dataChanged = w.sig.dataChanged
    monkeypatch.setattr(picture, "QGuiApplication", type("App", (), {"clipboard": staticmethod(lambda: board)}))
    monkeypatch.setattr(picture, "agent", lambda desktop, target: w.kind)
    for name, on in (("LINUX", True), ("MAC", False)):  # the stand-in is like X11
        monkeypatch.setattr(picture, name, on)
    w.desk.front = {"class": "ghostty", "title": "", "terminal": True, "window": 1, "pid": 5}
    w.desk.read_clipboard = lambda found, until: (found.update(w.on), True)[1]
    w.desk.paste_picture = lambda target, space=False: w.spaces.append(space) or QTimer.singleShot(20, lambda: order.append(bytes(board.mimeData().data("image/png"))))
    paste = w.desk.paste
    w.desk.paste = lambda target: (paste(target), order.append("words"))
    w.engine.config.data["picture_along"] = True
    w.engine.picture = picture.Picture(w.engine)

    def copy(on=None):
        w.on = on or w.on
        monkeypatch.setattr(board, "ownsClipboard", lambda: False)
        w.sig.dataChanged.emit()
        monkeypatch.setattr(board, "ownsClipboard", lambda: True)
        w.engine._copied = None

    def said(words="Look at this."):
        order.clear()
        w.engine._started = time.monotonic()
        w.say(words)
        assert w.wait(lambda: w.engine._ours is None, 3)
        return list(order)
    w.copy, w.said = copy, said
    return w


def test_first_the_picture_then_the_words(agent):
    agent.copy()
    assert agent.said() == [b"PICTURE", "words"] and agent.desk.pasted == ["Look at this."]
    assert bytes(agent.board.mimeData().data("image/png")) == b"PICTURE"  # and it's back where it was
    assert agent.said("Once more.") == ["words"]
    agent.copy()  # a clipboard manager offers it again
    assert agent.said() == ["words"]
    agent.copy({"image/png": b"ANOTHER"})
    assert agent.said() == [b"ANOTHER", "words"]


@pytest.mark.parametrize("on", [{"UTF8_STRING": b"text"}, {"UTF8_STRING": b"1\t2", "image/png": b"PICTURE"}, {"text/uri-list": b"file:///tmp/a.png", "image/png": b"PICTURE"}, {}])
def test_only_a_picture(agent, on):
    agent.on = on
    agent.copy()
    assert agent.said() == ["words"]


@pytest.mark.parametrize("kind, words", [("claude", "Look at this."), ("opencode", "Look at this."), ("pi", " Look at this."), ("codex", " Look at this.")])
def test_the_words_keep_their_distance(agent, kind, words):
    agent.kind = kind
    agent.copy()
    agent.said()
    assert agent.desk.pasted == [words] and agent.spaces == [False]
    agent.copy({"image/png": b"ANOTHER"})
    agent.said("And this.")
    assert agent.desk.pasted[-1] == words.replace("Look at", "And") and agent.spaces == [False, True]  # right after our own words


def test_it_waits_for_an_agent(agent):
    agent.kind = ""  # a shell, where these keys mean something else
    agent.copy()
    assert agent.said() == ["words"]
    agent.kind = "claude"
    assert agent.said() == [b"PICTURE", "words"]


def test_not_when_it_was_pasted_by_hand(agent):
    agent.copy()
    assert agent.engine.keys.watch_paste
    agent.engine._on_key("pasted", time.monotonic())
    assert not agent.engine.keys.watch_paste and agent.said() == ["words"]
    agent.copy()
    assert agent.said() == ["words"]


@pytest.mark.parametrize("comes", [False, True])
def test_neither_the_picture_nor_the_words_go_into_another_window(agent, comes):
    """Somebody goes on to another window before the keys for the picture, or while the agent takes its time to come for it."""
    e, d, come = agent.engine, agent.desk, agent.desk.paste_picture
    agent.copy()
    s = e._new_session(d.front)
    e._started = time.monotonic()
    d.paste_picture = lambda target, space=False: (agent.order.append("keys"), QTimer.singleShot(300, lambda: come(target)))
    e.pending.append(s)
    e._on_done(s, {"raw": "Look.", "text": "Look.", "polished": False})
    assert agent.wait(lambda: "keys" in agent.order if comes else isinstance(e._ours, picture.Handed), 2)
    d.front = {**d.front, "window": 2}
    assert agent.wait(lambda: e.notice.startswith("The window changed") and not e.working, 3)
    assert not d.pasted and agent.order == (["keys", b"PICTURE"] if comes else []) and agent.board.text() == "Look."


def test_nobody_gets_it_unasked():
    assert config.DEFAULTS["picture_along"] is False
    assert "picture_first" not in config.DEFAULTS  # 0.9.3 stored that as on for everybody, so it must not count any more


def test_not_an_old_one_and_not_when_it_is_off(agent):
    agent.copy()
    agent.engine.picture._at -= picture.FRESH_S + 1
    assert agent.said() == ["words"]
    agent.copy({"image/png": b"ANOTHER"})
    agent.engine.config.data["picture_along"] = False
    assert agent.said() == ["words"]


def test_an_agent_that_does_not_come_for_it(agent, monkeypatch):
    monkeypatch.setattr(picture, "FETCH_S", 0.1)
    agent.desk.paste_picture = lambda target, space: None
    agent.copy()
    assert agent.said() == ["words"] and agent.desk.pasted == ["Look at this."]


def test_the_words_never_overtake_the_picture(agent):
    """The first time, an agent may take seconds to come for it."""
    come = agent.desk.paste_picture
    agent.desk.paste_picture = lambda target, space: QTimer.singleShot(1100, lambda: come(target))
    agent.copy()
    assert agent.said() == [b"PICTURE", "words"] and agent.engine.picture.took > 1


def test_on_a_mac_only_what_others_copy_is_new(agent, monkeypatch):
    """There the clipboard only has a number that goes up, also when it's us."""
    monkeypatch.setattr(picture, "MAC", True)
    p, serial = agent.engine.picture, [1]
    agent.desk.clipboard_serial = lambda: serial[0]
    p.ours()
    agent.engine._ours, serial[0] = object(), 2  # our words are on it
    p._changed()
    assert not p.waiting()
    agent.engine._ours, serial[0] = None, 3  # and now what was there before
    p.ours()
    p._changed()
    assert not p.waiting()
    serial[0] = 4
    p._changed()
    agent.engine._started = time.monotonic()
    assert p.waiting()


def test_looking_for_the_agent_never_holds_the_words_up(agent, monkeypatch):
    monkeypatch.setattr(picture, "FIND_S", 0.1)
    monkeypatch.setattr(picture, "agent", lambda desktop, target: time.sleep(1))
    agent.copy()
    begun = time.monotonic()
    agent.said()
    assert agent.desk.pasted == ["Look at this."] and time.monotonic() - begun < 3

    def fails(desktop, target):
        raise OSError
    monkeypatch.setattr(picture, "agent", fails)
    assert agent.said("Again.") == ["words"]


def test_a_picture_in_the_form_of_windows_and_macos(monkeypatch):
    monkeypatch.setattr(picture, "LINUX", False)

    class Live(QMimeData):
        """Makes a new picture each time it's asked, as the clipboard there does."""
        def __init__(self, colour):
            super().__init__()
            self.colour = colour

        def formats(self):
            return [picture.IMAGE]

        def hasFormat(self, kind):
            return kind == picture.IMAGE

        def retrieveData(self, kind, type_):
            image = QImage(1600, 1000, QImage.Format.Format_ARGB32)
            image.fill(QColor(self.colour))
            return image
    mark = picture.Picture._mark
    marks = {c: {mark(Live(c), picture.kind_of(Live(c))) for _ in range(20)} for c in ("#c89a3c", "#1c3d6e")}
    assert all(len(m) == 1 for m in marks.values()) and marks["#c89a3c"] != marks["#1c3d6e"]
    assert mark(QMimeData(), picture.IMAGE) == b""  # another program has the clipboard


def test_a_picture_of_a_drawing_program_is_not_the_same_as_text():
    data = QMimeData()
    data.setData("image/svg+xml", b"<svg/>")
    assert picture.kind_of(data) == "" and picture.kind_of(None) == ""
