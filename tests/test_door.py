"""The socket through which other programs talk to the app: nobody there can make it stand still, or keep it busy for nothing."""
import itertools
import json
import os
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalSocket

from sotto import agent, app, ask, hooks, serve
from test_start import running, soon  # noqa: F401


class Hub(QObject):
    answered = Signal(object, str)


@pytest.fixture
def door(running):  # noqa: F811
    """The app, and a way to be a program that talks to it."""
    running.obeyed, there = [], []
    running._obey = lambda c, cmd: running.obeyed.append(cmd)

    def come(*pieces):
        s = QLocalSocket()
        s.connectToServer(app.SOCKET)
        assert s.waitForConnected(1000)
        there.append(s)
        for p in pieces:
            s.write(p)
            s.flush()
            running.pump(0.05)
        return s

    def pump(seconds, until=lambda: False):
        longest, last, end = 0.0, time.monotonic(), time.monotonic() + seconds
        while time.monotonic() < end and not until():
            running.qt.processEvents()
            now = time.monotonic()
            longest, last = max(longest, now - last), now
            time.sleep(0.001)
        return longest
    running.pump, running.come = pump, come
    yield running
    for s in there:
        s.abort()


def test_whoever_says_nothing_holds_nobody_up(door):
    door.come()
    door.come(b'json\t{"do": ')  # and nothing more
    assert door.pump(0.8) < 0.2 and door.obeyed == []  # it used to be 0.3 s each time, and the dictation key waits in the same thread
    door.come(b"toggle")
    assert door.obeyed == ["toggle"]


def test_a_message_may_come_in_pieces(door):
    door.come(b'json\t{"do": "session", "names": ["', b"a" * 100_000, b'"]}', b"\n")
    door.pump(1, lambda: door.obeyed)
    assert len(door.obeyed) == 1 and len(door.obeyed[0]) > 100_000 and json.loads(door.obeyed[0][5:])["do"] == "session"
    door.come("transcribe\t/tmp/café.wav".encode())
    assert door.obeyed[1] == "transcribe\t/tmp/café.wav"


