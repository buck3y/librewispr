"""Small differences between operating systems that don't involve the keyboard or windows."""
from __future__ import annotations

import gc
import getpass
import os
import re
import shlex
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

MAC = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"
LINUX = not MAC and not WINDOWS
FROZEN = getattr(sys, "frozen", False)
_HOME = Path.home()
# For httpx: a proxy that is set for the network has no business with what goes from one program to another on this computer, and couldn't reach it.
HERE = {f"all://{host}": None for host in ("127.0.0.1", "localhost", "[::1]")}
_QUIET = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
if WINDOWS:
    _QUIET["creationflags"] = 0x08000000  # CREATE_NO_WINDOW


def ours(parent: Path, name: str, before: str) -> Path:
    """LibreWispr was called Sotto until version 0.9. Whoever used it then keeps their folder, because nothing is as safe as not moving it."""
    return parent / before if (parent / before).is_dir() and not (parent / name).is_dir() else parent / name


def folder(kind: str) -> Path:
    """kind: CONFIG, DATA or CACHE. The XDG variables win on every system, which tests rely on."""
    if base := os.environ.get(f"XDG_{kind}_HOME"):
        return ours(Path(base), "librewispr", "sotto")
    if MAC:
        return ours(_HOME / "Library" / ("Caches" if kind == "CACHE" else "Application Support"), "LibreWispr", "Sotto")
    if WINDOWS:
        base = ours(Path(os.environ.get("APPDATA" if kind == "CONFIG" else "LOCALAPPDATA", _HOME / "AppData/Local")), "LibreWispr", "Sotto")
        return base / "Cache" if kind == "CACHE" else base
    return ours(_HOME / {"CONFIG": ".config", "DATA": ".local/share", "CACHE": ".cache"}[kind], "librewispr", "sotto")


def first_name() -> str:
    try:
        if LINUX or MAC:
            import pwd
            full = pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0]
        else:
            full = ""
        name = (full or getpass.getuser()).split(" ")[0]
    except (KeyError, OSError):
        name = ""
    return name[:1].upper() + name[1:]


def memory_gb() -> float:
    """How much memory this computer has."""
    try:
        if WINDOWS:
            import ctypes
            status = (ctypes.c_ulonglong * 8)()
            ctypes.cast(status, ctypes.POINTER(ctypes.c_ulong))[0] = ctypes.sizeof(status)  # MEMORYSTATUSEX, whose second field is the total
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return status[1] / 2**30
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (OSError, ValueError, AttributeError):
        return 0.0


def tidy(first: bool = False) -> None:
    """Python clears away unused objects in whichever thread happens to run. For Qt's timers and windows it has to be the interface's own,
    or the app crashes. So that is switched off, and the interface calls this a few times a second instead."""
    if first:
        gc.collect()
        gc.freeze()  # what is there from the start stays, and needn't be looked at each time
        gc.disable()
    young, middle, old = gc.get_count()
    if young > 2000:
        gc.collect(2 if old > 10 else 1 if middle > 10 else 0)


def _ask(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=1).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _look() -> str:
    """Where this Linux desktop keeps how it looks."""
    return "org.cinnamon.desktop.interface" if "cinnamon" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower() else "org.gnome.desktop.interface"


def prefers_still() -> bool:
    """Has this computer been asked for less movement?"""
    if WINDOWS:
        import ctypes
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
        return not on.value
    if MAC:
        import AppKit
        return bool(AppKit.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion())
    if "kde" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower():
        try:
            chosen = re.search(r"^AnimationDurationFactor\s*=\s*([\d.]+)", (folder("CONFIG").parent / "kdeglobals").read_text(encoding="utf-8"), re.M)
        except OSError:
            return False
        return bool(chosen) and float(chosen[1]) == 0
    return _ask("gsettings", "get", _look(), "enable-animations").strip() == "false"


def prefers_dark() -> bool:
    """Is this computer set to dark?"""
    if not LINUX:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    said = _ask("gdbus", "call", "--session", "--dest", "org.freedesktop.portal.Desktop", "--object-path", "/org/freedesktop/portal/desktop",
               "--method", "org.freedesktop.portal.Settings.ReadOne", "org.freedesktop.appearance", "color-scheme")
    if "uint32 1" in said or "uint32 2" in said:
        return "uint32 1" in said
    # No preference stated: go by the name of the desktop's theme.
    return "dark" in _ask("gsettings", "get", _look(), "gtk-theme").lower()


