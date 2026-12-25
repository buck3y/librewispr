"""The helper process, with a stand-in for the model."""
import os

import pytest

from sotto import localstt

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
