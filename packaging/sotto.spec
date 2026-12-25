# PyInstaller recipe for every platform: pyinstaller packaging/sotto.spec
import os
import re
import sys
from importlib.util import find_spec

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

root = os.path.dirname(SPECPATH)
version = re.search(r'"(.+)"', open(os.path.join(root, "sotto/__init__.py")).read())[1]
icon = os.path.join(root, "build/icon.png")
datas, binaries, hidden = collect_all("sherpa_onnx")
datas += [(os.path.join(root, "sotto/ui"), "sotto/ui"), (os.path.join(root, "sotto/data"), "sotto/data"), (os.path.join(root, "sotto/connect/files"), "sotto/connect/files"), (os.path.join(root, "LICENSE"), ".")]
if find_spec("onnxruntime"):
    binaries += collect_dynamic_libs("onnxruntime")
    hidden += ["onnxruntime"]
hidden += ["PySide6.QtSvg", "sotto.cohere", "sotto.speakers"] + (["sotto.desktop.macos", "sotto.playing.macos", "Quartz", "ApplicationServices", "AppKit", "ScreenCaptureKit"] if sys.platform == "darwin"
                               else ["sotto.desktop.windows", "sotto.playing.windows"] if sys.platform == "win32" else ["sotto.desktop.x11", "sotto.desktop.wayland", "sotto.desktop.portal", "sotto.desktop.evdev", "sotto.desktop.xcb", "sotto.playing.linux"])

a = Analysis([os.path.join(root, "packaging/entry.py")], pathex=[root], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "pytest", "PIL", "IPython", "matplotlib", "setuptools", "pkg_resources", "_distutils_hack"])
# Parts of Qt that LibreWispr never loads. Together they are a third of the download.
unused = re.compile(r"Qt6?(WebEngine|3D|Charts|DataVisualization|Graphs|Pdf|Designer|Quick3D|Multimedia|Location|Sensors|VirtualKeyboard|Test|Help)"
                    r"|qml[/\\]Qt(Quick[/\\](VirtualKeyboard|Scene3D|Pdf|Timeline|Particles|Scene2D)|WebEngine|3D|Test)|[/\\]translations[/\\]", re.I)
a.binaries = [b for b in a.binaries if not unused.search(b[0])]
a.datas = [d for d in a.datas if not unused.search(d[0])]
if sys.platform == "linux":
    # Every Linux desktop has these, and the graphics drivers need the system's own copies: an older C++ runtime or GLib from
    # the build machine stops the app from starting on newer systems. The GTK theme plugin goes too, as it drags in all of GTK.
    system = re.compile(r"(^|/)(libqgtk3\.so|lib(stdc\+\+|gcc_s|glib-2|gobject-2|gio-2|gmodule-2|gthread-2|gtk-3|gdk-3|gdk_pixbuf|atk|atspi|cairo|pango|pixman|harfbuzz|graphite2"
                        r"|datrie|thai|fribidi|epoxy|png16|jpeg|brotli|X11|Xau|Xdmcp|Xext|Xi|Xrender|Xrandr|Xcursor|Xcomposite|Xdamage|Xfixes|Xinerama"
                        r"|xcb(?!-(cursor|icccm|image|keysyms|render-util|util)\b)|drm|gbm|fontconfig|freetype|expat|z|bsd|md|ffi|pcre|pcre2-8|dbus-1|systemd|selinux|mount|blkid|uuid|cap"
                        r"|gcrypt|gpg-error|lz4|lzma|zstd|ncursesw|mvec)[-.0-9a-z]*\.so[.0-9]*)$")
    a.binaries = [b for b in a.binaries if not system.search(b[0]) or re.search(r"-[0-9a-f]{8}\.so", b[0])]  # wheels' private copies have a hash
pyz = PYZ(a.pure)


def about(name):
    """What Windows shows under Properties > Details. Whoever signs the files also goes by the name and the version in there."""
    if sys.platform != "win32":
        return {}
    from PyInstaller.utils.win32.versioninfo import FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo
    four = tuple(([int(n) for n in re.findall(r"\d+", version)] + [0] * 4)[:4])
    texts = {"CompanyName": "LibreWispr contributors", "FileDescription": "LibreWispr", "FileVersion": version, "InternalName": name, "LegalCopyright": "GPL-3.0-or-later",
             "OriginalFilename": f"{name}.exe", "ProductName": "LibreWispr", "ProductVersion": version}
    return {"version": VSVersionInfo(ffi=FixedFileInfo(filevers=four, prodvers=four), kids=[
        StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in texts.items()])]), VarFileInfo([VarStruct("Translation", [0x0409, 1200])])])}


main = "LibreWispr" if sys.platform != "linux" else "sotto"
exe = EXE(pyz, a.scripts, exclude_binaries=True, name=main, console=False, icon=icon, upx=False, **about(main))
# A windowed program on Windows has no input or output, which `librewispr listen` and coding agents need. Same program, with a console.
extra = [EXE(pyz, a.scripts, exclude_binaries=True, name="sotto-cli", console=True, icon=icon, upx=False, **about("sotto-cli"))] if sys.platform == "win32" else []
files = COLLECT(exe, *extra, a.binaries, a.datas, name="sotto", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(files, name="LibreWispr.app", icon=icon, bundle_identifier="io.github.buck3y.sotto", version=version, info_plist={
        "LSMinimumSystemVersion": "14.0",  # what Qt 6.12 and ONNX Runtime are built for
        "LSUIElement": True,  # lives in the menu bar
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "LibreWispr turns what you say into text.",
        "NSHumanReadableCopyright": "GPL-3.0-or-later"})
