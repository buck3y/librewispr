"""`librewispr serve`, asked over a real connection. The models are stand-ins."""
import io
import json
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import httpx
import pytest

from sotto import audio, serve

SPEECH = (Path(__file__).parent / "data/speech.wav").read_bytes()


class Models:
    asked: list = []

    def listening(self):
        return ["parakeet-small", "ribbon"]

    def writing(self):
        return ["text-edit-2b"]

    def hear(self, model, sound, language, gone):
        seconds = sum(len(pcm) for _, pcm in audio.pieces(audio.FileSource(io.BytesIO(sound)))) / 32000
        self.asked.append((model, language))
        return [{"start": 0.0, "end": round(seconds, 1), "text": "Hello there."}, {"start": 5.0, "end": 6.0, "text": "Caf\u00e9."}]

    @contextmanager
    def writer(self, model):
        yield None


@pytest.fixture
def ask():
    servers = []

    def start(key=""):
        Models.asked = []
        server = serve.Server(("127.0.0.1", 0), type("Handler", (serve.Handler,), {"models": Models(), "key": key}))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", timeout=20)
    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def test_it_speaks_the_common_api(ask):
    c = ask()
    assert [m["id"] for m in c.get("/v1/models").json()["data"]] == ["parakeet-small", "ribbon", "text-edit-2b"]
    r = c.post("/v1/audio/transcriptions", files={"file": ("a.wav", SPEECH, "audio/wav")}, data={"model": "whisper-1", "language": "en"})
    assert r.status_code == 200 and r.json() == {"text": "Hello there. Caf\u00e9."}
    r = c.post("/v1/audio/transcriptions", files={"file": ("a.wav", SPEECH)}, data={"model": "ribbon", "response_format": "text"})
    assert r.text == "Hello there. Caf\u00e9.\n" and r.headers["content-type"].startswith("text/plain")
    r = c.post("/v1/audio/transcriptions", files={"file": ("a.wav", SPEECH)}, data={"response_format": "verbose_json"}).json()
    assert r["segments"][1] == {"id": 1, "start": 5.0, "end": 6.0, "text": "Caf\u00e9."} and r["segments"][0]["end"] == 5.2
    assert Models.asked == [("parakeet-small", "en"), ("ribbon", ""), ("parakeet-small", "")]


def test_what_cannot_be_answered_is_said(ask):
    c = ask()
    assert c.post("/v1/audio/transcriptions", files={"file": ("a.txt", b"no sound here")}).status_code == 400
    assert c.post("/v1/audio/transcriptions", data={"model": "ribbon"}).status_code == 400
    assert c.post("/v1/audio/transcriptions", files={"file": ("a", SPEECH)}, data={"language": "../../etc"}).status_code == 400
    assert c.post("/v1/chat/completions", json={"model": "gpt-9"}).status_code == 404
    assert c.post("/v1/chat/completions", content=b"rubbish").status_code == 400
    assert c.post("/v1/chat/completions", json={"model": "text-edit-2b"}).status_code == 503
    assert c.post("/v1/embeddings", json={}).status_code == 404 and c.get("/").status_code == 404
    with socket.create_connection((c.base_url.host, c.base_url.port), timeout=10) as raw:
        raw.sendall(f"POST /v1/audio/transcriptions HTTP/1.1\r\nHost: localhost\r\nContent-Length: {1 << 40}\r\n\r\n".encode())
        assert raw.recv(100).startswith(b"HTTP/1.1 413")


def test_other_computers_need_the_key(ask):
    c = ask("secret")
    assert c.get("/health").status_code == 200
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "secre"}):
        assert c.get("/v1/models", headers=headers).status_code == 401
        assert c.post("/v1/audio/transcriptions", files={"file": ("a", SPEECH)}, headers=headers).status_code == 401
    assert c.get("/v1/models", headers={"Authorization": "Bearer secret"}).status_code == 200
    assert Models.asked == []


