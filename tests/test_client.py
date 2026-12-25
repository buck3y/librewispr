"""The server client against a small fake server."""
import json
import threading
import time
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from sotto import client as clients
from sotto import localstt
from sotto.client import Client, ServerError
from sotto.config import Config
from sotto.learn import Personal, Term

PCM = b"\0\0" * 16000


class Fake(BaseHTTPRequestHandler):
    seen: list = []
    picky = False  # refuse temperature and max_tokens, as current reasoning models do
    reply = "Send it by Thursday."
    waits: dict = {}  # how long somebody with this key has to wait

    def log_message(self, *a):
        pass

    def _send(self, code, body, kind="application/json"):
        self.send_response(code)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, json.dumps({"data": [{"id": "models/b"}, {"id": "a"}]}).encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers["content-length"]))
        if self.path.endswith("/audio/transcriptions"):
            Fake.seen.append(("stt", self.headers.get("authorization"), b"RIFF" in body))
            return self._send(200, b'{"text": " send it by friday  no wait thursday "}')
        d = json.loads(body)
        Fake.seen.append(("chat", self.headers.get("authorization"), d))
        if Fake.picky and "temperature" in d:
            return self._send(400, b'{"error": "temperature"}')
        time.sleep(Fake.waits.get(self.headers.get("authorization"), 0))
        reply = Fake.reply if isinstance(Fake.reply, str) else Fake.reply.pop(0)
        pieces = [reply[i:i + 4] for i in range(0, len(reply), 4)] if len(reply) > 400 else [reply]
        chunks = [{"choices": [{"delta": {"content": w}}]} for w in ("<think>hm</think>", *pieces)]
        self._send(200, b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks) + b"data: [DONE]\n\n", "text/event-stream")


