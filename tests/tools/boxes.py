"""Text boxes with habits of their own, in a program of their own. usage: boxes.py KIND FILE   What is in it is always in FILE as well."""
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit

kind, file = sys.argv[1:]
a = QApplication(sys.argv[:1])
a.setApplicationName(f"box-{kind}")
line = kind in ("line", "password")
e = QLineEdit() if line else QPlainTextEdit()
read = e.text if line else e.toPlainText


def changed():
    now = read()
    if kind == "corrects" and "it's" in now:  # like an app that improves what is typed
        c = e.textCursor()
        at = c.position()
        c.setPosition(now.index("it's"))
        c.setPosition(now.index("it's") + 4, c.MoveMode.KeepAnchor)
        c.insertText("it’s")
        c.setPosition(at)
        return e.setTextCursor(c)
    if kind == "adds" and now.endswith("."):
        return QTimer.singleShot(0, lambda: e.insertPlainText(" "))
    with open(file, "w", encoding="utf-8") as f:
        f.write(now)


if kind == "password":
    e.setEchoMode(QLineEdit.EchoMode.Password)
e.textChanged.connect(changed)
e.setWindowTitle(f"A box that {kind}")
e.resize(640, 60 if line else 260)
e.show()
e.activateWindow()
a.exec()
