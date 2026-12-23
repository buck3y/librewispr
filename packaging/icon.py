"""Draws build/icon.png, which PyInstaller turns into whatever each system wants."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QGuiApplication  # noqa: E402

from sotto.app import draw_icon  # noqa: E402

app = QGuiApplication([])
Path("build").mkdir(exist_ok=True)
draw_icon(1024).save("build/icon.png")
draw_icon(256).save("build/icon-256.png")
