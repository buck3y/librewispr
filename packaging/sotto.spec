# PyInstaller recipe for every platform: pyinstaller packaging/sotto.spec
import os
import sys

sys.path.insert(0, SPECPATH)
from parts import EXCLUDED, ICON, PLIST, ROOT, VERSION, parts, trim

datas, binaries, hidden = parts()
datas.append((os.path.join(ROOT, "sotto/ui"), "sotto/ui"))
a = Analysis([os.path.join(ROOT, "packaging/entry.py")], pathex=[ROOT], datas=datas, binaries=binaries, hiddenimports=[*hidden, "PySide6.QtSvg"], excludes=EXCLUDED)
trim(a)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Sotto" if sys.platform != "linux" else "sotto", console=False, icon=ICON, upx=False)
# A windowed program on Windows has no input or output, which the `sotto` command and coding agents need. Same program, with a console.
extra = [EXE(pyz, a.scripts, exclude_binaries=True, name="sotto-cli", console=True, icon=ICON, upx=False)] if sys.platform == "win32" else []
files = COLLECT(exe, *extra, a.binaries, a.datas, name="sotto", upx=False)
if sys.platform == "darwin":
    app = BUNDLE(files, name="Sotto.app", icon=ICON, bundle_identifier="io.github.buck3y.sotto", version=VERSION, info_plist=PLIST)