def test_web_pages_cannot_use_it_through_the_browser(ask):
    c = ask()
    for headers in ({"Host": "evil.example"}, {"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}):
        assert c.get("/v1/models", headers=headers).status_code == 403


def test_a_playlist_cannot_make_it_open_other_files(tmp_path):
    """Decoders follow playlists to files and addresses inside them, whatever the file calls itself."""
    (tmp_path / "private.wav").write_bytes(SPEECH)
    trap = f"#EXTM3U\n#EXT-X-TARGETDURATION:6\n#EXT-X-MEDIA-SEQUENCE:0\n#EXTINF:5,\n{tmp_path / 'private.wav'}\n#EXT-X-ENDLIST\n"
    (tmp_path / "talk.m3u8").write_text(trap)
    concat = f"ffconcat version 1.0\nfile '{tmp_path / 'private.wav'}'\n"
    for source in (io.BytesIO(trap.encode()), str(tmp_path / "talk.m3u8"), io.BytesIO(concat.encode())):
        with pytest.raises(RuntimeError):
            audio.FileSource(source)


def test_the_key_is_made_once_and_only_readable_by_the_user(tmp_path, monkeypatch):
    monkeypatch.setattr(serve, "DATA_DIR", tmp_path)
    monkeypatch.delenv("SOTTO_SERVE_KEY", raising=False)
    key = serve._key()
    assert len(key) > 30 and serve._key() == key
    if serve.os.name == "posix":
        assert (tmp_path / "serve.key").stat().st_mode & 0o777 == 0o600
    monkeypatch.setenv("SOTTO_SERVE_KEY", "mine")
    assert serve._key() == "mine"


def test_forms_with_binary_in_them():
    kind, sound = 'multipart/form-data; boundary="x y"', b"\r\n--x\r\n\r\n\0\xff"
    body = b'--x y\r\nContent-Disposition: form-data; name="model"\r\n\r\nribbon\r\n--x y\r\nContent-Disposition: form-data; name="file"; filename="a"\r\nContent-Type: audio/wav\r\n\r\n' + sound + b"\r\n--x y--\r\n"
    assert serve.form(kind, body) == {"model": b"ribbon", "file": sound}
    assert serve.form("multipart/form-data; boundary=b", b"--b\r\nContent-Disposition: form-data; name=model\r\n\r\nribbon\r\n--b--\r\n") == {"model": b"ribbon"}, "as .NET sends it"
    assert serve.form("text/plain", body) == {} and serve.form(kind, b"") == {} and json.dumps(list(serve.form(kind, b"--x y"))) == "[]"


def encoded(path, *parts, codec="libmp3lame"):
    """Sound files, one after the other in one file. Each part is (rate, layout)."""
    import av
    import numpy as np
    for rate, layout in parts:
        with av.open(str(path) + ".one", "w", format="mp3") as f:
            stream = f.add_stream(codec, rate=rate, layout=layout)
            sound = (np.random.default_rng(1).normal(0, 3000, rate * 20 * (2 if layout == "stereo" else 1))).astype("<i2").reshape(1, -1)
            frame = av.AudioFrame.from_ndarray(sound, format="s16", layout=layout)
            frame.rate = rate
            f.mux([*stream.encode(frame), *stream.encode(None)])
        with open(path, "ab") as whole, open(str(path) + ".one", "rb") as one:
            whole.write(one.read())


def length(path):
    return sum(len(pcm) for _, pcm in audio.pieces(audio.FileSource(str(path)))) / 32000


def test_damage_costs_only_what_is_damaged(tmp_path):
    encoded(tmp_path / "talk.mp3", (16000, "mono"))
    whole = length(tmp_path / "talk.mp3")
    data = bytearray((tmp_path / "talk.mp3").read_bytes())
    at = len(data) // 3
    data[at:at + 900] = bytes(range(256)) * 3 + bytes(132)
    (tmp_path / "damaged.mp3").write_bytes(data)
    assert 19 < whole < 21 and length(tmp_path / "damaged.mp3") > whole - 2


def test_two_recordings_joined_into_one_file(tmp_path):
    encoded(tmp_path / "joined.mp3", (44100, "stereo"), (22050, "mono"))
    assert 39 < length(tmp_path / "joined.mp3") < 41


def test_absurd_files_are_refused_and_never_crash(tmp_path):
    import wave
    for channels, fine in ((8, True), (64, False), (90, False)):  # more than 64 used to take the whole app down
        with wave.open(str(tmp_path / "x.wav"), "wb") as w:
            w.setnchannels(channels), w.setsampwidth(2), w.setframerate(44100)
            w.writeframes(bytes(channels * 2 * 44100))
        if fine:
            assert length(tmp_path / "x.wav") > 0.9
        else:
            with pytest.raises(RuntimeError):
                audio.FileSource(str(tmp_path / "x.wav"))


def test_it_starts_without_asking_what_the_computer_is_called(monkeypatch):
    """On a Mac the answer can take half a minute."""
    monkeypatch.setattr(socket, "getfqdn", lambda *a: time.sleep(3))
    begun = time.monotonic()
    s = serve.Server(("127.0.0.1", 0), BaseHTTPRequestHandler)
    assert time.monotonic() - begun < 1 and s.server_port > 0
    s.server_close()
