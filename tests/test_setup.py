from sotto import app, locallm, localstt
from sotto.client import Client
from sotto.config import Config


class Hub(app.Hub):
    """Only the downloads, without a window or a keyboard."""

    def __init__(self, tmp_path):
        app.QObject.__init__(self)
        self.config = Config(tmp_path / "config.json")
        self.client = Client(self.config)
        self._jobs, self._stop, self._next, self.asked = {}, set(), [], []

    def configure(self, values):
        self.config.update(values)

    def checkServer(self):
        pass

    def downloadModel(self, name):
        self.asked.append(name)


def test_one_click_downloads_speech_and_then_clean_up(tmp_path, monkeypatch):
    monkeypatch.setenv("SOTTO_MODELS", str(tmp_path))
    monkeypatch.setattr(locallm, "available", lambda: True)
    monkeypatch.setattr(locallm, "memory_gb", lambda: 8)
    hub = Hub(tmp_path)
    hub.config.data.update(stt_local="ribbon", setup_done=True, cleanup=False)
    hub.setUp()
    assert hub.asked == ["ribbon"] and hub.config["cleanup"] and hub.config["llm_local"] == "text-edit-0.8b"
    hub._set_finished("ribbon", "")
    assert hub.asked == ["ribbon", "text-edit-0.8b"]


def test_a_failed_or_stopped_download_doesnt_start_the_next(tmp_path, monkeypatch):
    monkeypatch.setenv("SOTTO_MODELS", str(tmp_path))
    monkeypatch.setattr(locallm, "available", lambda: True)
    hub = Hub(tmp_path)
    hub.config.data.update(setup_done=True)
    hub.setUp()
    hub._set_finished(hub.asked[0], "Not enough disk space")
    assert len(hub.asked) == 1 and hub._jobs[hub.asked[0]]["error"]
    hub.setUp()
    for m in [*localstt.MODELS, *locallm.MODELS]:  # what the Stop button does
        hub.cancelDownload(m)
    hub._set_finished(hub.asked[-1], "")
    assert len(hub.asked) == 2
