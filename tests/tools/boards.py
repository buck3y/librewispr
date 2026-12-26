"""Copying and reading back with programs of the system itself, so that it isn't Qt talking to Qt."""
import subprocess
import sys
import threading

from PySide6.QtGui import QImage

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
pump = None  # the test's own: what is on the clipboard may be ours to hand over, so the app has to go on meanwhile


def run(*command, **more):
    got = []
    t = threading.Thread(target=lambda: got.append(subprocess.run(command, capture_output=True, timeout=40, **more)))
    t.start()
    pump(40, lambda: not t.is_alive())
    if got and got[0].returncode:
        print("     ", command[0], got[0].stderr[-300:])
    return got[0].stdout if got else b""


def powershell(script):
    return run("powershell", "-NoProfile", "-STA", "-Command", "Add-Type -AssemblyName System.Windows.Forms, System.Drawing; " + script)


def copy_picture(f):
    if WINDOWS:
        powershell(f"[Windows.Forms.Clipboard]::SetImage([Drawing.Image]::FromFile('{f}'))")
    elif MAC:
        run("osascript", "-e", f'set the clipboard to (read (POSIX file "{f}") as «class PNGf»)')
    else:
        subprocess.run(["xclip", "-selection", "clipboard", "-t", "image/png", "-i", str(f)], check=True)


def read_picture(f):
    if WINDOWS:
        powershell(f"$i = [Windows.Forms.Clipboard]::GetImage(); if ($i) {{ $i.Save('{f}', [Drawing.Imaging.ImageFormat]::Png) }}")
    elif MAC:
        run("osascript", "-e", "set d to the clipboard as «class PNGf»", "-e", f'set f to open for access POSIX file "{f}" with write permission', "-e", "write d to f", "-e", "close access f")
    else:
        f.write_bytes(run("xclip", "-selection", "clipboard", "-t", "image/png", "-o"))
    return QImage(str(f))


def copy_files(f):
    if WINDOWS:
        powershell(f"$l = New-Object Collections.Specialized.StringCollection; [void]$l.Add('{f}'); [Windows.Forms.Clipboard]::SetFileDropList($l)")
    elif MAC:
        # Not with "set the clipboard to POSIX file" alone: in 49 of 360 tries that emptied the clipboard and put nothing there, on Macs where LibreWispr has never been. The
        # program ends before macOS has fetched the file from it. One that stays for half a second did it right 720 times.
        for _ in range(5):
            javascript(f"board.clearContents; board.writeObjects($([$.NSURL.fileURLWithPath('{f}')])); delay(0.5)")
            if "public.file-url" in every_form():
                break
            print("      macOS copied nothing. Once more")
    else:
        subprocess.run(["xclip", "-selection", "clipboard", "-t", "text/uri-list", "-i"], input=f.as_uri().encode(), check=True)


def read_files():
    if WINDOWS:
        return powershell("[Windows.Forms.Clipboard]::GetFileDropList()").decode(errors="replace")
    if MAC:
        return run("osascript", "-e", "POSIX path of (the clipboard as «class furl»)").decode(errors="replace")
    return run("xclip", "-selection", "clipboard", "-t", "text/uri-list", "-o").decode(errors="replace")


def forms():
    """In which of the usual forms other programs are offered what is there."""
    if WINDOWS:
        said = powershell("[Windows.Forms.Clipboard]::GetDataObject().GetFormats($false)").decode(errors="replace").split("\n")
        same = {"Bitmap": "picture", "DeviceIndependentBitmap": "picture", "Format17": "picture"}  # Windows makes each of these from the others
        return {same.get(f, f) for f in map(str.strip, said) if f in (*same, "PNG", "FileDrop", "UnicodeText")}
    if MAC:
        said = run("osascript", "-e", "clipboard info").decode(errors="replace")
        return {f for f in ("«class PNGf»", "TIFF picture", "«class furl»", "Unicode text") if f in said}
    return {f for f in run("xclip", "-selection", "clipboard", "-t", "TARGETS", "-o").decode().split() if "/" in f and not f.startswith("application/x-")}


def javascript(script):
    """macOS only: AppKit from a program of its own."""
    return run("osascript", "-l", "JavaScript", "-e", "ObjC.import('AppKit'); const board = $.NSPasteboard.generalPasteboard; " + script).decode(errors="replace").strip()


def every_form():
    """macOS only: all that is there, by the names that macOS has for it."""
    return set(javascript("ObjC.deepUnwrap(board.types).join('\\n')").split("\n"))


def copy_password(words):
    """macOS only: with the mark that password managers put on it."""
    javascript(f"board.clearContents; board.setStringForType('{words}', 'public.utf8-plain-text'); board.setStringForType('', 'org.nspasteboard.ConcealedType')")
