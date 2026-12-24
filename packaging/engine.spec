# The engine by itself, for the CLI: pyinstaller packaging/engine.spec, then packaging/engine.sh
import os
import sys

sys.path.insert(0, SPECPATH)
from parts import EXCLUDED, ICON, PLIST, ROOT, VERSION, parts, trim

datas, binaries, hidden = parts()
WINDOWED = ["QtQml", "QtQuick", "QtQuickControls2", "QtWidgets", "QtSvg", "QtOpenGL", "QtOpenGLWidgets"]
a = Analysis([os.path.join(ROOT, "packaging/engine.py")], pathex=[ROOT], datas=datas, binaries=binaries, hiddenimports=hidden, excludes=[*EXCLUDED, *(f"PySide6.{m}" for m in WINDOWED)])
# Without a window there is nothing to draw: no QML, no widgets, no fonts, and of Qt's plugins only those for a screen connection and for pictures (slides).
trim(a, r"Qt6?(EglF|Wayland|WlShell|Qml|Quick|Widgets|Svg|OpenGL|LabsQml|ShaderTools)|[/\\]qml[/\\]|plugins[/\\](?!platforms|imageformats|xcbglintegrations|tls)|platforms[/\\].*(wayland|eglfs|linuxfb|vnc|vkkhr|minimal)")
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="sotto-engine", console=False, icon=ICON, upx=False)
files = COLLECT(exe, a.binaries, a.datas, name="sotto-engine", upx=False)
if sys.platform == "darwin":  # an app, or macOS wouldn't let it have the microphone
    app = BUNDLE(files, name="sotto-engine.app", icon=ICON, bundle_identifier="io.github.buck3y.sotto-engine", version=VERSION, info_plist=PLIST)
