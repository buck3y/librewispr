"""The whole app on this operating system: a real key press, a recorded sentence, a real paste.
Runs on CI for macOS, Windows and Linux. Takes over the keyboard for about 20 seconds.

usage: platform_e2e.py [model folder]   with a folder, speech recognition is the real built-in model
SOTTO_TEST_KEY: another dictation key than the usual one: Caps_Lock or Control_Super (not on macOS), F13 (only on Windows), or Fn (only on macOS)"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-platform-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
os.environ["SOTTO_DEBUG"] = "1"
if len(sys.argv) > 1:
    os.environ["SOTTO_MODELS"] = sys.argv[1]
sys.path.insert(0, str(here.parents[1]))

KEY = os.environ.get("SOTTO_TEST_KEY", "")
SAID = "um can you send me the report by friday no wait thursday end of day"
CLEAN = "Can you send me the report by Thursday end of day?"


class Server(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, kind="application/json"):
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(b'{"data": []}')

    def do_POST(self):
        asked = self.rfile.read(int(self.headers["content-length"]))
        if self.path.endswith("transcriptions"):
            return self._send(json.dumps({"text": SAID}).encode())
        said = json.loads(asked)["messages"][-1]["content"]
        reply = CLEAN
        if "<instruction>" in said:  # editing by voice: answer with proof of what arrived
            reply = "EDITED " + said.split("<selected_text>\n")[1].split("\n</selected_text>")[0].upper() if "<selected_text>" in said else "WRITTEN"
        self._send(b"data: " + json.dumps({"choices": [{"delta": {"content": reply}}]}).encode() + b"\n\ndata: [DONE]\n\n", "text/event-stream")


srv = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}/v1"

pcm = tmp / "speech.pcm"
pcm.write_bytes((here.parent / "data/speech.wav").read_bytes()[44:])
mic = f"{sys.executable} {here / 'fake_mic.py'} {pcm}"
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({
    **({"hotkey": KEY} if KEY else {}),
    "setup_done": True, "sound": "off", "mic_command": mic, "stt_source": "builtin" if len(sys.argv) > 1 else "server", "stt_local": os.environ.get("SOTTO_TEST_MODEL", "parakeet-small"),
    "capture_known": ["lecture", "meeting"], "capture_folder": str(tmp / "notes"), "stt_url": url, "stt_model": "x", "llm_source": "server", "llm_url": url, "llm_model": "x"}))

from PySide6.QtGui import QGuiApplication, QTextCursor  # noqa: E402
from PySide6.QtWidgets import QPlainTextEdit  # noqa: E402

from sotto import app, desktop  # noqa: E402

if sys.platform == "win32":
    from sotto.desktop import windows as W
    CODES = {"hot": 0xA3, "space": 0x20, "escape": 0x1B, "shift": 0xA0, "reply": 0xA4, "enter": 0x0D, "two": 0x32, "z": 0x5A, "n": 0x4E, "j": 0x4A, "tab": 0x09, "ask": W.user32.VkKeyScanW(ord("?")) & 0xFF}
    LAST = ("reply", "shift", "z")
    HOT = {"Caps_Lock": [0x14], "Control_Super": [0xA2, 0x5B], "F13": [0x7C]}.get(KEY, [CODES["hot"]])

    def key(name, down):
        W.send_keys([(k, down) for k in (HOT if name == "hot" else [CODES[name]])], tag=0)

    def capitals():
        return bool(W.user32.GetKeyState(0x14) & 1)
elif sys.platform == "darwin":
    import Quartz as Q
    CODES = {"hot": 61, "space": 49, "escape": 53, "shift": 56, "reply": 55, "enter": 36, "two": 19, "control": 59, "v": 9, "n": 45, "j": 38, "tab": 48, "ask": 44}
    LAST = ("control", "reply", "v")
    FLAGS = {"hot": Q.kCGEventFlagMaskAlternate | 0x40, "shift": Q.kCGEventFlagMaskShift | 0x2, "reply": Q.kCGEventFlagMaskCommand | 0x8, "control": Q.kCGEventFlagMaskControl | 0x1}
    if KEY == "Fn":
        CODES["hot"], FLAGS["hot"] = 63, Q.kCGEventFlagMaskSecondaryFn
    held = set()

    def key(name, down):
        e = Q.CGEventCreateKeyboardEvent(None, CODES[name], down)
        if name in FLAGS:
            (held.add if down else held.discard)(name)
            Q.CGEventSetType(e, Q.kCGEventFlagsChanged)
        Q.CGEventSetFlags(e, sum(FLAGS[h] for h in held))
        Q.CGEventPost(Q.kCGHIDEventTap, e)
else:
    from Xlib import XK, X, display
    from Xlib.ext import xtest
    _d = display.Display()
    CODES = {"hot": "Control_R", "space": "space", "escape": "Escape", "shift": "Shift_L", "reply": "Alt_L", "enter": "Return", "two": "2", "z": "z", "n": "n", "j": "j", "tab": "Tab", "ask": "question"}
    LAST = ("reply", "shift", "z")
    HOT = {"Caps_Lock": ["Caps_Lock"], "Control_Super": ["Control_L", "Super_L"]}.get(KEY, [CODES["hot"]])

    def key(name, down):
        for k in HOT if name == "hot" else [CODES[name]]:
            xtest.fake_input(_d, X.KeyPress if down else X.KeyRelease, _d.keysym_to_keycode(XK.string_to_keysym(k)))
        _d.sync()

    def capitals():
        return bool(_d.screen().root.query_pointer().mask & X.LockMask)

if KEY == "Fn":
    from sotto.desktop import macos
    globe_before = macos.globe()
    macos.globe(2)  # it opens the emoji window, as on a new Mac
print("permission:", desktop.permission() or "none needed", flush=True)
a = app.App(sys.argv[:1], hidden=True)
box = QPlainTextEdit()
box.setWindowTitle("Text box")
box.resize(640, 320)
box.show()
box.raise_()
box.activateWindow()
failures = []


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


def tap(name):
    key(name, True)
    pump(0.06)
    key(name, False)


pump(2.5)
expect(a.pill.isVisible(), "the pill is on screen")
print("focused:", {k: v for k, v in (a.engine.desktop.focused() or {}).items()}, flush=True)
QGuiApplication.clipboard().setText("ORIGINAL")
pump(0.3)

key("hot", True)
expect(pump(2, lambda: a.engine.state == "recording"), "holding the key starts recording")
pump(5.4)
key("hot", False)
begun = time.monotonic()
expect(pump(10, lambda: "report" in box.toPlainText()), "the text is pasted into the focused app")
print(f"     {round((time.monotonic() - begun) * 1000)} ms after letting go: {box.toPlainText()!r}", flush=True)
expect(box.toPlainText() == CLEAN, "and it is the cleaned-up text")
if h := a.store.history():
    print(f"     heard: {h[0]['raw']!r}", flush=True)
    expect("report by" in h[0]["raw"].lower(), "speech was recognised")
expect(pump(9, lambda: QGuiApplication.clipboard().text() == "ORIGINAL"), "the clipboard is put back")


def last():
    """The shortcut for the last dictation, pressed and let go by hand."""
    for k in LAST:
        key(k, True)
        pump(0.05)
    pump(0.8)  # long enough for the keyboard to repeat it
    for k in reversed(LAST):
        key(k, False)
        pump(0.05)


last()
expect(pump(3, lambda: box.toPlainText().count(CLEAN) == 2), f"{a.engine.lastLabel} pastes it again: {box.toPlainText()!r}")
pump(0.5)
expect(box.toPlainText().replace(CLEAN, "").strip() == "" and a.engine.recorder is None and box.isActiveWindow(), "and does nothing else")
a.hub.copy("COPIED")  # in LibreWispr's own window, before the clipboard has been put back
pump(2.5)
expect(QGuiApplication.clipboard().text() == "COPIED", f"what is copied soon after a paste stays on the clipboard: {QGuiApplication.clipboard().text()!r}")
QGuiApplication.clipboard().setText("ORIGINAL")
box.setPlainText("")
sound = tmp / "failed.wav"
sound.write_bytes((here.parent / "data/speech.wav").read_bytes())
failed = a.store.add_failed("", 5.5, "The server didn't answer", str(sound))
last()
expect(pump(15, lambda: "report" in box.toPlainText()), f"when the last dictation failed, the same keys try it again and paste it: {box.toPlainText()!r}")
expect(not a.store.entry(failed)["failed"] and not sound.exists(), "and it's in the history like any other")
pump(9, lambda: QGuiApplication.clipboard().text() == "ORIGINAL")
box.setPlainText(CLEAN)
box.moveCursor(QTextCursor.MoveOperation.End)

tap("hot")
pump(0.12)
tap("hot")
expect(pump(1, lambda: a.engine.free), "double-tap goes hands-free")
pump(1.3)
tap("escape")
expect(pump(1, lambda: a.engine.state == "notice"), "Escape cancels")
a.engine._dismiss()
a.engine.last = None

before = box.toPlainText()
key("hot", True)
pump(0.1)
tap("space")
key("hot", False)
expect(pump(1.5, lambda: a.notes.active), "the key plus Space starts a long recording")
expect(box.toPlainText() == before, "and the space isn't typed")
pump(5.6)
key("hot", True)
pump(0.1)
tap("space")
key("hot", False)
expect(pump(2, lambda: not a.notes.active), "the same again stops it")
expect(pump(10, lambda: a.notes.waiting == 0 and a.store.notes()[0]["parts"] > 0), "and its text is saved")
expect(pump(5, lambda: len(box.toPlainText()) > len(before) + 15), f"and typed where it was started: {box.toPlainText()[len(before):]!r}")


# one other window's picture, for slides
import subprocess  # noqa: E402

from sotto import slides  # noqa: E402

show = subprocess.Popen([sys.executable, here / "slideshow.py", "60"])
pump(4)
found = a.engine.desktop.windows() if hasattr(a.engine.desktop, "windows") else []
print("     windows:", [(w["app"], w["title"]) for w in found], flush=True)
other = next((w for w in found if "Zoom" in w["title"]), None) or next((w for w in found if "python" in w["app"].lower() and w["title"] != "Text box"), None)
picture = other and a.engine.desktop.picture(other["id"])
if picture is None and sys.platform == "darwin":
    print("     macOS doesn't let this test see other windows (Screen Recording permission)", flush=True)
else:
    expect(picture is not None and picture.width() > 500 and slides.small(picture).std() > 6, f"another window's picture can be taken: {picture and (picture.width(), picture.height(), round(float(slides.small(picture).std())))}")
    if picture and os.environ.get("SOTTO_SHOTS"):
        Path(os.environ["SOTTO_SHOTS"]).mkdir(exist_ok=True)
        picture.save(os.environ["SOTTO_SHOTS"] + "/other-window.png")

# capture: the outline, in the right place, on every system
import numpy as np  # noqa: E402
from PySide6.QtCore import QRect  # noqa: E402

from sotto import outline, playing, shared  # noqa: E402

shots = Path(os.environ.get("SOTTO_SHOTS", tmp))
shots.mkdir(exist_ok=True)


def screen(name):
    if sys.platform == "darwin":
        subprocess.run(["screencapture", "-x", str(shots / f"{name}.png")])
    else:
        QGuiApplication.primaryScreen().grabWindow(0).save(str(shots / f"{name}.png"))


def framed(window):
    """Is the outline just around this window?"""
    place = a.engine.desktop.place(window)
    where, room = outline.on_screen(place["rect"]) if place else (QRect(), QRect())
    sides = a.capture.outline.windows[:4]
    union = QRect()
    for w in sides:
        union |= w.geometry()
    want = where.adjusted(-3, -3, 3, 3) & room
    print(f"     window {place}, outline {union.getRect()}, expected {want.getRect()}", flush=True)
    return len(sides) == 4 and all(w.isVisible() for w in sides) and union == want


print("     sound:", playing.available(), "| permission:", playing.permission() or "none needed", "| front:", a.engine.desktop.front(), flush=True)
box.raise_()
box.activateWindow()
pump(0.5)
before = box.toPlainText()
key("hot", True)
pump(0.15)
tap("n")
pump(0.05)
key("hot", False)
expect(pump(4, lambda: a.capture.running), "the key plus N takes notes of the window in front")
if a.capture.running:
    pump(0.8)
    front = a.notes.window.get("id", 0)
    expect(framed(front), "with an outline around it")
    screen(f"{sys.platform}-outline")
    expect(box.toPlainText() == before, "and the N isn't typed")
    box.move(box.x() + 60, box.y() + 40)
    expect(pump(2, lambda: framed(front)), "the outline follows the window")
    tap("escape")
    expect(pump(3, lambda: not a.capture.running and not a.capture.outline.visible), "Escape throws it away, outline and all")
    expect(not list((tmp / "notes").glob("*.md")), "without a file left behind")
if other:
    begun = time.perf_counter()
    for _ in range(200):
        a.engine.desktop.place(other["id"])
    one = (time.perf_counter() - begun) / 200
    print(f"     looking where a window is takes {one * 1e6:.0f} µs, {1000 / a.engine.desktop.glance:.0f} times a second at rest: {one * 1000 / a.engine.desktop.glance * 100:.2f} % of one processor", flush=True)
    a.capture.begin(other["id"])
    pump(1)
    expect(a.capture.running and framed(other["id"]), "another app's window has its outline too")
    seen = a.engine.desktop.picture(other["id"])
    if seen is not None:
        p = shared.pixels(seen, 1)
        edge = np.concatenate([x.reshape(-1, 3) for x in (p[:26], p[-4:], p[:, :4], p[:, -4:])])  # where the frame and its label would be
        gold = int((np.abs(edge - np.array([0x3B, 0xB9, 0xF2])).sum(1) < 40).sum())
        expect(gold < 50, f"which isn't in the picture of the window: {gold}")  # macOS puts a small purple sign of its own in the title bar
    screen(f"{sys.platform}-capture")
    a.notes.stop()
    expect(not a.capture.outline.visible, "and it's gone at the end")
pump(1)
key("hot", True)
pump(0.1)
key("shift", True)
pump(0.1)
tap("n")
key("shift", False)
key("hot", False)
expect(pump(4, lambda: a.capture.picker.is_open), "with Shift, pick mode opens")
pump(0.5)
tap("tab")
pump(0.4)
screen(f"{sys.platform}-pick")
expect(bool(a.capture.picker.hot), f"Tab goes to a window: {a.capture.picker.words!r}")
tap("escape")
expect(pump(3, lambda: not a.capture.picker.is_open), "Escape leaves it")
pump(0.5)
show.kill()
box.raise_()
box.activateWindow()
pump(0.8)


# putting the last text right
box.setPlainText("Hello. ")
box.moveCursor(QTextCursor.MoveOperation.End)
box.setFocus()
pump(0.5)
session = a.engine._new_session(a.engine.desktop.focused())
a.engine.pending.append(session)
a.engine._done.emit(session, {"raw": "ask kowalsky about it", "text": "Ask Kowalsky about it.", "polished": False, "plain": "", "enter": False})
expect(pump(4, lambda: "Kowalsky" in box.toPlainText()), "a text with a wrong name in it")
pump(1)
key("hot", True)
pump(0.15)
tap("j")
pump(0.05)
key("hot", False)
expect(pump(4, lambda: a.fix.active), "the key plus J opens a card with it, which has the keyboard")
expect("j" not in box.toPlainText().lower() and a.right and a.right.findChild(object, "edit").property("text") == "Ask Kowalsky about it.", "and the J isn't typed")
if a.right:
    screen(f"{sys.platform}-fix")
    tap("tab")
    pump(0.2)
    a.right.findChild(object, "edit").setProperty("text", "Ask Kowalski about it.")
    tap("enter")
    expect(pump(3, lambda: not a.fix.isOpen), "Enter closes it")
    pump(1.5)
    if sys.platform == "linux":
        expect(box.toPlainText() == "Hello. Ask Kowalski about it.", f"the text is right where it was typed: {box.toPlainText()!r}")
    else:
        expect(box.toPlainText() == "Hello. Ask Kowalsky about it." and QGuiApplication.clipboard().text() == "Ask Kowalski about it.", f"the right version is on the clipboard, and the text is left alone: {box.toPlainText()!r}, {a.engine._notice!r}, {a.engine._detail!r}")
    expect("Kowalski" in [w["word"] for w in a.store.words()] and a.store.history()[0]["text"] == "Ask Kowalski about it.", "and it's learned")
    # The keyboard has to go back to another program, and there it matters.
    mirror = tmp / "other.txt"
    program = subprocess.Popen([sys.executable, here / "boxes.py", "plain", mirror])
    pump(5)
    front = lambda: (a.engine.desktop.focused() or {}).get("window")  # noqa: E731
    ours = os.getpid() if sys.platform == "darwin" else int(box.winId())
    if sys.platform == "win32":  # a program that was started by another doesn't come to the front by itself
        found = next((w["id"] for w in a.engine.desktop.windows() if w["title"] == "A box that plain"), 0)
        a.engine.desktop.to_front(found) if found else None
        pump(1)
    there = front()
    if there and there != ours:
        a.fix.open()
        expect(pump(4, lambda: a.fix.active), "the card opens over another program, and has the keyboard")
        tap("escape")
        expect(pump(3, lambda: not a.fix.isOpen) and pump(3, lambda: front() == there), "Escape closes it, and that program has the keyboard again")
    else:
        print("     another program didn't come to the front here", flush=True)
    program.kill()
    box.raise_()
    box.activateWindow()
    pump(1)


def edit(select, first, second):
    """Hold two keys, in either order, and speak an instruction."""
    box.setPlainText("keep this. change this")
    cursor = box.textCursor()
    if select:
        cursor.setPosition(11)
        cursor.setPosition(22, cursor.MoveMode.KeepAnchor)
    else:
        cursor.movePosition(cursor.MoveOperation.End)
    box.setTextCursor(cursor)
    box.activateWindow()
    box.setFocus()
    pump(0.5)
    QGuiApplication.clipboard().setText("ORIGINAL")
    pump(0.3)
    key(first, True)
    pump(0.1)
    key(second, True)
    editing = pump(1, lambda: a.engine.state == "recording" and a.engine.editing)
    pump(1.6)
    key(second, False)
    key(first, False)
    return editing


for order in (*([("shift", "hot")] if KEY != "Caps_Lock" else []), ("hot", "shift")):  # Shift first, then Caps Lock, is for capitals
    expect(edit(True, *order), f"{order[0]} then {order[1]} starts editing by voice")
    expect(pump(10, lambda: "EDITED" in box.toPlainText()), "the edit is pasted")
    expect(box.toPlainText() == "keep this. EDITED CHANGE THIS", f"only the selection changed: {box.toPlainText()!r}")
    expect(pump(9, lambda: QGuiApplication.clipboard().text() == "ORIGINAL"), "the clipboard is put back")
edit(False, *order)
expect(pump(10, lambda: "WRITTEN" in box.toPlainText()) and box.toPlainText() == "keep this. change thisWRITTEN", f"with nothing selected it writes at the cursor: {box.toPlainText()!r}")
from PySide6.QtCore import QEvent, QObject, Qt  # noqa: E402

from sotto import agent, consent  # noqa: E402

shots = Path(os.environ.get("SOTTO_SHOTS", tmp))
shots.mkdir(exist_ok=True)
answers = []
threading.Thread(target=lambda: answers.append(agent.ask({"do": "search_dictations", "query": "report"})), daemon=True).start()
expect(pump(5, lambda: answers) and "report" in json.dumps(answers), "agents can reach the app and search what was dictated")
answers.clear()
threading.Thread(target=lambda: answers.append(agent.ask({"do": "ask_by_voice", "question": "Which report?"})), daemon=True).start()
expect(pump(3, lambda: a.cards.view["text"] == "Which report?") and a.card.isVisible(), "a question from an agent is shown")
pump(1)
expect(a.engine.recorder is None, "and opens no microphone")
a._place()  # as happens with every dictation
pump(0.3)
seen = QGuiApplication.primaryScreen().grabWindow(0)
seen.save(str(shots / f"{sys.platform}-card.png"))
k = seen.width() / QGuiApplication.primaryScreen().geometry().width()
spot = seen.toImage().pixelColor(round((a.card.x() + 60) * k), round((a.card.y() + a.card.height() - 14) * k))
expect(8 < min(spot.red(), spot.green(), spot.blue()) and max(spot.red(), spot.green(), spot.blue()) < 60, f"nothing covers it: {spot.name()}")
before = box.toPlainText()
key("reply", True)
pump(0.05)
key("hot", True)
pump(5.4)
key("hot", False)
key("reply", False)
expect(pump(10, lambda: answers) and "text" in answers[0] and answers[0]["text"], f"the reply key answers it: {answers}")
got = []
a.cards.news({"event": "asks", "name": "api", "questions": [{"text": "And this one?"}]}, got.append)
pump(1)
a.cards.talk()  # the card's button, for desktops without a reply key
expect(pump(2, lambda: a.engine.state == "recording") and a.engine.free, "the button on a card starts recording")
pump(5.4)
a.engine.stop()
expect(pump(10, lambda: got) and got[0]["answers"][0], f"and answers that card: {got}")
got = []
a.cards.news({"event": "asks", "name": "api", "questions": [{"text": "Which one?", "options": ["This", "That"]}]}, got.append)
pump(1)
key("reply", True)
pump(0.05)
key("hot", True)
pump(0.4)
tap("two")
pump(0.2)
key("hot", False)
key("reply", False)
expect(got == [{"answers": ["That"]}] and box.toPlainText() == before, f"a digit with the reply key picks an answer: {got}")



class Heard(QObject):
    """The keys that reach the app in front."""
    def __init__(self):
        super().__init__()
        self.keys = []

    def eventFilter(self, _, e):
        if e.type() == QEvent.Type.KeyPress:
            self.keys.append(e.key())
        return False


heard = Heard()
box.installEventFilter(heard)
SLASH = {Qt.Key.Key_Slash, Qt.Key.Key_Question, Qt.Key.Key_division}
for wait, name in ((0.05, "pressed quickly, the two keys are the app's own shortcut"), (0.12, "and a little slower too")):
    key("hot", True)
    pump(wait)
    tap("ask")
    pump(0.4)  # and from then on it stays that, however long they are held
    tap("ask")
    key("hot", False)
    pump(0.6)
    alone = KEY == "F13"  # no program has shortcuts with that one held, so the dictation goes on
    expect(len(SLASH & set(heard.keys)) == 1 and sum(k in SLASH for k in heard.keys) == 2 and a.asking.card["stage"] == "" and (alone or a.engine.state == "idle"), f"{name}: {[hex(k) for k in heard.keys]}, {a.engine.state}")
    pump(3 if alone else 0)  # until it has said that it heard nothing
    heard.keys.clear()
box.setPlainText(before)  # on a Mac, Option and / write a sign
kept = len(a.store.history(limit=999))
key("hot", True)
pump(0.35)
tap("ask")
expect(pump(1, lambda: a.asking.card["stage"] == "listening") and a.answer_card.isVisible(), "the key plus ? asks about what was said")
pump(5.2)
key("hot", False)
expect(pump(30, lambda: a.asking.card["stage"] == "done") and "report" in a.asking.card["question"], f"and a card has the answer: {a.asking.card['note'] or a.asking.card['text']!r}")
expect(box.toPlainText() == before and len(a.store.history(limit=999)) == kept, "nothing is typed, and the question isn't kept")
expect(not SLASH & set(heard.keys), "and the app in front didn't get the key")
box.removeEventFilter(heard)
a.asking.close()
code = a.card.findChild(QObject, "command")
for text in ("x" * consent.ACROSS * consent.LINES, ("y" * 30 + " ") * consent.LINES):
    a.cards.news({"event": "permission", "name": "api", "does": "run", "text": text.strip()}, lambda got: None)
    pump(0.5)
    expect(consent.fits(text.strip()) and code.property("text") == "\n".join(consent.rows(text.strip())) and code.property("lineCount") <= consent.LINES and not code.property("truncated") and a.cards.shown,
           f"the longest command that can be allowed is all there: {code.property('lineCount')} lines")
    a.cards.later()
got = []
a.cards.news({"event": "permission", "name": "api", "does": "run", "text": "git push"}, got.append)
pump(1)
key("hot", True)  # in the other order
pump(0.05)
key("reply", True)
pump(0.5)
tap("enter")
pump(0.2)
key("reply", False)
key("hot", False)
expect(got == [{"allow": True}], f"Enter with the reply key allows what is on a card: {got}")
pump(1)
expect(box.toPlainText() == before, "and none of it reaches the focused app")
print(f"     {a.store.notes()[0]['name']!r}, {a.store.notes()[0]['length']}", flush=True)
if KEY == "Fn":
    kept = lambda: subprocess.run(["defaults", "read", "com.apple.HIToolbox", "AppleFnUsageType"], capture_output=True, text=True).stdout.strip()  # noqa: E731
    expect((macos.globe(), kept()) == (0, "0"), f"the globe key does nothing else while it's the dictation key: {macos.globe()}, {kept()!r}")
    a.hub.set("hotkey", "Alt_R")
    pump(0.5)
    expect((macos.globe(), kept()) == (2, "2"), f"and what it did before when it isn't: {macos.globe()}, {kept()!r}")
    macos.globe(globe_before)
if KEY in ("Caps_Lock", "Control_Super"):
    expect(not capitals(), "capitals are off after all of this")
    for n in range(30):  # quick presses in a row. Two of them together are a double tap, so some start a dictation, and some end one
        key("hot", True)
        pump(0.12 if n % 3 else 0.05)
        key("hot", False)
        pump(0.05)
    pump(1)
    a.engine.cancel(silent=True)
    pump(15, lambda: not a.engine.working)
    expect(not capitals() and not a.engine.desktop.key_down(KEY) and a.engine.recorder is None, f"nor after 30 quick presses, and no key is left down: {capitals()}, {a.engine.desktop.key_down(KEY)}, {a.engine.state}")
if KEY == "Caps_Lock":
    for on in (True, False):
        key("shift", True)
        tap("hot")
        key("shift", False)
        pump(0.3)
        expect(capitals() == on and a.engine.recorder is None, f"Shift + Caps Lock switches capitals {'on' if on else 'off'}, and nothing else")
if sys.platform == "win32":  # Windows can take the hook away without a word. Nothing else brings the key back then
    gone = W.user32.UnhookWindowsHookEx(a.engine.keys._hook)
    key("hot", True)
    dead = not pump(0.6, lambda: a.engine.state == "recording")
    key("hot", False)
    if gone and dead:
        pump(20)
        key("hot", True)
        expect(pump(1, lambda: a.engine.state == "recording"), "the key works again some seconds after Windows took the keyboard hook away")
        a.engine.cancel(silent=True)
        key("hot", False)
    else:
        print("     NOT PROVEN: the hook can't be taken away from here", flush=True)
a.window.show()
pump(0.6)
a.window.grabWindow().save(str(shots / f"{sys.platform}-window.png"))
QGuiApplication.primaryScreen().grabWindow(0).save(str(shots / f"{sys.platform}-screen.png"))
a.notes.shutdown()
a.engine.shutdown()
print(f"{len(failures)} failures" if failures else "all good", flush=True)
sys.stdout.flush()
os._exit(bool(failures))
