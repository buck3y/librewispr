"""Things that depend on the system, or on how Python and Qt share one program."""
import gc
import plistlib
import shlex
import threading
import weakref

import pytest

from sotto import system


def test_only_the_interface_clears_away_what_is_unused():
    """Qt's timers and windows may not be freed by another thread. That crashed the app."""
    freed_by = []

    class Thing:
        def __init__(self):
            self.me = self  # so that only Python's clean-up finds it
            weakref.finalize(self, lambda: freed_by.append(threading.current_thread()))
    try:
        system.tidy(first=True)
        Thing()
        t = threading.Thread(target=lambda: [[n] for n in range(200_000)])
        t.start()
        t.join()
        assert not freed_by
        keep = [[] for _ in range(3000)]
        system.tidy()
        assert freed_by == [threading.main_thread()] and keep
    finally:
        gc.unfreeze()


def test_how_much_memory_there_is():
    assert 0.5 < system.memory_gb() < 5000


def test_starting_at_login_survives_the_new_name(tmp_path, monkeypatch):
    """What starts the app at login names a program. After an update that moved it, the entry has to follow, and otherwise it stays as it is."""
    if system.WINDOWS:
        import winreg
        monkeypatch.setattr(system, "_RUN_KEY", r"Software\LibreWisprTest")
        try:
            system.refresh_login()
            assert not system.starts_at_login(), "nobody asked for it"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, system._RUN_KEY) as k:
                winreg.SetValueEx(k, "Sotto", 0, winreg.REG_SZ, r"C:\gone\Sotto.exe run --hidden")
            system.refresh_login()
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, system._RUN_KEY) as k:
                assert winreg.QueryInfoKey(k)[1] == 1, "the old entry is gone"
                assert "gone" not in winreg.QueryValueEx(k, "LibreWispr")[0]
            system.start_at_login(False)
            assert not system.starts_at_login()
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, system._RUN_KEY)
        return
    entry = tmp_path / "login/entry"
    monkeypatch.setattr(system, "_login_file", lambda: entry)

    def write(program):
        entry.write_bytes(plistlib.dumps({"Label": "x", "RunAtLoad": True, "ProgramArguments": [str(program), "run", "--hidden"]}) if system.MAC
                          else f'[Desktop Entry]\nExec="{program}" run --hidden\n'.encode())
        return entry.read_bytes()

    def starts():
        return plistlib.loads(entry.read_bytes())["ProgramArguments"][0] if system.MAC else shlex.split(entry.read_text().split("Exec=")[1])[0]
    system.refresh_login()
    assert not entry.exists(), "nobody asked for it"
    there, gone = tmp_path / "there", tmp_path / "Sotto 0.6.AppImage"
    there.touch()
    entry.parent.mkdir()
    was = write(there)
    system.refresh_login()
    assert entry.read_bytes() == was
    write(gone)
    system.refresh_login()
    assert starts() == system.command()[0]
    if system.MAC:  # the old app may still lie beside the new one
        monkeypatch.setattr(system, "FROZEN", True)
        old = tmp_path / "Sotto.app/Contents/MacOS/Sotto"
        old.parent.mkdir(parents=True)
        old.touch()
        write(old)
        system.refresh_login()
        assert starts() == system.command()[0]


@pytest.mark.parametrize("names, said", [
    (["Finder", "Wispr Flow", "Wispr Flow Helper (Renderer)"], "Wispr Flow"),   # macOS
    (["explorer", "wispr flow"], "Wispr Flow"), (["Wispr Flow.exe"], "Wispr Flow"),  # Windows
    (["bash", "wispr-flow"], "Wispr Flow"), (["wisprflow"], "Wispr Flow"),   # GNU/Linux
    (["librewispr", "LibreWispr", "workflow", "wispr-flow-notes.txt", "flow"], ""), ([], ""),
])
def test_another_program_that_listens_to_the_same_key(monkeypatch, names, said):
    monkeypatch.setattr(system, "_running", lambda: names)
    assert system.rival() == said


def test_no_list_of_programs_is_no_reason_to_fail(monkeypatch):
    def fails():
        raise OSError
    monkeypatch.setattr(system, "_running", fails)
    assert system.rival() == ""


def test_the_programs_that_run_are_found():
    """For real, on every system."""
    assert any("python" in name.lower() or "pytest" in name.lower() for name in system._running())
