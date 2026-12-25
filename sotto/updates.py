"""Is there a newer LibreWispr? Nobody would hear of one otherwise, not even of a corrected mistake.

It asks only once somebody has said yes: one question a day to GitHub, where LibreWispr is published, for the newest release. Along with it goes the name "LibreWispr"
and nothing about the user or this computer, though GitHub sees the internet address, as every website does. Nothing is downloaded or installed here."""
from __future__ import annotations

import re
import threading
import time

import httpx
from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices

from . import __version__

URL = "https://api.github.com/repos/librewispr-org/librewispr-app/releases/latest"  # never a draft or a test version
PAGE = "https://github.com/librewispr-org/librewispr-app/releases/tag/"
DAY_S = 86400
MOST = 4  # of the new things are shown. The page has the rest


def number(version: str) -> tuple[int, ...]:
    """For comparing: 0.10 is newer than 0.9.4, and the same as 0.10.0. Empty for anything that isn't a plain version."""
    m = re.fullmatch(r"v?(\d{1,5}(?:\.\d{1,5}){0,3})", version)
    parts = [int(n) for n in m[1].split(".")] if m else []
    while parts and not parts[-1]:
        parts.pop()
    return tuple(parts)


def newer(version: str, mine: str = __version__) -> bool:
    return bool(number(mine)) and number(version) > number(mine)


def headlines(notes: str) -> list[str]:
    """What is new, in a few lines: how each point of the release notes begins. Only words, whatever else is in there."""
    top = re.split(r"(?m)^#+ *download\b|(?<=\n)# ", notes.replace("\r", ""), maxsplit=1, flags=re.I)[0]  # older versions may follow
    points = re.findall(r"(?m)^[-*+] +(.+)", top)
    bold = [m[1] for p in points if (m := re.match(r"\*\*(.+?)\*\*", p))]
    out = []
    for line in bold or [re.split(r"(?<=[.!?]) ", p)[0] for p in points]:
        line = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", line)
        line = " ".join(re.sub(r"\*\*|`|<[^>]*>", "", line).split()).rstrip(".,:")
        if line:
            out.append(line if len(line) <= 110 else line[:110].rpartition(" ")[0] + "\u2026")
    return out[:MOST]


def ask() -> dict | None:
    """The newest release: {"version", "news"}. Empty if the answer makes no sense, and None if the question never got there."""
    try:
        r = httpx.get(URL, headers={"User-Agent": "LibreWispr"}, timeout=15, follow_redirects=True)
        got = r.json() if r.is_success else {}
        version = str(got["tag_name"])
        return {"version": version, "news": headlines(str(got.get("body") or ""))} if number(version) and not got.get("draft") and not got.get("prerelease") else {}
    except (httpx.ConnectError, httpx.ConnectTimeout):
        return None
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


class Updates(QObject):
    changed = Signal()
    _answered = Signal(object)

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config, self._busy = config, False
        self._answered.connect(self._set)
        self._soon = QTimer(self, interval=20_000, singleShot=True)  # not while everything is starting
        self._later = QTimer(self, interval=3600_000)
        for timer in (self._soon, self._later):
            timer.timeout.connect(self.look)
            timer.start()

    question = Property(bool, lambda s: s.config["updates"] == "", notify=changed)

    def _news(self) -> dict:
        seen = self.config["updates_seen"]
        version = seen.get("version", "")
        if self.config["updates"] != "yes" or version == seen.get("away") or not newer(version):
            return {}
        return {"version": version.removeprefix("v"), "news": seen.get("news", [])}

    news = Property(dict, _news, notify=changed)

    @Slot()
    def look(self) -> None:
        """Ask, if that's wanted and nobody has asked for a day. Without internet, try again in an hour and say nothing."""
        if self.config["updates"] != "yes" or self._busy or 0 <= time.time() - self.config["updates_seen"].get("at", 0) < DAY_S:
            return
        self._busy = True
        threading.Thread(target=lambda: self._answered.emit(ask()), daemon=True).start()

    def _set(self, got: dict | None) -> None:
        self._busy = False
        if got is not None:
            self.config.set("updates_seen", {**self.config["updates_seen"], "at": time.time(), **got})
            self.changed.emit()

    @Slot()
    def refresh(self) -> None:
        """Somebody has answered the question, or changed the setting."""
        self.changed.emit()
        self.look()

    @Slot()
    def open(self) -> None:
        QDesktopServices.openUrl(QUrl(PAGE + self.config["updates_seen"].get("version", "")))

    @Slot()
    def putAway(self) -> None:
        """Not now. The next version is mentioned again."""
        self.config.set("updates_seen", {**self.config["updates_seen"], "away": self.config["updates_seen"].get("version", "")})
        self.changed.emit()
