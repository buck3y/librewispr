import pytest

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


def test_the_first_run_says_what_to_do_next(window, monkeypatch, tmp_path):
    monkeypatch.setenv("SOTTO_MODELS", str(tmp_path / "none"))
    monkeypatch.setattr(locallm, "available", lambda: True)
    w = window(setup_done=False, stt_source="builtin", stt_local="ribbon", cleanup=True)
    w.hub._set_status({"ok": False, "llm": False, "message": "The speech model isn't downloaded yet", "clean": "none", "permission": "Let LibreWispr type into your other apps."})
    w.wait()
    box = next(c for c in w.items() if c.property("placeholderText"))
    assert w.find("Setting up") and w.find("Press Download to start") and not w.find("Not ready") and not w.find("Needs permission")
    assert box.property("placeholderText") == "Press Download first. Then your words will land here."
    assert not w.find("Let LibreWispr type into your other apps.")  # one thing at a time
    w.engine.rehearsed.emit(True)
    assert box.property("placeholderText") == "I can hear you. Now press Download above."

    speech, cleaner = localstt.MODELS["ribbon"]["mb"], locallm.MODELS[locallm.recommended()]["mb"]
    w.hub._set_progress("ribbon", 0.5, "Downloading")
    w.wait()
    assert w.find(f"Downloading, {int(speech * 50 / (speech + cleaner))}%") and w.find("Let LibreWispr type into your other apps.")
    assert box.property("placeholderText") == "I can hear you. Your words will land here after the download."
    w.hub._jobs = {"ribbon": {"progress": 0, "stage": "", "error": "Not enough disk space"}}
    w.hub.modelsChanged.emit()
    w.wait()
    assert len([c for c in w.items() if c.property("text") == "Not enough disk space"]) == 2  # on the page, and at the side
    assert w.complaints == []


@pytest.mark.parametrize("language, mac, gb, cores, model", [
    ("en", False, 16, 16, "cohere"), ("en", False, 8, 4, "parakeet-en"), ("en", True, 16, 8, "cohere-2b"), ("en", True, 8, 8, "cohere"),
    ("de", False, 8, 4, "ribbon"), ("de", True, 16, 8, "cohere-2b"),
    ("sv", False, 16, 16, "ribbon"), ("uk", True, 32, 12, "ribbon"),  # Cohere doesn't know these, however strong the computer is
    ("ja", False, 8, 4, "cohere"), ("vi", True, 8, 8, "cohere"),      # and nothing smaller knows these
])
def test_the_model_suits_the_language_and_the_computer(monkeypatch, language, mac, gb, cores, model):
    monkeypatch.setattr(localstt, "available", lambda: list(localstt.MODELS))
    monkeypatch.setattr(localstt, "MAC", mac)
    monkeypatch.setattr(localstt.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(localstt, "memory_gb", lambda: gb)
    monkeypatch.setattr(localstt.os, "cpu_count", lambda: cores)
    assert localstt.recommended(language) == model
    monkeypatch.setattr(localstt, "system_language", lambda: language)
    assert localstt.recommended() == model


def test_the_languages_are_the_same_everywhere():
    cohere = pytest.importorskip("sotto.cohere")
    assert set(cohere.LANGUAGES) == set(localstt.COHERE) and set(localstt.LANGUAGES) == {*localstt.COHERE, *localstt.RIBBON} and len(localstt.RIBBON) == 25


def test_choosing_a_language_changes_the_download(window, monkeypatch, tmp_path):
    monkeypatch.setenv("SOTTO_MODELS", str(tmp_path / "none"))
    monkeypatch.setattr(localstt, "available", lambda: list(localstt.MODELS))
    monkeypatch.setattr(localstt, "system_language", lambda: "en")
    monkeypatch.setattr(localstt, "MAC", False)
    monkeypatch.setattr(localstt.os, "cpu_count", lambda: 16)
    monkeypatch.setattr(locallm, "available", lambda: False)
    w = window(setup_done=False, stt_source="builtin", stt_local="cohere")
    w.hub._set_status({"ok": False, "llm": False, "message": "", "clean": "none"})
    w.wait()
    assert w.find("One download first, 1.0 GB") and w.hub.spoken == "en" and w.config["language"] == ""  # not chosen, so it isn't set
    choice = next(c for c in w.items() if c.property("displayText") == "English")
    choice.picked.emit("sv")
    w.wait()
    assert w.config["stt_local"] == "ribbon" and w.config["language"] == "" and w.find("One download first, 0.5 GB") and choice.property("displayText") == "Swedish"
    choice.picked.emit("de")
    w.wait()
    assert (w.config["stt_local"], w.config["language"]) == ("cohere", "de")
    choice.picked.emit("")
    w.wait()
    assert any("A server or an API key may know it" in str(c.property("text")) for c in w.items())
    link = next(c for c in w.items() if "Choose something else" in str(c.property("text")))
    link.linkActivated.emit("models")
    w.wait()
    assert w.win.property("page") == 5 and w.complaints == []
