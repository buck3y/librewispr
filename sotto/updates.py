"""Is there a newer LibreWispr? Nobody would hear of one otherwise, not even of a corrected mistake.

It asks only once somebody has said yes: one question a day to GitHub, where LibreWispr is published, for the newest release. Along with it goes the name "LibreWispr"
and nothing about the user or this computer, though GitHub sees the internet address, as every website does.

Nothing is downloaded or installed without a click on "Update now". What may be installed is decided in release.py, and how in replace.py."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager, suppress
from pathlib import Path

import httpx
from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from . import __version__, release, replace
from .release import LIST, SIGNATURE, Trouble, newer, number

URL = "https://api.github.com/repos/librewispr-org/librewispr-app/releases/latest"  # never a draft or a test version
PAGE = "https://github.com/librewispr-org/librewispr-app/releases/tag/"
FILES = "https://github.com/librewispr-org/librewispr-app/releases/download/"
# Nothing is fetched from anywhere else, whatever an answer says. The last two are where GitHub keeps the files of a release.
GITHUB = {"https://api.github.com", "https://github.com", "https://objects.githubusercontent.com", "https://release-assets.githubusercontent.com"}
DAY_S = 86400
MOST = 4  # of the new things are shown. The page has the rest
OFFLINE = "LibreWispr couldn't reach GitHub"
CUT_OFF = "The internet connection broke off during the download"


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


@contextmanager
def _get(url: str, **headers: str):
    """An answer from GitHub, and from nobody else: where it sends us on to another address, that has to be one of its own."""
    with httpx.Client(headers={"User-Agent": "LibreWispr", **headers}, timeout=20) as client:
        for _ in range(5):
            to = httpx.URL(url)
            if f"{to.scheme}://{to.netloc.decode()}" not in GITHUB:
                raise Trouble("GitHub sent LibreWispr on to an address that isn't GitHub's")
            with client.stream("GET", to) as r:
                if not r.has_redirect_location:
                    yield r
                    return
                url = str(to.join(r.headers["Location"]))
    raise Trouble(OFFLINE)


def _small(url: str, most: int) -> bytes:
    with _get(url) as r:
        r.raise_for_status()
        got = b""
        for piece in r.iter_bytes(1 << 14):
            got += piece
            if len(got) > most:
                raise ValueError("too long")
        return got


def ask() -> dict | None:
    """The newest release: {"version", "news", "files"}. Empty if the answer makes no sense, and None if the question never got there."""
    try:
        got = json.loads(_small(URL, 4_000_000))
        version = str(got["tag_name"])
        if not number(version) or got.get("draft") or got.get("prerelease"):
            return {}
        return {"version": version, "news": headlines(str(got.get("body") or "")), "files": [str(a["name"])[:100] for a in got.get("assets") or []][:50]}
    except (httpx.ConnectError, httpx.ConnectTimeout):
        return None
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, KeyError, TypeError, AttributeError, Trouble):
        return {}


def fetch(version: str, name: str, room: int, step: Callable[[int, int], None], stopped: Callable[[], bool]) -> None:
    """One file of a release, checked, with the signed list next to it. A download that broke off goes on where it was."""
    to = replace.private(replace.FOLDER)
    try:
        listed, signature = _small(FILES + f"{version}/{LIST}", release.SMALL), _small(FILES + f"{version}/{SIGNATURE}", release.SMALL)
        sha = release.checksum(listed, signature, name)
        (to / LIST).write_bytes(listed)
        (to / SIGNATURE).write_bytes(signature)
        part = to / f"{name}.part"
        have = part.stat().st_size if part.exists() else 0
        if not (to / name).exists():
            with _get(FILES + f"{version}/{name}", **{"Accept-Encoding": "identity"}, **({"Range": f"bytes={have}-"} if have else {})) as r:
                if r.status_code != 416:  # nothing is missing any more
                    r.raise_for_status()
                    have = have if r.status_code == 206 else 0
                    size = have + int(r.headers.get("Content-Length", 0))
                    if not have < size <= release.MOST:
                        raise Trouble(release.DAMAGED)
                    if shutil.disk_usage(to).free < size * room - have:
                        raise Trouble(f"{replace.FULL}. It needs about {size * room / 1e9:.1f} GB free")
                    with open(part, "ab" if have else "wb") as f:
                        for piece in r.iter_raw():
                            if stopped():
                                return
                            f.write(piece)
                            have += len(piece)
                            if have > size:
                                raise Trouble(release.DAMAGED)
                            step(have, size)
                    if have < size:
                        raise Trouble(CUT_OFF)
            part.replace(to / name)
        with release.hold(to / name) as f:
            release.check(f, sha)
    except httpx.HTTPStatusError as e:
        missing = e.response.status_code == 404
        raise Trouble(release.UNSIGNED if missing and SIGNATURE in str(e.request.url) else "GitHub doesn't have the file for this computer" if missing else OFFLINE) from None
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise Trouble(OFFLINE) from None
    except httpx.HTTPError:
        raise Trouble(CUT_OFF) from None
    except OSError as e:
        raise Trouble(replace.said(e)) from None
    except (ValueError, httpx.InvalidURL):
        raise Trouble(release.UNSIGNED) from None
    except Trouble as e:
        if str(e) == release.DAMAGED:  # start again from nothing
            for bad in (name, f"{name}.part"):
                (to / bad).unlink(missing_ok=True)
        raise


class Updates(QObject):
    """The card on Home. `step` says where an update is: empty (there may be a new version), loading, waiting, installing, failed, hand (one line for a terminal), or done."""
    changed = Signal()
    found = Signal(str)  # a new version that nobody has been told about yet
    _answered = Signal(object)
    _loaded = Signal(int, int)
    _came = Signal(str, str)

    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config, self._busy = config, False
        self.way = replace.way() if release.public() else None
        # The app says what these are, once it's there: is somebody talking or text on its way, is the window open, and how to close.
        self.occupied, self.seen, self.leave = (lambda: False), (lambda: True), QGuiApplication.quit
        self._answered.connect(self._set)
        self._loaded.connect(self._set_share)
        self._came.connect(self._on)
        self._stop, self._share, self._loader, self._helper, self._line = threading.Event(), (0, 0), None, None, -1
        last = replace.result()
        self._version = last.get("version", "")
        self._step, self._why = ("failed", last["why"]) if last.get("why") else ("done", "") if self._version == __version__ else ("", "")
        self._soon = QTimer(self, interval=20_000, singleShot=True)  # not while everything is starting
        self._later = QTimer(self, interval=3600_000)
        for timer in (self._soon, self._later):
            timer.timeout.connect(self.look)
            timer.start()
        self._soon.timeout.connect(self._tidy)
        self._up = QTimer(self, interval=1500, singleShot=True)
        self._up.timeout.connect(replace.arrived)
        self._up.start()
        self._quiet, self._calm, self._then = QTimer(self, interval=500), 0, None
        self._quiet.timeout.connect(self._listen)

    # --- what the card shows ------------------------------------------------------------------------------------
    question = Property(bool, lambda s: s.config["updates"] == "", notify=changed)
    step = Property(str, lambda s: s._step, notify=changed)
    share = Property(float, lambda s: s._share[0] / s._share[1] if s._share[1] else 0.0, notify=changed)
    why = Property(str, lambda s: s._why, notify=changed)

    def _news(self) -> dict:
        seen = self.config["updates_seen"]
        version = seen.get("version", "")
        if self.config["updates"] != "yes" or version == seen.get("away") or not newer(version):
            return {}
        return {"version": version.removeprefix("v"), "news": seen.get("news", [])}

    news = Property(dict, _news, notify=changed)

    def _can(self) -> bool:
        """Only where it can work: the release is signed, and has the file for this computer."""
        return bool(self.way and self._news() and {LIST, SIGNATURE, self.way.file(self._news()["version"])} <= set(self.config["updates_seen"].get("files", [])))

    can = Property(bool, _can, notify=changed)

    def _title(self) -> str:
        return {"loading": f"Downloading LibreWispr {self._version}", "waiting": f"LibreWispr {self._version} is ready", "installing": f"Installing LibreWispr {self._version}",
                "failed": "The update didn't work", "hand": "One step is left", "done": f"LibreWispr is up to date: {self._version}"}.get(self._step, "Update available")

    def _detail(self) -> str:
        done, size = self._share
        return {"loading": f"{done / 1e6:.0f} of {size / 1e6:.0f} MB. You can go on dictating." if size else "You can go on dictating.",
                "waiting": "It goes in as soon as nobody is dictating or recording. LibreWispr closes for a moment and opens again.",
                "installing": ("Your computer asks for your password. " if self.way and self.way.kind == "deb" else "") + "LibreWispr closes for a moment and opens again.",
                "failed": f"{self._why}. You still have LibreWispr {__version__}, which works as before.",
                "hand": "LibreWispr can't ask for your password here. Copy this line into a terminal. Afterwards, quit LibreWispr and open it again.",
                "done": "Your settings, history, words and models are as they were."}.get(
                    self._step, f"LibreWispr {self._news().get('version', '')} is out, and you have {__version__}. " + ("This is new:" if self._news().get("news") else "The download page says what is new."))

    title = Property(str, _title, notify=changed)
    detail = Property(str, _detail, notify=changed)
    note = Property(str, lambda s: f"LibreWispr downloads it, closes for a moment and opens again. Your settings, history, words and models stay. {s.way.note}".strip() if s._can() else "", notify=changed)

    # --- asking -------------------------------------------------------------------------------------------------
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
            self._step = "" if self._step == "done" and self._news() else self._step  # it was up to date until now
            self.changed.emit()
            if (new := self._news()) and not self._step and self.config["updates_seen"].get("told") != new["version"]:
                self._when_quiet(self._tell)

    def _tell(self) -> None:
        """Once for each version, for those who never open the window."""
        if (new := self._news()) and not self._step:
            self.config.set("updates_seen", {**self.config["updates_seen"], "told": new["version"]})
            self.found.emit(new["version"])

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
        if self._step != "done":
            self.config.set("updates_seen", {**self.config["updates_seen"], "away": self.config["updates_seen"].get("version", "")})
        self._go("")

    # --- installing ---------------------------------------------------------------------------------------------
    def _go(self, step: str, why: str = "") -> None:
        self._step, self._why = step, why
        self.changed.emit()

    @Slot()
    def install(self) -> None:
        """The click. A second one does nothing."""
        if self._step not in ("", "failed") or not self._can():
            return
        self._version, self._share, self._stop = self._news()["version"], (0, 0), threading.Event()
        self._go("loading")
        self._loader = threading.Thread(target=self._load, args=(self.config["updates_seen"]["version"], self.way.file(self._version), self._stop, self._loader), daemon=True)
        self._loader.start()

    def _load(self, tag: str, name: str, stop: threading.Event, before: threading.Thread | None) -> None:
        shown = 0.0
        if before:
            before.join()  # it was stopped, and may still be writing its last piece

        def step(done: int, size: int) -> None:
            nonlocal shown
            if done == size or time.monotonic() - shown > 0.2:
                shown = time.monotonic()
                self._loaded.emit(done, size)
        try:
            fetch(tag, name, self.way.room, step, stop.is_set)
            came = ("waiting", "")
        except Trouble as e:
            came = ("failed", str(e))
        if not stop.is_set():
            self._came.emit(*came)

    def _set_share(self, done: int, size: int) -> None:
        self._share = (done, size)
        self.changed.emit()

    @Slot()
    def stop(self) -> None:
        """Until the new version is being put in place, it can still be left for another time."""
        if self._step in ("loading", "waiting"):
            self._stop.set()
            self._quiet.stop()
            self._go("")

    def _on(self, what: str, why: str) -> None:
        """Something has come from the download or the helper."""
        if what == "waiting" and self._step == "loading" and not self._stop.is_set():
            self._go("waiting")
            self._when_quiet(self._begin)
        elif what == "ready":
            self._when_quiet(self._hand_over)
        elif what in ("failed", "hand"):
            self._go(what, why)

    def _when_quiet(self, do: Callable[[], None]) -> None:
        self._then, self._calm = do, 0
        self._quiet.start()

    def _listen(self) -> None:
        """Two seconds in which nobody talks and no text is on its way: then it isn't between two dictations either."""
        self._calm = 0 if self.occupied() else self._calm + 1
        if self._calm >= 4:
            self._quiet.stop()
            self._then()

    def _begin(self) -> None:
        self._go("installing")
        threading.Thread(target=self._start_helper, args=(self._version, ["run"] if self.seen() else ["run", "--hidden"]), daemon=True).start()

    def _start_helper(self, version: str, start: list[str]) -> None:
        quiet = {"creationflags": 0x08000000} if replace.WINDOWS else {"start_new_session": True}
        mine, self._line = os.pipe()  # nobody closes our end. So the helper hears that this program has really ended, and not only that it's about to
        try:
            cmd = [*self.way.helper(), "finish-update", version, self.way.kind, str(self.way.at), *start]
            self._helper = subprocess.Popen(cmd, stdin=mine, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=replace.environment(), cwd=Path.home(), **quiet)
            what, _, why = self._helper.stdout.readline().strip().partition(" ")
            came = ("ready", "") if what == "ready" else ("hand" if what == "hand" else "failed", why or "The new version couldn't be put in place")
        except OSError as e:
            came = ("failed", replace.said(e))
        finally:
            os.close(mine)
        if came[0] != "ready":
            os.close(self._line)
        self._came.emit(*came)

    def _hand_over(self) -> None:
        with suppress(OSError):
            os.write(self._line, b"go\n")
            return self.leave()
        self._go("failed", "The new version couldn't be put in place")

    def _tidy(self) -> None:
        """What an update has left behind."""
        if self._step in ("", "done", "failed"):
            threading.Thread(target=replace.sweep, args=(self.way,), daemon=True).start()
