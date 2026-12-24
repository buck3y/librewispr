import re
from pathlib import Path

from sotto import system

UI = Path(system.__file__).parent / "ui"


def test_less_movement_follows_the_system(monkeypatch, tmp_path):
    for flag in ("WINDOWS", "MAC"):
        monkeypatch.setattr(system, flag, False)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "X-Cinnamon")
    asked = []
    monkeypatch.setattr(system, "_ask", lambda *cmd: asked.append(cmd) or "false\n")
    assert system.prefers_still() and asked == [("gsettings", "get", "org.cinnamon.desktop.interface", "enable-animations")]
    monkeypatch.setattr(system, "_ask", lambda *cmd: "true\n")
    assert not system.prefers_still()
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setattr(system, "folder", lambda kind: tmp_path / "sotto")
    assert not system.prefers_still()  # no such file
    for factor, still in (("0", True), ("0.5", False), ("1", False)):
        (tmp_path / "kdeglobals").write_text(f"[KDE]\nAnimationDurationFactor={factor}\n")
        assert system.prefers_still() == still


def test_every_movement_obeys_it():
    for f in UI.rglob("*.qml"):
        for line in f.read_text(encoding="utf-8").splitlines():
            for how_long in re.findall(r"(?<!Pause)Animation \{[^}]*?duration: ([^;}]+)", line):
                assert "Theme." in how_long or "Animation.Infinite" in line, f"{f.name}: {line.strip()}"
            assert "Animation.Infinite" not in line or "Theme.still" in line, f"{f.name}: {line.strip()}"


def test_the_window_opens_without_complaints(window):
    w = window()
    theme = w.qml.singletonInstance("Sotto", "Theme")
    for n in range(w.win.property("pageCount")):
        w.page(n)
    assert w.complaints == []
    assert theme.property("quick") == 140
    w.still = True
    w.hub.lookAtTheme()
    assert w.wait(lambda: theme.property("quick") == 0, 2)
