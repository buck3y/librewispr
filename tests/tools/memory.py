"""Asking what was said, for real on a hidden Linux display: nested.sh python memory.py MODELS_FOLDER
Real keys, a spoken question, the built-in speech model and the notes model, and the made-up half year from evals/memory. It never sees your own history."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-memory-"))
shots = Path(os.environ.get("SOTTO_SHOTS", tmp))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
os.environ.update(HOME=str(tmp), SOTTO_DEBUG="1", SOTTO_MODELS=os.path.abspath(sys.argv[1]))
sys.path[:0] = [str(here.parents[1]), str(here.parents[1] / "evals")]

import memory as life  # noqa: E402
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QCursor  # noqa: E402
from PySide6.QtQml import QQmlComponent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QPlainTextEdit  # noqa: E402
from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

(tmp / "sotto").mkdir()
life.live(tmp / "sotto/sotto.db")
(tmp / "now.pcm").write_bytes(b"")
(tmp / "sotto/config.json").write_text(json.dumps({
    "setup_done": True, "sound": "off", "cleanup": False, "stt_source": "builtin", "stt_local": "parakeet-small", "name": "Maya", "theme": "light",
    "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'now.pcm'}"}))

from sotto import app, asking  # noqa: E402

spoken = []  # what would be read aloud. Nobody wants to hear a test
asking.aloud.say = spoken.append
a = app.App(sys.argv[:1], hidden=True)
d, failures = display.Display(), []
box = QPlainTextEdit()
box.setWindowTitle("Text box")
box.resize(560, 260)
box.move(20, 20)
box.show()
box.activateWindow()


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.005)
    return until()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def shot(name):
    pump(0.3)
    subprocess.run(["import", "-window", "root", str(shots / f"memory-{name}.png")])


def ask_aloud(clip):
    """Hold the key, tap ?, ask, let go. Returns the seconds until the answer was on the screen."""
    pcm = (here.parent / f"data/{clip}.wav").read_bytes()[44:]
    (tmp / "now.pcm").write_bytes(pcm)
    key("Control_R", True)
    pump(0.35)
    key("question", True)
    pump(0.06)
    key("question", False)
    expect(pump(1, lambda: a.asking.card["stage"] == "listening"), "the card opens and listens")
    shot(f"{clip}-listening")
    pump(len(pcm) / 32000 - 0.2)
    key("Control_R", False)
    begun = time.monotonic()
    pump(20, lambda: a.asking.card["stage"] == "looking" and a.asking.card["sources"])
    print(f"     the closest passages after {time.monotonic() - begun:.1f} s, for {a.asking.card['question']!r}", flush=True)
    shot(f"{clip}-looking")
    expect(pump(150, lambda: a.asking.card["stage"] == "done"), "the answer comes")
    print(f"     the answer after {time.monotonic() - begun:.1f} s: {a.asking.card['text'] or a.asking.card['note']!r}\n     from {[s['label'] for s in a.asking.card['sources']]}. {a.asking.card['by']}", flush=True)
    shot(clip)


# Looks for an item from inside QML, and hands back only numbers and words: from here, items that a list has thrown away meanwhile would crash Python.
lens = QQmlComponent(a.qml)
lens.setData(b"""import QtQuick
QtObject {
    function look(item, name) {
        for (const c of item.children) {
            if (!c.visible) continue
            if (c.objectName === name) { const p = c.mapToItem(null, 0, 0); return JSON.stringify({ x: p.x, y: p.y, w: c.width, h: c.height, n: c.modelData ? c.modelData.n ?? 0 : 0, at: c.modelData ? c.modelData.at ?? "" : "", text: c.modelData ? c.modelData.text ?? "" : "" }) }
            const got = look(c, name); if (got) return got
        }
        return ""
    }
}""", "")
eye = lens.create()
eye.setParent(a.qt)  # or QML throws it away


def find(window, name):
    return json.loads(QMetaObject.invokeMethod(eye, "look", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", window.contentItem()), Q_ARG("QVariant", name)) or "null")


def click(window, i):
    k = window.devicePixelRatio()
    xtest.fake_input(d, X.MotionNotify, x=round((window.x() + i["x"] + i["w"] / 2) * k), y=round((window.y() + i["y"] + i["h"] / 2) * k))
    d.sync()
    pump(0.1)
    for what in (X.ButtonPress, X.ButtonRelease):
        xtest.fake_input(d, what, 1)
    d.sync()
    pump(0.2)


pump(3)
box.activateWindow()
pump(0.4)
before = len(a.store.history(limit=2000))

# --- by voice, from another app's window ------------------------------------------------------------------------
ask_aloud("ask-price")
card = a.asking.card
expect(a.asking._card.answer.found and any(w in card["text"].lower() for w in ("twelve", "12")), "it says what holds now, twelve dollars")
expect(any(m.recorded for m in a.asking._card.answer.sources), "and names a meeting where that was said")
expect(box.toPlainText() == "", "no ? and no words end up in the app in front")
expect(len(a.store.history(limit=2000)) == before, "the question isn't kept as something the user said")

# --- the link opens that moment --------------------------------------------------------------------------------------
i, source = next((i, m) for i, m in enumerate(a.asking._card.answer.sources) if m.recorded)
click(a.answer_card, find(a.answer_card, f"source{i}"))
expect(pump(5, lambda: a.window.isVisible() and a.window.property("recording") == source.ref), "a click on a source opens the recording")
pump(1)
if source.source == "parts":
    row = find(a.window, "moment")
    expect(row is not None and row["n"] == source.n and 0 < row["y"] < a.window.height() - 60, f"at that moment, in view: {row}")
else:
    expect(True, f"at its notes: {source.heading!r}")
shot("opened")
expect(a.asking.card["stage"] == "", "and the card is gone")
a.window.close()
box.activateWindow()
pump(0.5)

# --- a question that leans on the last one, and "Type it here" ----------------------------------------------------------
a.config.data["read_aloud"] = True
ask_aloud("ask-more")
expect("Okafor" in a.asking.card["text"] or "Jonas" in a.asking.card["text"], "it follows up")
expect(spoken == [a.asking.card["text"]], "and would read it aloud, now that it's switched on")
words = a.asking.card["text"]
QCursor.setPos(QPoint(5, 5))
click(a.answer_card, find(a.answer_card, "typeIt"))
expect(pump(5, lambda: box.toPlainText() == words), f"'Type it here' types it into the app in front: {box.toPlainText()!r}")

# --- one card at a time: an agent that asks meanwhile comes first, and the answer comes back ----------------------------------
a.asking._card = asking.Asked("done", "What did we decide?", a.asking.recall.talk[-1])
a.asking.changed.emit()
pump(0.3)
a.cards.news({"event": "permission", "does": "run", "text": "git push --force", "name": "api"}, lambda got: None)
pump(0.5)
expect(a.card.isVisible() and not a.answer_card.isVisible(), "an answer never covers what an agent wants")
a.cards.later()
pump(0.5)
expect(a.answer_card.isVisible() and not a.card.isVisible(), "and it's there again afterwards")
a.asking.close()

# --- on Home ----------------------------------------------------------------------------------------------------------------
a.show()
a.window.setProperty("page", 0)
pump(1)
click(a.window, find(a.window, "search"))
for c in "who has the spare key":
    QTest.keyClick(a.window, c)
pump(0.3)
shot("home-typing")
QTest.keyClick(a.window, Qt.Key.Key_Return)
expect(pump(90, lambda: a.asking.home["stage"] == "done"), "Home answers a question")
print(f"     {a.asking.home['text']!r}", flush=True)
expect("Halloran" in a.asking.home["text"], "rightly")
shot("home")
click(a.window, find(a.window, "homeSource0"))
pump(1)
row = find(a.window, "moment")
expect(row is not None and "Halloran" in row["text"] and 0 < row["y"] < a.window.height() - 40, "its link shows the dictation on its day")
shot("home-opened")

# --- in a terminal, next to the running app ------------------------------------------------------------------------------------
p = subprocess.Popen([Path(sys.executable).parent / "sotto", "ask", "--json", "What size are the winter tyres?"], stdout=subprocess.PIPE, text=True)
pump(120, lambda: p.poll() is not None)
got = json.loads(p.stdout.read() or "{}")
expect(got.get("found") and "205/55" in got["answer"], f"`librewispr ask` gets its answer from the running app: {got.get('answer')!r}")
a.store.delete_history()
expect(not a.memory.find("spare key").moments or all(m.recorded for m in a.memory.find("spare key").moments), "deleted means gone from the index")

a.sock.close()
a.qt.quit()
a.notes.shutdown()
a.engine.shutdown()
for s in (a.client.local, a.client.local_llm, a.client.local_big):
    s.stop()

# --- in a terminal, out loud, without the app or any window ------------------------------------------------------------------------
(tmp / "sotto/sotto.db").unlink()
for left in (tmp / "sotto").glob("sotto.db-*"):
    left.unlink()
life.live(tmp / "sotto/sotto.db")
(tmp / "now.pcm").write_bytes((here.parent / "data/ask-price.wav").read_bytes()[44:])
begun = time.monotonic()
p = subprocess.run([Path(sys.executable).parent / "sotto", "ask", "--voice"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=240)
print(f"     {time.monotonic() - begun:.1f} s, with loading both models and 4 s of listening:\n" + "\n".join("       " + line for line in p.stdout.splitlines()), flush=True)
expect(p.returncode == 0 and re.search("twelve|12", p.stdout) and "\n[1] " in p.stdout, "`librewispr ask --voice` listens until a pause and answers, without a window")

print(f"{len(failures)} failures" if failures else "all good")
os._exit(bool(failures))
