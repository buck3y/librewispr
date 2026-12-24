"""What the two PyInstaller recipes share: sotto.spec is the app, engine.spec the engine by itself."""
import os
import re
import sys
from importlib.util import find_spec

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = re.search(r'"(.+)"', open(os.path.join(ROOT, "sotto/__init__.py")).read())[1]
ICON = os.path.join(ROOT, "build/icon.png")
EXCLUDED = ["tkinter", "pytest", "PIL", "IPython", "matplotlib", "setuptools", "pkg_resources", "_distutils_hack"]
PLIST = {
    "LSMinimumSystemVersion": "14.0",  # what Qt 6.12 and ONNX Runtime are built for
    "LSUIElement": True,  # lives in the menu bar, or nowhere at all
    "NSHighResolutionCapable": True,
    "NSMicrophoneUsageDescription": "Sotto turns what you say into text.",
    "NSHumanReadableCopyright": "GPL-3.0-or-later"}


def parts() -> tuple[list, list, list]:
    """(files, libraries, modules) that the analysis doesn't find by itself."""
    datas, binaries, hidden = collect_all("sherpa_onnx")
    datas += [(os.path.join(ROOT, "sotto/data"), "sotto/data"), (os.path.join(ROOT, "LICENSE"), "."), *collect_data_files("sotto_cli")]
    hidden += collect_submodules("sotto_cli")  # its commands are loaded by name
    if find_spec("onnxruntime"):
        binaries += collect_dynamic_libs("onnxruntime")
        hidden += ["onnxruntime"]
    hidden += ["sotto.cohere", "sotto.speakers"] + (["sotto.desktop.macos", "sotto.playing.macos", "Quartz", "ApplicationServices", "AppKit", "ScreenCaptureKit"] if sys.platform == "darwin"
                                  else ["sotto.desktop.windows", "sotto.playing.windows"] if sys.platform == "win32" else ["sotto.desktop.x11", "sotto.desktop.wayland", "sotto.desktop.portal", "sotto.desktop.evdev", "sotto.desktop.xcb", "sotto.playing.linux"])
    return datas, binaries, hidden


# Parts of Qt that Sotto never loads. Together they are a third of the download.
_UNUSED = re.compile(r"Qt6?(WebEngine|3D|Charts|DataVisualization|Graphs|Pdf|Designer|Quick3D|Multimedia|Location|Sensors|VirtualKeyboard|Test|Help)"
                    r"|qml[/\\]Qt(Quick[/\\](VirtualKeyboard|Scene3D|Pdf|Timeline|Particles|Scene2D)|WebEngine|3D|Test)|[/\\]translations[/\\]", re.I)
# Every Linux desktop has these, and the graphics drivers need the system's own copies: an older C++ runtime or GLib from
# the build machine stops the app from starting on newer systems. The GTK theme plugin goes too, as it drags in all of GTK.
_SYSTEM = re.compile(r"(^|/)(libqgtk3\.so|lib(stdc\+\+|gcc_s|glib-2|gobject-2|gio-2|gmodule-2|gthread-2|gtk-3|gdk-3|gdk_pixbuf|atk|atspi|cairo|pango|pixman|harfbuzz|graphite2"
                    r"|datrie|thai|fribidi|epoxy|png16|jpeg|brotli|X11|Xau|Xdmcp|Xext|Xi|Xrender|Xrandr|Xcursor|Xcomposite|Xdamage|Xfixes|Xinerama"
                    r"|xcb(?!-(cursor|icccm|image|keysyms|render-util|util)\b)|drm|gbm|fontconfig|freetype|expat|z|bsd|md|ffi|pcre|pcre2-8|dbus-1|systemd|selinux|mount|blkid|uuid|cap"
                    r"|gcrypt|gpg-error|lz4|lzma|zstd|ncursesw|mvec)[-.0-9a-z]*\.so[.0-9]*)$")


def trim(a, more: str = "(?!)") -> None:
    """Take out what isn't needed. `more` is a pattern for what else that is."""
    rx = re.compile(more, re.I)
    a.binaries = [b for b in a.binaries if not _UNUSED.search(b[0]) and not rx.search(b[0])]
    a.datas = [d for d in a.datas if not _UNUSED.search(d[0]) and not rx.search(d[0])]
    if sys.platform == "linux":
        a.binaries = [b for b in a.binaries if not _SYSTEM.search(b[0]) or re.search(r"-[0-9a-f]{8}\.so", b[0])]  # wheels' private copies have a hash
