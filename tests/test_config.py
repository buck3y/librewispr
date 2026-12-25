import json
import subprocess
import os
import sys

import pytest

from sotto.config import Config


def test_settings_from_0_1_keep_working(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"server_url": "http://rig:8080/v1", "api_key": "k", "llm_model": "qwen", "llm_guard": "q", "hotkey": "F9", "styles": {"chat": "formal"}}))
    c = Config(p)
    assert (c["stt_source"], c["stt_url"], c["stt_model"], c["llm_url"], c["llm_model"], c["llm_guard"]) == ("server", "http://rig:8080/v1", "stt", "http://rig:8080/v1", "qwen", "q")
    assert c["llm_source"] == "server"
    assert c.secret("stt_key") == c.secret("llm_key") == "k"
    assert c["setup_done"] and c["hotkey"] == "F9" and c["styles"]["chat"] == "formal" and c["styles"]["email"] == "formal"
    c.set("sound", "drop")
    again = Config(p)
    assert "server_url" not in json.loads(p.read_text()) and again["stt_url"] == "http://rig:8080/v1" and again["sound"] == "drop"


def test_new_users_start_with_the_built_in_model(tmp_path):
    c = Config(tmp_path / "none.json")
    assert c["stt_source"] == "builtin" and not c["setup_done"] and c["llm_source"] == "builtin"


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


def test_downloads_resume_and_are_checked(tmp_path, monkeypatch):
    import hashlib
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from sotto import localstt
    files, asked = {"encoder.onnx": b"e" * 700_000, "tokens.txt": b"t" * 10}, []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body, start = files[self.path[1:]], int((self.headers.get("range") or "bytes=0-")[6:-1])
            asked.append((self.path[1:], start))
            self.send_response(206 if start else 200)
            self.send_header("content-length", str(len(body) - start))
            self.end_headers()
            self.wfile.write(body[start:])
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("SOTTO_MODELS", str(tmp_path))
    monkeypatch.setitem(localstt.MODELS, "m", {"label": "", "detail": "", "mb": 1, "folder": "m", "base": f"http://127.0.0.1:{srv.server_port}/",
                                               "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}})
    (tmp_path / "m.new").mkdir()
    (tmp_path / "m.new/encoder.onnx.part").write_bytes(b"e" * 300_000)  # an interrupted attempt
    localstt.download("m", lambda *a: None)
    assert localstt.installed("m") and (tmp_path / "m/encoder.onnx").read_bytes() == files["encoder.onnx"]
    assert asked[0] == ("encoder.onnx", 300_000)
    localstt.remove("m")
    files["encoder.onnx"] = b"x" * 700_000
    with pytest.raises(localstt.DownloadError, match="damaged"):
        localstt.download("m", lambda *a: None)
    assert not localstt.installed("m")
    srv.shutdown()


def test_only_a_chosen_dark_mode_is_carried_over(tmp_path):
    for old, new in (("light", "system"), ("dark", "dark")):
        p = tmp_path / f"{old}.json"
        p.write_text(json.dumps({"appearance": old}))
        assert Config(p)["theme"] == new


def test_a_key_command_that_hangs_doesnt_stop_a_dictation(tmp_path, monkeypatch):
    def hang(*a, timeout, **k):
        raise subprocess.TimeoutExpired("x", timeout)
    c = Config(tmp_path / "config.json")
    c.data["llm_key"] = "!pass show key"
    monkeypatch.setattr(subprocess, "run", hang)
    assert c.secret("llm_key") == ""
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="abc\n"))
    assert c.secret("llm_key") == "abc"  # it asks again next time


def test_an_older_version_may_write_the_file_in_between(tmp_path):
    """It leaves out the settings it doesn't know."""
    import json

    from sotto.config import DEFAULTS, KEPT, Config
    path = tmp_path / "config.json"
    c = Config(path)
    c.update({"fix_key": "g", "overnight": True, "sound": "wood", "llm_key": "secret"})
    assert "secret" not in (tmp_path / KEPT).read_text()
    older = {k: v for k, v in json.loads(path.read_text()).items() if k not in ("fix_key", "overnight", "ask_key")}
    path.write_text(json.dumps({**older, "sound": "drop"}))
    c = Config(path)
    assert (c["fix_key"], c["overnight"], c["sound"], c["ask_key"], c["llm_key"]) == ("g", True, "drop", DEFAULTS["ask_key"], "secret")
    path.unlink()  # somebody starts over
    assert Config(path)["fix_key"] == DEFAULTS["fix_key"]


def test_settings_of_a_newer_version_are_kept(tmp_path):
    import json

    from sotto.config import Config
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"sound": "drop", "from_the_future": [1, 2]}))
    Config(path).set("sound", "wood")
    assert json.loads(path.read_text())["from_the_future"] == [1, 2]


@pytest.mark.parametrize("content", [b"", b"{", bytes(300), b"[]", b"null", b'"x"', '{"sound": "wööd"}'.encode("latin-1"), b'{"sound": "wood", "hotkey": "F9",}'])
def test_damaged_settings_come_from_the_second_copy(tmp_path, content):
    from sotto.config import DAMAGED, KEPT, Config
    path = tmp_path / "config.json"
    Config(path).update({"sound": "wood", "keep_days": 30, "night_seen": 1.5, "setup_done": True, "stt_key": "secret"})
    path.write_bytes(content)
    c = Config(path)
    assert (c["sound"], c["keep_days"], c["night_seen"], c["setup_done"], c["stt_key"]) == ("wood", 30, 1.5, True, "") and "second copy" in c.damaged
    assert not content or (tmp_path / DAMAGED).read_bytes() == content
    again = Config(path)
    assert again["sound"] == "wood" and not again.damaged  # it is said once
    path.write_bytes(content)
    (tmp_path / KEPT).write_bytes(content)  # both
    c = Config(path)
    assert c["sound"] == "felt" and "very beginning" in c.damaged


def test_a_mark_at_the_beginning_and_a_wrong_value_are_no_damage(tmp_path):
    from sotto.config import Config
    path = tmp_path / "config.json"
    Config(path).update({"hotkey": "F9", "styles": {"chat": "formal"}})
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps({"sound": "wood", "styles": None, "hotkey": 7, "keep_days": 30.0, "press_enter": 1}).encode())  # as Notepad writes it
    c = Config(path)
    assert (c["sound"], c["styles"]["chat"], c["hotkey"], c["keep_days"], c["press_enter"], c.damaged) == ("wood", "formal", "F9", 30, True, "")


def test_settings_that_cannot_be_saved_hold_for_now(tmp_path, monkeypatch):
    from sotto.config import Config
    c = Config(tmp_path / "config.json")
    (tmp_path / "config.tmp").mkdir()  # so nothing can be written
    c.set("hotkey", "F9")
    assert c["hotkey"] == "F9" and "only last until" in c.unsaved
    (tmp_path / "config.tmp").rmdir()
    c.set("sound", "wood")
    assert c.unsaved == "" and Config(tmp_path / "config.json")["hotkey"] == "F9"
