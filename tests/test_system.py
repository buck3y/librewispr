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
