"""The helper process, with a stand-in for the model."""
import os
import signal
import sys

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
    os.kill(first, signal.SIGTERM if sys.platform == "win32" else signal.SIGKILL)
    assert rec.transcribe("parakeet-small", PCM[:3200]) == "1600 samples" and rec._proc.pid != first


def test_a_broken_model_says_so_and_memory_is_given_back(rec, monkeypatch):
    with pytest.raises(localstt.SpeechError, match="incomplete|failed"):
        rec.transcribe("parakeet-v3", PCM)
    monkeypatch.setattr(localstt, "IDLE_S", 0.2)
    assert rec.transcribe("parakeet-small", PCM)
    p = rec._proc
    p.wait(5)
    assert rec.transcribe("parakeet-small", PCM) == "16000 samples"
