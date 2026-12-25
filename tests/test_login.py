"""Which program is started at login."""
import sys
from pathlib import Path

from sotto import system


def test_a_terminal_that_is_an_appimage_is_not_us(monkeypatch, tmp_path):
    monkeypatch.setenv("APPIMAGE", "/home/x/Terminal.AppImage")
    monkeypatch.setenv("APPDIR", str(tmp_path / "terminal"))
    assert "Terminal" not in system.command("run")[0]
    monkeypatch.setenv("APPIMAGE", "/home/x/LibreWispr.AppImage")
    monkeypatch.setenv("APPDIR", str(Path(sys.executable).resolve().parent))
    assert system.command("run", "--hidden") == ["/home/x/LibreWispr.AppImage", "run", "--hidden"]
