"""Things that depend on the system, or on how Python and Qt share one program."""
import gc
import threading
import weakref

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
    if system.WINDOWS or system.MAC:
        return
    entry = tmp_path / "autostart/sotto.desktop"
    monkeypatch.setattr(system, "_login_file", lambda: entry)
    system.refresh_login()
    assert not entry.exists(), "nobody asked for it"
    there, gone = tmp_path / "there", tmp_path / "Sotto 0.6.AppImage"
    there.touch()
    entry.parent.mkdir()
    for program, stays in ((there, True), (gone, False)):
        entry.write_text(was := f'[Desktop Entry]\nExec="{program}" run --hidden\n')
        system.refresh_login()
        assert (entry.read_text() == was) == stays and (stays or f"Exec={system.command()[0]} run --hidden" in entry.read_text())
