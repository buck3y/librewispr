"""A folder that LibreWispr looks into now and then. Sound and video that arrive there become text by themselves: voice memos that a phone
syncs to this computer, or the recordings that Zoom and OBS leave behind."""
from __future__ import annotations

import time
from pathlib import Path

from .store import Store

EVERY_S = 10
SETTLED_S = 5  # a file that is still being written or synced keeps changing
SUFFIXES = set(".wav .mp3 .m4a .aac .flac .ogg .opus .oga .wma .aiff .aif .amr .caf .3gp .mp4 .mov .mkv .webm .avi .m4v".split())


class Inbox:
    def __init__(self, store: Store):
        self.store = store
        self._sizes: dict[str, int] = {}  # what was there at the last look

    @staticmethod
    def _files(folder: Path) -> dict[str, tuple[int, float]]:
        found = {}
        try:
            for f in folder.iterdir():
                if f.suffix.lower() in SUFFIXES and not f.name.startswith(".") and f.is_file():
                    s = f.stat()
                    found[str(f)] = s.st_size, s.st_mtime
        except OSError:  # a drive that isn't there right now
            pass
        return found

    def begin(self, folder: str) -> None:
        """A folder has been chosen. What is in it already stays as it is: that could be years of files."""
        for path, (size, _) in self._files(Path(folder)).items():
            self.store.mark_seen(path, size)

    def look(self, folder: str) -> list[tuple[str, int]]:
        """What has fully arrived there, the oldest first. For any thread: a network drive can take its time to answer."""
        files, now = self._files(Path(folder)), time.time()
        before, self._sizes = self._sizes, {p: size for p, (size, _) in files.items()}
        return [(path, size) for path, (size, changed) in sorted(files.items(), key=lambda f: f[1][1]) if size and before.get(path) == size and now - changed > SETTLED_S]

    def take(self, there: list[tuple[str, int]]) -> str:
        """The first of them that is new, or "". It isn't given out again."""
        for path, size in there:
            if not self.store.was_seen(path, size):
                self.store.mark_seen(path, size)
                return path
        return ""