@pytest.fixture
def client(tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Fake.seen, Fake.picky, Fake.reply, Fake.waits = [], False, "Send it by Thursday.", {}
    c = Config(tmp_path / "c.json")
    url = f"http://127.0.0.1:{srv.server_port}/v1"
    c.update({"stt_source": "server", "stt_url": url, "stt_key": "sk", "stt_model": "m", "llm_source": "server", "llm_url": url, "llm_key": "lk", "llm_model": "q"})
    yield Client(c)
    srv.shutdown()


def test_speech_then_cleanup(client):
    assert client.check()["ok"] and client.llm_ready
    heard = client.transcribe(PCM)
    assert heard == "send it by friday no wait thursday"
    assert client.clean(heard, "other", "formal", Personal()) == ("Send it by Thursday.", True)
    assert [s[:2] for s in Fake.seen] == [("stt", "Bearer sk"), ("chat", "Bearer lk")]


def test_models_that_refuse_settings_are_asked_again_plainly(client):
    Fake.picky = True
    assert client.polish("send it by friday no wait thursday", "other", "formal", []) == "Send it by Thursday."
    client.polish("send it by friday no wait thursday", "other", "formal", [])
    assert ["temperature" in s[2] for s in Fake.seen] == [True, False, False], "it should only learn this once"


def test_the_built_in_model_stands_in_when_the_server_is_away(client, monkeypatch):
    from sotto import locallm
    client.config.set("llm_guard", "big-model")  # which this server doesn't have loaded
    assert client.check()["clean"] == "unloaded" and client.polisher == ""
    monkeypatch.setattr(locallm, "installed", lambda n: n == "text-edit-0.8b")
    assert client.check()["clean"] == "standby" and client.polisher == "builtin"
    monkeypatch.setattr(client.local_llm, "ready", lambda name, wait: name == "text-edit-0.8b")
    client.local_llm.url, client.local_llm.key = client.config["llm_url"], "local"
    assert client.clean("send it by friday no wait thursday", "chat", "casual", Personal([Term("Qwen", uses=1)])) == ("Send it by Thursday", True)
    _, key, body = Fake.seen[-1]
    assert key == "Bearer local" and body["messages"][1]["content"] == "<transcript>\nsend it by friday no wait thursday\n</transcript>"
    assert "Qwen" in body["messages"][0]["content"] and "personal chat" in body["messages"][0]["content"]


def test_a_server_that_keeps_somebody_waiting_is_relieved(client, monkeypatch):
    """It was busy with something else, and every dictation waited five seconds for it, only to come out as it was heard."""
    from sotto import locallm
    client.check()
    Fake.waits = {"Bearer lk": 3}
    begun = time.monotonic()
    assert client.clean("send it by friday no wait thursday", "chat", "casual", Personal())[1] and 2 < time.monotonic() - begun, "nobody else is there"
    monkeypatch.setattr(locallm, "installed", lambda n: n == "text-edit-0.8b")
    monkeypatch.setattr(client.local_llm, "ready", lambda name, wait: True)
    client.local_llm.url, client.local_llm.key = client.config["llm_url"], "local"
    begun = time.monotonic()
    assert client.clean("send it by friday no wait thursday", "chat", "casual", Personal()) == ("Send it by Thursday", True)
    assert time.monotonic() - begun < 1.2 and Fake.seen[-1][1] == "Bearer local"
    assert Fake.seen[-1][2]["messages"][1]["content"].startswith("<transcript>\n"), "asked the way the smaller model knows it"
    begun = time.monotonic()
    client.clean("and then the other thing um", "chat", "casual", Personal())
    assert time.monotonic() - begun < 0.4 and Fake.seen[-1][1] == "Bearer local", "and it isn't tried again with every sentence"
    client._slow_until, Fake.waits = 0, {}
    client.clean("and then the other thing um", "chat", "casual", Personal())
    assert Fake.seen[-1][1] == "Bearer lk"


def test_whoever_tries_a_model_out_has_the_time(client, monkeypatch):
    from sotto import locallm
    client.check()
    monkeypatch.setattr(locallm, "installed", lambda n: True)
    Fake.waits = {"Bearer lk": 1.2}
    assert client.polish("send it by friday no wait thursday", "other", "formal", []) == "Send it by Thursday."


def test_an_answer_instead_of_a_cleanup_is_rejected(client):
    Fake.reply = "Paris is the capital of France, famous for the Eiffel Tower, the Louvre and its wonderful food."
    assert client.clean("what's um the capital of france", "other", "formal", Personal()) == ("What's the capital of france", False)


def test_model_names_are_listed(client):
    assert client.models("llm") == ["a", "b"]


def test_unreachable_server_falls_back_to_the_built_in_model(client, monkeypatch):
    client.config.set("stt_url", "http://127.0.0.1:9/v1")
    assert client.check()["message"] == "Can't reach the speech server" and client.away
    monkeypatch.setattr(localstt, "installed", lambda n: False)
    with pytest.raises(ServerError):
        client.transcribe(PCM)
    monkeypatch.setattr(localstt, "installed", lambda n: n == "parakeet-small")
    monkeypatch.setattr(client.local, "transcribe", lambda name, pcm, *a, **k: f"heard by {name}")
    assert client.transcribe(PCM) == "heard by parakeet-small"


def test_personal_words_reach_the_model_as_hints(client):
    client.check()
    me = Personal([Term("SilverBullet", uses=3), Term("Qwen", uses=3)])
    Fake.reply = "Put the Qwen notes in SilverBullet."
    assert client.clean("um put the quen notes in silver bullet", "other", "formal", me)[0] == "Put the Qwen notes in SilverBullet."
    asked = Fake.seen[-1][2]["messages"][-1]["content"]
    assert "Qwen notes" in asked and '"silver bullet" may be SilverBullet' in asked


def test_a_number_that_nobody_said_is_asked_for_again_and_never_typed(client):
    client.check()
    said = "um it's twelve oh five a month on birch street"
    Fake.reply = ["It's 12,050 a month on Birch Street.", "It's 1205 a month on Birch Street."]
    assert client.clean(said, "other", "formal", Personal()) == ("It's 1205 a month on Birch Street.", True)
    assert "12,050" in Fake.seen[-1][2]["messages"][-1]["content"]
    Fake.reply = "It's 12,050 a month on Birch Street."
    text, polished = client.clean(said, "other", "formal", Personal())
    assert not polished and "12,050" not in text


def test_words_that_went_missing_are_asked_for_again(client):
    client.check()
    Fake.reply = ["I'm returning the router and the cords.", "I'm returning the modem, the router and the cords."]
    assert client.clean("um I'm returning the modem the router and the cords", "other", "formal", Personal())[0] == "I'm returning the modem, the router and the cords."


@pytest.fixture
def proxy(monkeypatch):
    """A proxy for the whole computer, as companies have them. It answers everything with a page of its own."""
    asked = []

    class Proxy(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.rfile.read(int(self.headers.get("content-length") or 0))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<html>Not allowed here</html>")
        do_POST = do_GET

        def log_message(self, *a):
            pass
    p = ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=p.serve_forever, daemon=True).start()
    for v in ("no_proxy", "NO_PROXY", "HTTP_PROXY", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{p.server_port}")
    yield asked
    p.shutdown()


def test_a_proxy_gets_nothing_that_stays_on_this_computer(proxy, client, monkeypatch):
    monkeypatch.setattr(localstt, "installed", lambda m: False)  # GitHub has a speech model, which would stand in for the server that can't be reached
    from types import SimpleNamespace

    from sotto import sync
    c, port = client.config, client.config["stt_url"].split(":")[2].split("/")[0]
    for host in ("127.0.0.1", "localhost"):
        c.data.update(stt_url=f"http://{host}:{port}/v1")
        assert Client(c).transcribe(PCM) == "send it by friday no wait thursday"
    assert Client(c).polish("so send it by friday no wait thursday", "other", "formal", []) == "Send it by Thursday."
    r = localstt.Recognizer()
    r._server = lambda name: SimpleNamespace(url=f"http://127.0.0.1:{port}/v1", key="k", stop=lambda: None)
    assert r._listen("cohere-2b", PCM, "").split() == "send it by friday no wait thursday".split()
    assert sync.Server(f"http://localhost:{port}").call("GET", "/health")["data"]
    assert proxy == []
    c.data["stt_url"] = "http://192.0.2.7/v1"
    with pytest.raises(ServerError):
        Client(c).transcribe(PCM)
    assert proxy and all(p.startswith("http://192.0.2.7/") for p in proxy), "what goes through the network still follows the computer's settings"


def test_a_connection_that_drops_as_it_is_used_is_made_again(tmp_path):
    """llama.cpp closes a kept-alive connection now and then, just as the next question arrives."""
    import socket
    body = b'data: {"choices": [{"delta": {"content": "Yes."}}]}\n\ndata: [DONE]\n\n'
    door, answered, dropped = socket.create_server(("127.0.0.1", 0)), [], []

    def serve():
        while True:
            c, _ = door.accept()
            for turn in (1, 2):  # the second question on the same connection is read, and then there's silence
                got = b""
                while b"\r\n\r\n" not in got or len(got.split(b"\r\n\r\n", 1)[1]) < int(got.lower().split(b"content-length: ")[1].split(b"\r\n")[0]):
                    if not (more := c.recv(65536)):
                        break
                    got += more
                if turn == 1 and got:
                    c.sendall(b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ncontent-length: %d\r\n\r\n" % len(body) + body)
                    answered.append(1)
                else:
                    dropped.append(1)
            c.close()
    threading.Thread(target=serve, daemon=True).start()
    c = Client(Config(tmp_path / "config.json"))
    c._editor_up = lambda: True
    c.config.data.update(llm_source="server", llm_url=f"http://127.0.0.1:{door.getsockname()[1]}/v1", llm_model="big")
    assert [c.ask([{"role": "user", "content": "?"}], 50) for _ in range(4)] == ["Yes."] * 4 and dropped


def test_a_model_that_gets_stuck_on_a_chart(client):
    """It drew the bars of a timeline with blocks and didn't stop. What it had written before that is kept, and nobody waits for the rest."""
    head = "# Schedule\n\n| | Jan 4 | Jan 5 |\n|---|---|---|\n"
    Fake.reply = head + "| Testing | " + "\u2588" * 4000
    assert client.look(b"x", "What is on it?") == head
    long = "# A page\n\n" + "\n".join(f"- Point {i} says something about {i * 7 % 13} other things" for i in range(40))
    Fake.reply = long
    assert client.look(b"x", "What is on it?") == long


def test_stuck():
    from sotto.text import stuck
    assert stuck("") is None and stuck("ha " * 50) is None and stuck("ha " * 200) == 0
    assert not stuck("|" + "---|" * 30) and not stuck("- one\n- two\n" + "".join(f"- number {i}\n" for i in range(99)))
    assert stuck("Title\nsame line\n" + "again and again\n" * 30) == len("Title\nsame line\n")


# --- the first times are over before anybody waits ---------------------------------------------------------------

@pytest.fixture
def practising(tmp_path, monkeypatch):
    c = Client(Config(tmp_path / "c.json"))
    c.done, c.taking = [], 0.0
    c.local_llm = SimpleNamespace(key="a", url="http://127.0.0.1:1/v1", running=True, on_processor=False, busy=nullcontext, turn=threading.Lock())

    def ask(question, patience, over):
        end, body = time.monotonic() + c.taking, json.loads(question.content)
        while not over() and time.monotonic() < end:
            time.sleep(0.005)
        if over():
            raise clients.line.TakenBack
        c.done.append(len(body["prompt"]) if "prompt" in body else body["messages"][-1]["content"])
        yield b""
    monkeypatch.setattr(clients.line, "ask", ask)
    monkeypatch.setattr(clients, "MAKE_WAY_S", 0.3)
    return c


def test_a_new_model_is_given_every_size_once(practising):
    practising.practise()
    assert practising.done[:13] == [150 + n for n in range(1, 14)] and len(practising.done) == 13 + len(clients.PRACTICE)
    practising.done.clear()
    practising.local_llm.on_processor = True
    practising.practise()
    assert not practising.done, "a processor has no first times"


def test_practising_makes_way_for_whoever_talks(practising):
    practising.taking = 0.05
    t = threading.Thread(target=practising.practise)
    t.start()
    time.sleep(0.12)
    practising._talked = time.monotonic()
    time.sleep(0.03)
    n = len(practising.done)
    assert 0 < n < 5 and not practising.local_llm.turn.locked(), "in the middle of something, it hangs up"
    time.sleep(0.15)
    assert len(practising.done) == n
    t.join(4)
    assert len(practising.done) == 13 + len(clients.PRACTICE), "and goes on afterwards with what it hadn't finished"


def test_nobody_practises_with_a_model_that_was_started_anew(practising, monkeypatch):
    practising.taking = 0.05
    threading.Timer(0.12, lambda: setattr(practising.local_llm, "key", "b")).start()
    practising.practise()
    assert len(practising.done) < 5, "that one does it by itself"
