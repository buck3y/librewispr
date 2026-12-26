"""The helper process, with a stand-in for the model."""
import os
import threading
import time
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sotto import localstt
from test_ahead import to_the_moment

PCM = b"\1\0" * 16000


@pytest.fixture
def rec(tmp_path, monkeypatch):
    # A fake "sherpa_onnx" module, found first by the helper process.
    (tmp_path / "sherpa_onnx.py").write_text(
        "class R:\n"
        "    @classmethod\n    def from_transducer(cls, **k): return cls()\n"
        "    def create_stream(self): return S()\n    def decode_stream(self, s): pass\n"
        "class S:\n    def accept_waveform(self, r, x):\n        self.result = type('T', (), {'text': f' {len(x)} samples '})\n"
        "OfflineRecognizer = R\n")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(tmp_path), os.getcwd()]))
    monkeypatch.setenv("SOTTO_MODELS", str(tmp_path))
    d = tmp_path / localstt.MODELS["parakeet-small"]["folder"]
    d.mkdir()
    for f in ("encoder.onnx", "decoder.onnx", "joiner.onnx", "tokens.txt"):
        (d / f).write_text("")
    r = localstt.Recognizer()
    yield r
    r.stop()


def test_it_answers_and_survives_a_crash(rec):
    assert rec.transcribe("parakeet-small", PCM) == "16000 samples"
    first = rec._proc.pid
    rec.load("parakeet-small")
    assert rec._proc.pid == first
    rec._proc.kill()
    rec._proc.wait()
    assert rec.transcribe("parakeet-small", PCM[:3200]) == "1600 samples" and rec._proc.pid != first


def test_it_tells_voices_apart_and_hands_the_memory_back(rec, tmp_path):
    (tmp_path / "onnxruntime.py").write_text(  # hears the first voice, and from the third second on the second one
        "import numpy as np\n"
        "class SessionOptions: pass\n"
        "class InferenceSession:\n    def __init__(self, *a, **k): pass\n"
        "    def run(self, _, x):\n"
        "        old, new = x['cached_embeds'].shape[1], x['input_features'].shape[1] // 8\n"
        "        assert x['attention_mask'].shape == (1, old + new)\n"
        "        logits = np.full((1, (old + new) * 8, 8), -5, np.float32)\n"
        "        logits[0, old * 8:old * 8 + 300, 0] = logits[0, old * 8 + 300:, 1] = 5\n"
        "        return logits, np.ones((1, new, 512), np.float32), np.zeros(512, np.float32)\n")
    d = tmp_path / localstt.SPEAKERS["speakers"]["folder"]
    d.mkdir()
    for f in localstt.SPEAKERS["speakers"]["files"]:
        (d / f).write_text("")
    memory = ""
    for _ in range(4):
        found, memory = rec.tell(PCM * 6, memory, 0)
        assert [who for *_, who in found] == [0, 1] and found[0][0] == 0 and found[-1][1] == len(PCM) * 3 and abs(found[0][1] - 48000) < 4000
    assert 500_000 < len(memory) < 1_200_000, "it stays small"


def test_a_broken_model_says_so_and_memory_is_given_back(rec, monkeypatch):
    with pytest.raises(localstt.SpeechError, match="incomplete|failed"):
        rec.transcribe("parakeet-v3", PCM)
    monkeypatch.setattr(localstt, "IDLE_S", 0.2)
    assert rec.transcribe("parakeet-small", PCM)
    p = rec._proc
    p.wait(5)
    assert rec.transcribe("parakeet-small", PCM) == "16000 samples"


