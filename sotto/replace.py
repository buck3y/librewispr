"""Putting a new version in the place of this one.

The app can't do that itself, because it has to close for it. So it starts a second copy of the version that is running, the helper:

    the app                                                 the helper (finish)
    has downloaded and checked the file, and starts it
                                                            checks the file again, unpacks it, tries it, and says "ready"
    waits for a quiet moment, says "go" and closes
                                                            puts the new version in place, starts it, and waits until it says that it's there
                                                            (arrived). If it never does, the old one comes back and is started again

If the app closes without a "go", nothing happens. How it works on each system is in the four classes. On Debian and Ubuntu, the helper needs an administrator, whose
part is `administer`: it trusts nobody, and does all the checking again on a copy of its own.

Nothing may be imported once the new version is in place: this program would look for it in the files of the other one."""
from __future__ import annotations

import ctypes
import errno
import json
import os
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from pathlib import Path

from . import release
from .release import DAMAGED, Trouble
from .system import FROZEN, MAC, WINDOWS, folder

FOLDER = folder("CACHE") / "update"
PATIENCE = 120  # seconds until a new version has to have started. The first time takes long: the system looks through all of its files
FULL = "There isn't enough room on the disk for the update"
NO_START = "The new version doesn't start on this computer"
UNREADABLE = "The files of the new version couldn't be read"
_QUIET = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, **({"creationflags": 0x08000000} if WINDOWS else {})}  # CREATE_NO_WINDOW


class ByHand(Trouble):
    """Nobody can be asked for a password here. The one line for a terminal is what it says."""


def private(at: Path) -> Path:
    """The folder for the files of an update, where nobody but the user can write."""
    at.mkdir(parents=True, exist_ok=True)
    if not WINDOWS:  # there, it's in the user's own profile, which is closed to others
        found = at.lstat()
        if not stat.S_ISDIR(found.st_mode) or found.st_uid != os.getuid():
            raise Trouble(f"{at} belongs to somebody else")
        at.chmod(0o700)
    return at


def environment() -> dict[str, str]:
    """For starting a program anew, without what belongs to this copy."""
    return {k: v for k, v in os.environ.items() if k not in ("APPIMAGE", "APPDIR", "ARGV0", "OWD") and not k.startswith(("_PYI_", "_MEIPASS"))}


def _run(*cmd, wrong: str) -> None:
    try:
        if subprocess.run([str(c) for c in cmd], **_QUIET).returncode == 0:
            return
    except OSError:
        pass
    raise Trouble(wrong)