def test_a_silent_one_is_sent_away_after_a_while(door, monkeypatch):
    timer = app.QTimer
    monkeypatch.setattr(app, "QTimer", lambda parent, interval, singleShot: timer(parent, interval=interval // 50, singleShot=singleShot))
    s = door.come()
    door.pump(2, lambda: s.state() != QLocalSocket.LocalSocketState.ConnectedState)
    assert s.state() != QLocalSocket.LocalSocketState.ConnectedState


def test_the_agents_name_is_known_before_the_app_is_called(monkeypatch):
    """Asking the terminal for it can take longer than the app waits, and then the card was lost."""
    order = []
    monkeypatch.setattr(hooks.route, "my_name", lambda folder: order.append("name") or "importer")
    monkeypatch.setattr(agent, "connect", lambda timeout: order.append("app") or SimpleNamespace(write=lambda words: order.append(json.loads(words[5:])["name"]), read=lambda n: b""))
    q = {"session_id": "s", "cwd": "/", "hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "ls"}}
    hooks._pass_on(hooks.AGENTS["claude"], "claude", q, hooks._State())
    assert order == ["name", "app", "importer"]


def test_the_microphone_closes_when_the_program_that_asked_goes_away():
    cancelled = []

    def listen(folder, reply, asking=False):
        engine.recorder, engine.session = True, SimpleNamespace(reply=reply)
        return True
    engine = SimpleNamespace(recorder=None, session=None, listen=listen, write_down=lambda: None, cancel=lambda silent: cancelled.append(silent))
    a = SimpleNamespace(_asking={}, _serial=itertools.count(1), hub=Hub(), engine=engine)
    a.hub.answered.connect(lambda key, answer: app.App._answer(a, key, answer))

    def asks():
        left = []
        c = SimpleNamespace(disconnected=SimpleNamespace(connect=left.append), write=lambda b: None, flush=lambda: None, disconnectFromServer=lambda: left[0]())
        app.App._request(a, c, '{"do": "listen"}')
        return left[0]
    asks()()
    assert cancelled == [True] and not a._asking
    asks()  # this one gets its answer, and hangs up then
    engine.session.reply({"text": "Hello."})
    asks()
    engine.session = SimpleNamespace(reply=None)  # the user has begun a dictation of their own
    next(iter(a._asking))
    assert cancelled == [True]


def test_no_answer_in_time_is_not_the_same_as_no_app(monkeypatch, capsys, tmp_path):
    class Busy(socket.socket):
        def __init__(self):
            super().__init__(socket.AF_INET)

        sendall = lambda self, data: None  # noqa: E731

        def recv(self, n):
            raise TimeoutError
    monkeypatch.setattr(agent, "connect", lambda timeout: Busy())
    assert "no answer in time" in agent.ask({"do": "x"})["error"]
    monkeypatch.setattr(ask, "for_agent", lambda q: pytest.fail("a second copy of the model"))
    for tool, a in (("ask_by_voice", {"question": "Which?"}), ("ask_memory", {"question": "Which?"}), ("recall_session", {})):
        assert agent._call(tool, a) == ("There was no answer in time", True)
    for command in (agent.recap, agent.handoff, agent.record, agent.capture):
        assert command([]) == 1 and "There was no answer in time" in capsys.readouterr().err


class Speech:
    def __init__(self):
        self.heard = 0

    def transcribe(self, model, pcm, language):
        self.heard += 1
        time.sleep(0.05)
        return "words"


def test_sound_is_not_worked_through_for_a_program_that_has_gone(monkeypatch):
    models = serve.Models.__new__(serve.Models)
    models.speech, models.listening = Speech(), lambda: ["parakeet-en"]
    monkeypatch.setattr(serve.audio, "pieces", lambda source: ((i * 20.0, bytes(640)) for i in range(60)))
    monkeypatch.setattr(serve.audio, "FileSource", lambda sound: sound)
    server = serve.Server(("127.0.0.1", 0), type("H", (serve.Handler,), {"models": models}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    body = b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n\r\nsound\r\n--x--\r\n'
    with socket.create_connection(server.server_address) as c:
        c.sendall(b"POST /v1/audio/transcriptions HTTP/1.1\r\nHost: localhost\r\nContent-Type: multipart/form-data; boundary=x\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        assert soon(lambda: models.speech.heard > 2)
    time.sleep(0.3)
    heard = models.speech.heard
    time.sleep(0.3)
    assert models.speech.heard == heard < 20
    server.shutdown()
    server.server_close()


def through(code, given=b""):
    """A program with input and output as a program gets them on Windows, from another one."""
    return subprocess.run([sys.executable, "-c", code], input=given, capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252:strict", "PYTHONUTF8": "0"}, timeout=60).stdout.decode()


def test_every_language_gets_through_on_windows_too():
    said = "import sys; from sotto import agent, __main__ as m; agent.recap = lambda a: print('Zażółć 日本') or 0; sys.argv = ['sotto', 'recap']; m.main()"
    assert through(said).strip() == "Zażółć 日本"
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "“café”", "arguments": {}}}  # the last byte of a closing quote means nothing in that code page
    got = through("import sys; from sotto import __main__ as m; sys.argv = ['sotto', 'mcp']; m.main()", json.dumps(call, ensure_ascii=False).encode() + b"\n")
    assert "There is no tool called “café”" in got
    asked = "import sys; from sotto import ask, __main__ as m; ask.run = lambda a: print(sys.stdin.read()) or 0; sys.argv = ['sotto', 'ask']; m.main()"
    assert through(asked, b"\xef\xbb\xbf" + "Wo ist das “Öl”?".encode()).strip() == "Wo ist das “Öl”?"