def test_long_sound_for_models_with_a_short_memory():
    import numpy as np

    from sotto import audio
    rng = np.random.default_rng(2)
    pcm = b"".join(rng.normal(0, 3000, 16000 * 11).astype("<i2").tobytes() + bytes(16000 * 2 // 2) for _ in range(9)) + b"\1\2"
    parts = audio.short(pcm)
    assert b"".join(parts) == pcm and all(len(p) <= 27 * 32000 and len(p) % 2 == 0 for p in parts) and len(parts) >= 4
    assert all(max(abs(np.frombuffer(p[-1600:], "<i2"))) == 0 for p in parts[:-1]), "every cut is in a pause"
    assert audio.short(b"") == [b""] and audio.short(pcm[:32000]) == [pcm[:32000]]


def test_the_big_model_needs_the_new_engine(tmp_path, monkeypatch):
    from sotto import locallm, localstt
    monkeypatch.setattr(locallm, "root", lambda: tmp_path)
    exe = "llama-server.exe" if locallm.WINDOWS else "llama-server"

    def engine(build):
        (tmp_path / f"llama-b{build}").mkdir()
        (tmp_path / f"llama-b{build}" / exe).write_text("")
    for m in ("text-edit-2b", "cohere-2b"):
        locallm._file(m).write_text("")
    locallm._eyes("cohere-2b").write_text("")
    engine(12110)
    assert locallm.installed("text-edit-2b") and not localstt.installed("cohere-2b"), "nobody has to download the engine again for the models they have"
    monkeypatch.setitem(locallm._RUNTIMES, "test", (13683, "", "", 1))
    monkeypatch.setattr(locallm, "_runtime", lambda: locallm._RUNTIMES["test"])
    engine(13683)
    assert localstt.installed("cohere-2b") and "13683" in str(locallm._engine())
    monkeypatch.setattr(locallm, "_runtime", lambda: (12110, "", "", 1))
    assert not locallm.available("cohere-2b") and locallm.available("text-edit-2b") and "cohere-2b" not in localstt.available(), "Intel Macs"


def test_only_a_model_that_is_ready_can_answer_at_once():
    r = localstt.Recognizer()
    assert not r.loaded("cohere-nano")
    r._big = type("Server", (), {"loaded": False, "running": True, "name": "cohere-nano", "close": lambda self: None})()
    assert not r.loaded("cohere-nano") and r.has("cohere-nano")
    r._big.loaded = True
    assert r.loaded("cohere-nano") and not r.loaded("cohere-2b")


# --- the larger model, whose server answers one after the other -------------------------------------------------

@pytest.fixture
def llama(monkeypatch):
    """Like llama.cpp's server: 20 words, one every 0.05 s, for one after the other. It notices that somebody has hung up when it has a word to send, if they come one by one."""
    from sotto import locallm

    class Llama(BaseHTTPRequestHandler):
        protocol_version, one, asked = "HTTP/1.1", threading.Lock(), []

        def log_message(self, *a):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["content-length"]))
            each = b'name="stream"' in body
            Llama.asked.append(each)
            with self.one, suppress(OSError):
                if each:
                    self.send_response(200)
                    self.send_header("transfer-encoding", "chunked")
                    self.send_header("content-type", "text/event-stream")
                    self.end_headers()
                for _ in range(20):
                    time.sleep(0.05)
                    if each:
                        self._put(b'data: {"type":"transcript.text.delta","delta":" yes"}\n\n')
                done = b'{"type":"transcript.text.done","text":"yes yes"}'
                if each:
                    self._put(b"data: " + done + b"\n\n")
                    return self._put(b"data: [DONE]\n\n"), self._put(b"")
                self.send_response(200)
                self.send_header("content-length", str(len(done)))
                self.end_headers()
                self.wfile.write(done)
            return None

        def _put(self, chunk):
            self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
    door = ThreadingHTTPServer(("127.0.0.1", 0), Llama)
    door.daemon_threads = True
    threading.Thread(target=door.serve_forever, daemon=True).start()
    r = localstt.Recognizer()
    r.stopped = []
    monkeypatch.setattr(locallm.LocalServer, "ensure", lambda self, name: True)
    monkeypatch.setattr(locallm.LocalServer, "stop", lambda self: r.stopped.append(1))
    big = r._engine()
    big.url, big.key, r.asked = f"http://127.0.0.1:{door.server_port}/v1", "key", Llama.asked
    yield r
    door.shutdown()


@to_the_moment
def test_a_look_at_what_was_said_makes_way_for_the_real_thing(llama):
    got = []
    assert llama.peek("cohere-2b", PCM, "en", False, "a", lambda: True) == "yes yes" and llama.asked == [True]
    look = threading.Thread(target=lambda: got.append(llama.peek("cohere-2b", PCM, "en", False, "a", lambda: True)))
    look.start()
    time.sleep(0.2)
    begun = time.monotonic()
    llama.hurry()
    look.join(1)
    assert got == [None] and time.monotonic() - begun < 0.1
    assert llama.transcribe("cohere-2b", PCM, "en") == "yes yes" and time.monotonic() - begun < 1.4, "it takes one second, and doesn't wait for the look"
    assert not llama.stopped and llama.asked == [True, True, False], "and the model stays in memory"
    assert llama.peek("cohere-2b", PCM, "en", False, "a", lambda: False) is None and len(llama.asked) == 3


def test_nothing_but_a_look_is_given_up(llama):
    got = []
    real = threading.Thread(target=lambda: got.append(llama.transcribe("cohere-2b", PCM, "en")))
    real.start()
    time.sleep(0.2)
    llama.hurry()
    real.join(3)
    assert got == ["yes yes"]
    enough = threading.Event()
    threading.Timer(0.2, enough.set).start()
    begun = time.monotonic()
    assert llama.transcribe("cohere-2b", PCM, "en", over=enough.is_set) == "" and time.monotonic() - begun < 0.5, "unless whoever asked says so"


def test_the_first_words_after_a_start_are_nobodys(monkeypatch):
    """A graphics chip takes seconds over the first sound. While somebody waits already, their own is the first."""
    r, heard = localstt.Recognizer(), []
    monkeypatch.setattr(r, "_transcribe", lambda s, name, pcm, language: heard.append(len(pcm)) or "")
    big = r._engine()
    assert big is r._engine()
    big.first()
    assert heard == [16000], "half a second"