def _starts(program: Path, version: str) -> None:
    """Tried before anything is replaced: does it run here, and is it what it says?"""
    try:
        said = subprocess.run([str(program), "--version"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=PATIENCE, env=environment()).stdout.strip()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        said = ""
    if said != version:
        raise Trouble(NO_START)


def _gone(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        with suppress(OSError):
            path.unlink(missing_ok=True)


class Way:
    """One way of having installed LibreWispr. `at` is what gets replaced."""
    kind = ""
    room = 5     # how many times the size of the download it needs on the disk for a while. Unpacked, LibreWispr is four times as large
    note = ""    # what else happens, said before the click
    new = old = None

    def __init__(self, at: Path):
        self.at = at

    def helper(self) -> list[str]:
        """The program that puts the new version in place: this one, which is known to work."""
        return [str(self.at)]

    def prepare(self, file: Path, version: str, sha: str) -> None:
        """While the app is still running."""

    def replace(self, file: Path, sha: str) -> None:
        """The app has closed."""

    def undo(self) -> None:
        """The new version didn't start."""

    def start(self, args: list[str]) -> subprocess.Popen:
        return subprocess.Popen([str(self.at), *args], env=environment(), start_new_session=True, **_QUIET)

    def tidy(self) -> None:
        for left in (self.new, self.old):
            if left:
                _gone(left)


class AppImage(Way):
    """A single file, replaced where it is and under the name it has, because the menu and the start at login point there."""
    kind, room = "appimage", 2

    def __init__(self, at: Path):
        super().__init__(at)
        self.new, self.old = at.with_name(f".{at.name}.new"), at.with_name(f".{at.name}.old")

    @staticmethod
    def here() -> Path | None:
        image, inside = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
        if not image or not inside or not Path(sys.executable).resolve().is_relative_to(Path(inside).resolve()):
            return None  # a terminal or an editor that is an AppImage itself hands its own name on to what is started from it
        at = Path(image).resolve()  # the file itself, where there's a link to it
        return at if at.is_file() and os.access(at, os.W_OK) and os.access(at.parent, os.W_OK) else None

    @staticmethod
    def file(version: str) -> str:
        return f"LibreWispr-{version}-x86_64.AppImage"

    def prepare(self, file: Path, version: str, sha: str) -> None:
        self.tidy()
        release.take(file, self.new, sha, 0o700)
        self.new.chmod(stat.S_IMODE(self.at.stat().st_mode) | 0o700)
        _starts(self.new, version)

    def replace(self, file: Path, sha: str) -> None:
        try:
            os.link(self.at, self.old)
        except OSError:  # a disk without that, such as a USB stick
            shutil.copy2(self.at, self.old)
        with release.hold(self.new) as f:
            release.check(f, sha)
        os.replace(self.new, self.at)

    def undo(self) -> None:
        os.replace(self.old, self.at)


class Package(Way):
    """The .deb. Only an administrator can install it, so the system asks for a password."""
    kind, room, note = "deb", 10, "Your computer asks for your password."
    AT, LISTED = Path("/opt/sotto/sotto"), Path("/var/lib/dpkg/info/librewispr.list")
    _admin = None

    @classmethod
    def here(cls) -> Path | None:
        return cls.AT if Path(sys.executable).resolve() == cls.AT and cls.LISTED.exists() and shutil.which("apt-get") else None

    @staticmethod
    def file(version: str) -> str:
        return f"librewispr_{version}_amd64.deb"

    def prepare(self, file: Path, version: str, sha: str) -> None:
        trial = file.parent / "trial"
        _gone(trial)
        _run("dpkg-deb", "-x", file, trial, wrong=FULL)
        try:  # afterwards it can't be undone, because the old package isn't there any more
            _starts(trial / self.AT.relative_to("/"), version)
        finally:
            _gone(trial)
        line = ["install-update", str(file.parent), version]
        by_hand = ByHand(shlex.join(["sudo", "librewispr", *line]))
        try:
            self._admin = subprocess.Popen(["pkexec", "--disable-internal-agent", str(self.at), *line, "--wait"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError:
            raise by_hand from None
        said = self._admin.stdout.readline().strip()
        if said == "ready":
            return
        code = self._admin.wait()
        if said.startswith("no "):
            raise Trouble(said[3:])
        raise Trouble("You closed the question for your password, so nothing was changed") if code == 126 else by_hand

    def replace(self, file: Path, sha: str) -> None:
        self._admin.communicate("go\n")
        if self._admin.returncode:
            raise Trouble("Your system couldn't install the new version")

    def undo(self) -> None:
        raise Trouble(NO_START)


class App(Way):
    """macOS: LibreWispr.app, from the disk image."""
    kind = "mac"
    note = "macOS may take the permission for your dictation key away, because Apple hasn't signed the app. LibreWispr then says how to give it again."
    PROGRAM = "Contents/MacOS/LibreWispr"
    _seen = ""

    def __init__(self, at: Path):
        super().__init__(at)
        self.new = at.with_name(".LibreWispr-new.app")  # and where the old one is kept, once they have changed places

    @classmethod
    def here(cls) -> Path | None:
        at = Path(sys.executable).resolve().parents[2]
        # Not from the disk image, and not from the hidden folder where macOS runs what was never moved out of Downloads.
        return at if at.suffix == ".app" and at.parent in (Path("/Applications"), Path.home() / "Applications") and os.access(at.parent, os.W_OK) and os.access(at, os.W_OK) else None

    @staticmethod
    def file(version: str) -> str:
        return f"LibreWispr-{version}-{'apple-silicon' if platform.machine() == 'arm64' else 'intel'}.dmg"

    def helper(self) -> list[str]:
        return [str(self.at / self.PROGRAM)]

    def prepare(self, file: Path, version: str, sha: str) -> None:
        self.tidy()
        disk = file.parent / "disk"
        disk.mkdir(exist_ok=True)
        _run("hdiutil", "attach", "-quiet", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", disk, file, wrong="macOS couldn't open the file with the new version")
        try:
            _run("ditto", disk / "LibreWispr.app", self.new, wrong="macOS didn't let LibreWispr write to the Applications folder, or the disk is full")
        finally:
            subprocess.run(["hdiutil", "detach", "-quiet", "-force", str(disk)], **_QUIET)
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(self.new)], **_QUIET)  # "from the internet". Only from this copy, which has been checked
        _run("codesign", "--verify", "--deep", self.new, wrong=DAMAGED)
        _starts(self.new / self.PROGRAM, version)
        self._seen = release.digest(self.new)

    def replace(self, file: Path, sha: str) -> None:
        if release.digest(self.new) != self._seen:
            raise Trouble(DAMAGED)
        try:
            _swap(self.new, self.at)
        except OSError:
            raise Trouble("macOS didn't let LibreWispr replace itself in the Applications folder") from None

    def undo(self) -> None:
        subprocess.run(["pkill", "-f", f"^{re.escape(str(self.at / self.PROGRAM))} run"], **_QUIET)
        time.sleep(1)
        _swap(self.new, self.at)

    def start(self, args: list[str]) -> subprocess.Popen:
        # Opened by the system and not by us: macOS would ask for our permissions, not its. This "open" ends when the app does.
        return subprocess.Popen(["open", "-n", "-W", str(self.at), "--args", *args], env=environment(), start_new_session=True, **_QUIET)


class Setup(Way):
    """Windows: the setup replaces the files. What it had before is copied first, and the helper runs from there."""
    kind, room = "windows", 7
    PROGRAM = "LibreWispr.exe"

    def __init__(self, at: Path):
        super().__init__(at)
        self.kept = FOLDER / "old"

    @staticmethod
    def here() -> Path | None:
        at = Path(sys.executable).resolve().parent
        return at if (at / "unins000.exe").exists() and os.access(at, os.W_OK) else None  # and not a copy without a setup

    @staticmethod
    def file(version: str) -> str:
        return f"LibreWispr-{version}-setup.exe"

    def helper(self) -> list[str]:
        _gone(self.kept)
        shutil.copytree(self.at, self.kept)
        return [str(self.kept / "sotto-cli.exe")]  # the same program, which can be talked to: LibreWispr.exe has no input or output

    def replace(self, file: Path, sha: str) -> None:
        with release.hold(file) as f:  # nobody can change it until the setup is through
            release.check(f, sha)
            _run(file, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER", "/CLOSEAPPLICATIONS", "/NORESTARTAPPLICATIONS", f"/DIR={self.at}", f"/LOG={file.parent / 'setup.log'}",
                 wrong="The setup of the new version didn't work")

    def undo(self) -> None:
        for wait in (1, 2, 4, 8, 0):
            shutil.rmtree(self.at / "_internal", ignore_errors=True)
            try:
                shutil.copytree(self.kept, self.at, dirs_exist_ok=True)
                return
            except OSError:  # a virus scanner may still have its hands on some of them
                if not wait:
                    raise
                time.sleep(wait)

    def start(self, args: list[str]) -> subprocess.Popen:
        return subprocess.Popen([str(self.at / self.PROGRAM), *args], env=environment(), **_QUIET)


WAYS = {w.kind: w for w in (Setup, App, Package, AppImage)}


def way() -> Way | None:
    """How this copy was installed. None for one that LibreWispr can't replace, such as a checkout of the source."""
    if not FROZEN:
        return None
    for one in [Setup] if WINDOWS else [App] if MAC else [Package, AppImage]:
        if at := one.here():
            return one(at)
    return None


def _swap(a: Path, b: Path) -> None:
    """Two folders change places at one stroke, or in steps where the disk can't."""
    with suppress(AttributeError):
        if ctypes.CDLL(None).renamex_np(os.fsencode(a), os.fsencode(b), 2) == 0:  # RENAME_SWAP
            return
    aside = a.with_name(a.name + ".aside")
    os.rename(b, aside)
    try:
        os.rename(a, b)
    except OSError:
        os.rename(aside, b)
        raise
    os.rename(aside, a)


# --- the helper ---------------------------------------------------------------------------------------------

def _note(version: str, why: str = "") -> None:
    """For whichever version starts next."""
    with suppress(OSError):
        (FOLDER / "result.json").write_text(json.dumps({"version": version, "why": why}), encoding="utf-8")


def result() -> dict:
    """How the last update went: {"version", "why"}, with a reason if it didn't."""
    try:
        got = json.loads((FOLDER / "result.json").read_text(encoding="utf-8"))
        return {"version": str(got["version"]), "why": str(got["why"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def sweep(how: Way | None) -> None:
    """Nothing is being installed: away with what is left of the last time."""
    if how:
        how.tidy()
    _gone(FOLDER)


def arrived() -> None:
    """Said by the app once its window is there and it answers."""
    if (FOLDER / "result.json").exists():
        with suppress(OSError):
            (FOLDER / "arrived").write_text(release.__version__)


def _is_there(started: subprocess.Popen, version: str) -> bool:
    end = time.monotonic() + PATIENCE
    while time.monotonic() < end:
        with suppress(OSError):
            if (FOLDER / "arrived").read_text() == version:
                return True
        if (code := started.poll()) is not None:
            end = min(end, time.monotonic() + (1 if code else 10))  # without an error, somebody may have opened it at the same moment, and it's that one that says so
        time.sleep(0.1)
    return False


def _tell(what: str) -> None:
    with suppress(OSError, ValueError):  # the app may be gone
        print(what, flush=True)


def _checked(at: Path, version: str, one: type[Way]) -> tuple[Path, str]:
    """The file of a newer version, as the signed list next to it says."""
    if not release.newer(version):
        raise Trouble("That isn't a newer version")
    name = one.file(version)
    return at / name, release.checksum(release.read(at / release.LIST), release.read(at / release.SIGNATURE), name)


def finish(args: list[str]) -> int:
    """finish-update VERSION KIND WHERE [arguments for the start]: the helper. See the top."""
    version, kind, at, *start = args
    how = WAYS[kind](Path(at))
    os.chdir(Path.home())  # nobody's folder is in use because of this
    if WINDOWS:
        ctypes.windll.kernel32.SetDllDirectoryW(None)  # or the setup would find our libraries before its own
    try:
        file, sha = _checked(private(FOLDER), version, WAYS[kind])
        with release.hold(file) as f:
            release.check(f, sha)
        how.prepare(file, version, sha)
    except (Trouble, OSError) as e:
        _tell(f"{'hand' if isinstance(e, ByHand) else 'no'} {said(e)}")
        how.tidy()
        return 1
    _tell("ready")
    if sys.stdin.readline().strip() != "go":
        how.tidy()
        return 1
    sys.stdin.read()  # this ends when the app has
    _gone(FOLDER / "arrived")
    _note(version)
    try:
        how.replace(file, sha)
        why = ""
    except (Trouble, OSError) as e:
        why = said(e, "The new version couldn't be put in place")
        with suppress(Trouble, OSError):
            if kind == "windows":  # the setup may have got halfway
                how.undo()
    if not why:
        new = how.start(start)
        if _is_there(new, version):
            how.tidy()
            return 0
        why = NO_START
        with suppress(OSError):
            new.kill()
            new.wait(5)
        try:
            how.undo()
        except (Trouble, OSError):
            _note(version, why)
            return 1
    how.tidy()
    _note(version, why)
    how.start(start)
    return 1


def said(e: Exception, otherwise: str = UNREADABLE) -> str:
    if isinstance(e, Trouble):
        return str(e)
    return FULL if e.errno in (errno.ENOSPC, errno.EDQUOT) or getattr(e, "winerror", 0) in (39, 112) else otherwise


# --- the administrator's part, on Debian and Ubuntu ------------------------------------------------------------

SAFE = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"}


def administer(args: list[str]) -> int:
    """install-update FOLDER VERSION [--wait]: started by pkexec or sudo. The folder is the user's, and what's in it may change at any moment. So everything is copied to
    where only an administrator can write, and only the copy is checked and installed."""
    if len(args) < 2 or os.geteuid():
        print("LibreWispr runs this by itself to install an update. In a terminal: sudo librewispr install-update FOLDER VERSION", file=sys.stderr)
        return 2
    theirs, version, wait = Path(args[0]), args[1], "--wait" in args[2:]
    mine = Path(tempfile.mkdtemp(prefix="librewispr-update-", dir="/var/tmp"))
    try:
        for name in (release.LIST, release.SIGNATURE):
            (mine / name).write_bytes(release.read(theirs / name))
        file, sha = _checked(mine, version, Package)
        release.take(theirs / file.name, file, sha, 0o644)
        mine.chmod(0o755)  # apt reads it as another user
        if wait:
            _tell("ready")
            if sys.stdin.readline().strip() != "go":
                return 1
        else:
            print(f"Installing LibreWispr {version}", flush=True)
        # Nothing else may have to go for it.
        return subprocess.run(["apt-get", "install", "-y", "-q", "--no-remove", "-o", "DPkg::Lock::Timeout=120", str(file)], stdin=subprocess.DEVNULL, stdout=sys.stderr, env=SAFE, cwd="/").returncode
    except (Trouble, OSError) as e:
        _tell(f"no {said(e)}" if wait else said(e))
        return 1
    finally:
        shutil.rmtree(mine, ignore_errors=True)
