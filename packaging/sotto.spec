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
datas += [(os.path.join(root, "sotto/ui"), "sotto/ui"), (os.path.join(root, "sotto/data"), "sotto/data"), (os.path.join(root, "LICENSE"), ".")]
if find_spec("onnxruntime"):
    binaries += collect_dynamic_libs("onnxruntime")
    hidden += ["onnxruntime"]
hidden += ["PySide6.QtSvg", "sotto.cohere"] + (["sotto.desktop.macos", "Quartz", "ApplicationServices", "AppKit"] if sys.platform == "darwin"
                               else ["sotto.desktop.windows"] if sys.platform == "win32" else ["sotto.desktop.x11"])

a = Analysis([os.path.join(root, "packaging/entry.py")], pathex=[root], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "pytest", "PIL", "IPython", "matplotlib"])
# Parts of Qt that Sotto never loads. Together they are a third of the download.
unused = re.compile(r"Qt6?(WebEngine|3D|Charts|DataVisualization|Graphs|Pdf|Designer|Quick3D|Multimedia|Location|Sensors|VirtualKeyboard|Test|Help)"
                    r"|qml[/\\]Qt(Quick[/\\](VirtualKeyboard|Scene3D|Pdf|Timeline|Particles|Scene2D)|WebEngine|3D|Test)|[/\\]translations[/\\]", re.I)
a.binaries = [b for b in a.binaries if not unused.search(b[0])]
a.datas = [d for d in a.datas if not unused.search(d[0])]
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Sotto" if sys.platform != "linux" else "sotto", console=False, icon=icon, upx=False)
files = COLLECT(exe, a.binaries, a.datas, name="sotto", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(files, name="Sotto.app", icon=icon, bundle_identifier="io.github.buck3y.sotto", version=version, info_plist={
        "LSUIElement": True,  # lives in the menu bar
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "Sotto turns what you say into text.",
        "NSHumanReadableCopyright": "GPL-3.0-or-later"})
