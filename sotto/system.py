"""Small differences between operating systems that don't involve the keyboard or windows."""
from __future__ import annotations

import gc
import getpass
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from sotto_cli.places import MAC, WINDOWS, folder

LINUX = not MAC and not WINDOWS
FROZEN = getattr(sys, "frozen", False)
_HOME = Path.home()
_QUIET = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
if WINDOWS:
    _QUIET["creationflags"] = 0x08000000  # CREATE_NO_WINDOW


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
            subprocess.Popen(["afplay", str(path)] if MAC else ["paplay", "--client-name=Sotto", str(path)], start_new_session=True, **_QUIET)
    except (OSError, RuntimeError):
        pass


def microphones() -> list[dict]:
    out = [{"value": "", "label": "System default"}]
    try:
        if LINUX:
            r = subprocess.run(["pactl", "-f", "json", "list", "sources"], capture_output=True, text=True, timeout=3)
            return out + [{"value": s["name"], "label": s.get("description") or s["name"]}
                          for s in json.loads(r.stdout) if not s["name"].endswith(".monitor")]
        import sounddevice as sd
        api = sd.default.hostapi
        return out + [{"value": d["name"], "label": d["name"]} for d in sd.query_devices()
                      if d["max_input_channels"] > 0 and d["hostapi"] == api]
    except Exception:  # no audio system at all: the default entry still makes sense
        return out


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
                self._proc = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep", "--who=Sotto", "--why=Recording",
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
    """How to start this copy of Sotto."""
    if appimage := os.environ.get("APPIMAGE"):
        return [appimage, *args]
    if FROZEN:
        return [sys.executable, *args]
    exe = Path(sys.prefix) / ("Scripts/sotto-desktop.exe" if WINDOWS else "bin/sotto-desktop")
    return [str(exe), *args]


def cli_command() -> list[str]:
    """How to start the `sotto` command that came with this app. On Windows it's a program beside it, because one with a window has no input or output."""
    if WINDOWS and FROZEN:
        return [str(Path(sys.executable).with_name("sotto-cli.exe"))]
    return command() if FROZEN else [str(Path(sys.prefix) / ("Scripts/sotto.exe" if WINDOWS else "bin/sotto"))]


def engine_command() -> list[str]:
    """How to start the engine by itself."""
    if FROZEN and Path(sys.executable).stem.lower() != "sotto-engine":
        return command("engine")
    return [sys.executable] if FROZEN else [str(Path(sys.prefix) / ("Scripts/sotto-engine.exe" if WINDOWS else "bin/sotto-engine"))]


def one_at_a_time():
    """A lock that whoever listens holds: there is one microphone, one key and one history."""
    from PySide6.QtCore import QLockFile
    return QLockFile(str(folder("CACHE") / f"lock{os.environ.get('DISPLAY', '').replace('/', '_')}"))


def menu_entry_for_permissions() -> None:
    """Wayland desktops only grant permissions to programs they can name, and they find the name in the applications menu."""
    path = folder("DATA").parent / "applications/sotto.desktop"
    if not path.exists() and not Path("/usr/share/applications/sotto.desktop").exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(desktop_entry(engine_command(), "sotto").replace("Terminal=false\n", "Terminal=false\nNoDisplay=true\n"))


def desktop_entry(start: list[str], icon: str) -> str:
    line = " ".join(f'"{a}"' if " " in a else a for a in start)
    return ("[Desktop Entry]\nType=Application\nName=Sotto\nComment=Talk instead of typing\n"
            f"Exec={line}\nIcon={icon}\nCategories=Utility;AudioVideo;\nStartupWMClass=sotto\nTerminal=false\n")


_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class Login:
    """Starting something when the user logs in: the app, or the engine by itself."""

    def __init__(self, name: str, start: list[str]):
        self.name, self.start = name, start
        self.file = _HOME / f"Library/LaunchAgents/io.github.buck3y.{name}.plist" if MAC else folder("CONFIG").parent / f"autostart/{name}.desktop"
        self.key = {"sotto": "Sotto"}.get(name, name)

    def on(self) -> bool:
        if not WINDOWS:
            return self.file.exists()
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
                return bool(winreg.QueryValueEx(k, self.key)[0])
        except OSError:
            return False

    def set(self, on: bool) -> None:
        if WINDOWS:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
                if on:
                    winreg.SetValueEx(k, self.key, 0, winreg.REG_SZ, subprocess.list2cmdline(self.start))
                else:
                    try:
                        winreg.DeleteValue(k, self.key)
                    except OSError:
                        pass
            return
        if not on:
            return self.file.unlink(missing_ok=True)
        self.file.parent.mkdir(parents=True, exist_ok=True)
        if MAC:
            import plistlib
            self.file.write_bytes(plistlib.dumps({"Label": f"io.github.buck3y.{self.name}", "RunAtLoad": True, "ProgramArguments": self.start}))
        else:
            self.file.write_text(desktop_entry(self.start, "sotto"))
