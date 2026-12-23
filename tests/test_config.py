import json
import os
import sys

import pytest

from sotto.config import Config


def test_settings_from_0_1_keep_working(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"server_url": "http://rig:8080/v1", "api_key": "k", "llm_model": "qwen", "llm_guard": "q", "hotkey": "F9", "styles": {"chat": "formal"}}))
    c = Config(p)
    assert (c["stt_source"], c["stt_url"], c["stt_model"], c["llm_url"], c["llm_model"], c["llm_guard"]) == ("server", "http://rig:8080/v1", "stt", "http://rig:8080/v1", "qwen", "q")
    assert c.secret("stt_key") == c.secret("llm_key") == "k"
    assert c["setup_done"] and c["hotkey"] == "F9" and c["styles"]["chat"] == "formal" and c["styles"]["email"] == "formal"
    c.set("sounds", False)
    again = Config(p)
    assert "server_url" not in json.loads(p.read_text()) and again["stt_url"] == "http://rig:8080/v1" and again["sounds"] is False


def test_new_users_start_with_the_built_in_model(tmp_path):
    c = Config(tmp_path / "none.json")
    assert c["stt_source"] == "builtin" and not c["setup_done"] and not c.can_polish


def test_keys_from_environment_and_commands(tmp_path, monkeypatch):
    c = Config(tmp_path / "c.json")
    monkeypatch.setenv("MY_KEY", "from-env")
    c.set("llm_key", "$MY_KEY")
    assert c.secret("llm_key") == "from-env"
    c.set("llm_key", "!echo from-command")
    assert c.secret("llm_key") == "from-command"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no file modes")
def test_settings_are_private(tmp_path):
    c = Config(tmp_path / "c.json")
    c.set("llm_key", "secret")
    assert os.stat(c.path).st_mode & 0o077 == 0