def screen_reader() -> bool:
    """Is the screen being read out to somebody? Then a list is better than pointing at things."""
    try:
        if WINDOWS:
            import ctypes
            on = ctypes.c_int()
            return bool(ctypes.windll.user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(on), 0) and on.value)
        if MAC:
            from AppKit import NSWorkspace
            return bool(NSWorkspace.sharedWorkspace().isVoiceOverEnabled())
        return "true" in subprocess.run(["gdbus", "call", "--session", "--timeout", "1", "--dest", "org.a11y.Bus", "--object-path", "/org/a11y/bus", "--method",
                                         "org.freedesktop.DBus.Properties.Get", "org.a11y.Status", "ScreenReaderEnabled"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.TimeoutExpired, AttributeError):
        return False


def play(path: Path) -> None:
    try:
        if WINDOWS:
            import winsound
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        else:
            subprocess.Popen(["afplay", str(path)] if MAC else ["paplay", "--client-name=LibreWispr", str(path)], start_new_session=True, **_QUIET)
    except (OSError, RuntimeError):
        pass


def microphones() -> list[dict]:
    from .microphones import found  # which needs this module first
    return found()


_RIVALS = {"Wispr Flow": re.compile(r"wispr[ _-]?flow(?: helper.*)?(?:\.exe)?$", re.I)}  # not LibreWispr itself


def _running() -> list[str]:
    """What the programs that run are called. Only their names, not what they were started with."""
    if WINDOWS:
        from .desktop.windows import _processes
        return [name for _, name in _processes().values()]
    if MAC:
        said = subprocess.run(["/bin/ps", "-axo", "comm="], capture_output=True, text=True, errors="replace", timeout=5).stdout
        return [line.strip().rpartition("/")[2] for line in said.splitlines()]
    out = []
    for folder in Path("/proc").glob("[0-9]*"):
        with suppress(OSError):  # it has ended meanwhile, or is somebody else's
            out += [(folder / "comm").read_text(errors="replace").strip(), os.readlink(folder / "exe").rpartition("/")[2]]
    return out


def rival() -> str:
    """Another program that listens to a key and types what it hears, if one is running. Two of them get in each other's way."""
    with suppress(OSError, subprocess.SubprocessError):
        names = _running()
        return next((title for title, name in _RIVALS.items() if any(map(name.match, names))), "")
    return ""


class StayAwake:
    """Stops the computer from going to sleep by itself while a long recording runs."""

    def __init__(self):
        self._proc = None
        try:
            if WINDOWS:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # CONTINUOUS | SYSTEM_REQUIRED
            elif MAC:
                self._proc = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], **_QUIET)
            else:
                self._proc = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep", "--who=LibreWispr", "--why=Recording",
                                               "tail", f"--pid={os.getpid()}", "-f", "/dev/null"], **_QUIET)
        except OSError:
            pass

    def release(self) -> None:
        if WINDOWS:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        if self._proc:
            self._proc.terminate()
            self._proc.wait()
            self._proc = None


# --- starting at login --------------------------------------------------------------------------------

def command(*args: str) -> list[str]:
    """How to start this copy of LibreWispr."""
    image, inside = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if image and inside and Path(sys.executable).resolve().is_relative_to(Path(inside).resolve()):  # a terminal that is an AppImage hands its own name on to what is started from it
        return [image, *args]
    if FROZEN:
        return [sys.executable, *args]
    exe = Path(sys.prefix) / ("Scripts/sotto.exe" if WINDOWS else "bin/sotto")
    return [str(exe), *args]


def desktop_entry(args: list[str], icon: str) -> str:
    line = " ".join(f'"{a}"' if " " in a else a for a in command(*args))
    return ("[Desktop Entry]\nType=Application\nName=LibreWispr\nComment=Talk instead of typing\n"
            f"Exec={line}\nIcon={icon}\nCategories=Utility;AudioVideo;\nStartupWMClass=sotto\nTerminal=false\n")


_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _login_file() -> Path:
    if MAC:
        return _HOME / "Library/LaunchAgents/io.github.buck3y.sotto.plist"
    return folder("CONFIG").parent / "autostart" / "sotto.desktop"


def starts_at_login() -> bool:
    if WINDOWS:
        import winreg
        for name in ("LibreWispr", "Sotto"):  # as it was called until 0.9
            with suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
                return bool(winreg.QueryValueEx(k, name)[0])
        return False
    return _login_file().exists()


def refresh_login() -> None:
    """The program was renamed or moved, as with the update from Sotto: what starts it at login has to find it again."""
    with suppress(OSError, ValueError, ImportError):
        if WINDOWS:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
                winreg.QueryValueEx(k, "Sotto")  # nothing to do if it isn't there
            return start_at_login(True)
        if not _login_file().exists():
            return
        if MAC:
            import plistlib
            program = plistlib.loads(_login_file().read_bytes())["ProgramArguments"][0]
        else:
            program = shlex.split(next(line for line in _login_file().read_text().splitlines() if line.startswith("Exec="))[5:])[0]
        if not Path(program).exists() or MAC and "/Sotto.app/" in program and FROZEN:
            start_at_login(True)


def start_at_login(on: bool) -> None:
    if WINDOWS:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            for name in ("LibreWispr", "Sotto"):
                with suppress(OSError):
                    winreg.DeleteValue(k, name)
            if on:
                winreg.SetValueEx(k, "LibreWispr", 0, winreg.REG_SZ, subprocess.list2cmdline(command("run", "--hidden")))
        return
    path = _login_file()
    if not on:
        return path.unlink(missing_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    if MAC:
        import plistlib
        path.write_bytes(plistlib.dumps({"Label": "io.github.buck3y.sotto", "RunAtLoad": True, "ProgramArguments": command("run", "--hidden")}))
    else:
        path.write_text(desktop_entry(["run", "--hidden"], "sotto"))
