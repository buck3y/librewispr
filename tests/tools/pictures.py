"""Makes every picture in docs/images from the real app, on a hidden display. Use pictures.sh, which runs these in order.

pictures.py demo light|dark   a real key press, a recorded sentence, real models and a real paste, frame by frame
pictures.py pages             the app's own pages and the pill's states, with sample data
pictures.py scenes            a call while notes are taken of it, and the notes afterwards
pictures.py art               the banner, the framed screenshots, the download buttons and the link preview"""
import json
import os
import sys
import tempfile
import time
import wave
from datetime import date, datetime, timedelta
from datetime import time as dtime
from pathlib import Path

here = Path(__file__).resolve().parent
made = []  # the apps that were started
out = Path(os.environ["OUT"])
stage = sys.argv[1]
tmp = Path(tempfile.mkdtemp(prefix="sotto-pictures-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
os.environ["QT_SCALE_FACTOR"] = "2" if stage == "art" else "3"
sys.path.insert(0, str(here.parents[1]))
speech = here.parent / "data/speech.wav"


def demo(theme: str) -> None:
    (tmp / "speech.pcm").write_bytes(speech.read_bytes()[44:])
    (tmp / "sotto").mkdir()
    (tmp / "sotto/config.json").write_text(json.dumps({
        "setup_done": True, "sounds": False, "theme": theme, "hotkey": "Control_R", "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}",
        "stt_source": "builtin", "stt_local": "cohere", "llm_source": "builtin", "llm_local": "text-edit-2b"}))
    from PySide6.QtCore import QPointF, QUrl
    from PySide6.QtGui import QPainter
    from Xlib import XK, X, display
    from Xlib.ext import xtest

    from sotto import app

    # When each word starts in speech.wav, and whether the clean-up should drop it.
    words = [("um,", 0.16, 1), ("can", 0.88, 0), ("you", 1.12, 0), ("send", 1.28, 0), ("me", 1.52, 0), ("the", 1.68, 0), ("report", 1.84, 0), ("by", 2.16, 0),
             ("Friday,", 2.32, 1), ("no", 3.04, 1), ("wait,", 3.2, 1), ("Thursday,", 3.6, 0), ("end", 4.16, 0), ("of", 4.32, 0), ("day", 4.48, 0)]
    d = display.Display()
    a = app.App(sys.argv[:1], hidden=True)
    made.append(a)
    a.qml.load(QUrl.fromLocalFile(str(here / "pictures/Demo.qml")))
    win = a.qml.rootObjects()[-1]
    win.setProperty("words", [[w, bool(x)] for w, _, x in words])
    frames = []  # when, the text box, the pill
    due = 0.0

    def key(down):
        xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym("Control_R")))
        d.sync()
        win.setProperty("held", down)

    def pump(seconds, until=lambda: False, film=True, still=False):
        """Keep the app going, and film it. `still`: only the pill moves, so leave the processor to the models."""
        nonlocal due
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            a.qt.processEvents()
            if film and time.monotonic() >= due:
                due = max(due + 0.04, time.monotonic() - 0.02)
                frames.append((time.monotonic(), frames[-1][1] if still else win.grabWindow(), a.pill.grabWindow()))
            time.sleep(0.002)
        return until()

    pump(1.5, film=False)
    win.requestActivate()
    d.create_resource_object("window", int(win.winId())).set_input_focus(X.RevertToParent, X.CurrentTime)
    d.sync()
    pump(1.5, film=False)
    # One dictation off camera, so both models are in memory, as they are after the first of the day.
    a.client.transcribe(b"\0" * 32000)
    a.client.clean("so um hello there", "other", "formal", a.store.personal(), "")
    pump(1, film=False)

    pump(1.1)
    key(True)
    win.setProperty("caption", "Talk")
    begun = time.monotonic()
    while time.monotonic() - begun < 5.05:
        win.setProperty("said", sum(at + 0.1 <= time.monotonic() - begun for _, at, _ in words))
        pump(0.01)
    key(False)
    released = time.monotonic()
    win.setProperty("caption", "Let go")
    pump(0.3)
    arrived = pump(15, lambda: win.property("text"), still=True)
    print(f"{round((time.monotonic() - released) * 1000)} ms after letting go: {win.property('text')!r}", flush=True)
    win.setProperty("landed", True)
    win.setProperty("caption", "Clean text, in place")
    pump(4)
    a.engine.shutdown()
    a.client.local.stop()
    a.client.local_llm.stop()
    if not arrived:
        os._exit(1)
    folder = out / f"demo-{theme}"
    folder.mkdir(exist_ok=True)
    for old in folder.glob("*.png"):
        old.unlink()
    with open(folder / "frames.txt", "w") as f:
        for i, (t, img, pill) in enumerate(frames):
            img = img.copy()
            q = QPainter(img)
            q.drawImage(QPointF((win.width() - a.pill.width()) / 2, 324 - a.pill.height()), pill)
            q.end()
            img.save(str(folder / f"{i:04}.png"), quality=80)
            f.write(f"-d {round((frames[i + 1][0] - t if i + 1 < len(frames) else 0.04) * 1000)} {folder}/{i:04}.png\n")


def pages() -> None:
    from PySide6.QtGui import QCursor

    from sotto import app
    app.Client.check = lambda self, warm=False: {"ok": True, "llm": True, "message": "", "clean": ""}
    a = app.App(sys.argv[:1])
    made.append(a)
    s, now = a.store, time.time()
    for ago, text in [  # all of them real answers from Text Edit 2B
        (9200, "Open /etc/hosts and add a line for the new server"),
        (5400, "Hi Alex, thanks for the photos. I think the green one gets my vote."),
        (2500, "So the meeting is at 3:00 in the small room. Bring about 25 copies."),
        (300, "Can you send me the draft by Thursday?")]:
        s.add(text, text, "", 5, 640, True, True)
        s.db.execute("UPDATE history SET ts=? WHERE id=(SELECT max(id) FROM history)", (now - ago,))
    s.db.execute("DELETE FROM daily")
    for i in range(12):
        s.db.execute("INSERT INTO daily VALUES(?,?,?,?)", ((date.today() - timedelta(i)).isoformat(), 1070 + i * 31, 455 + i * 11, 40))
    for w, m in [("Siobhan", "shivawn, chevonne")]:
        s.add_word(w, m)
    s.learn_correction("ask cloud code about it", "ask Claude Code about it")
    s._learn_word("Kubernetes", "used", 9)
    s._learn_word("Tailscale", "notes", 12)
    s._personal = None
    s.db.commit()
    a.hub.poll.stop()
    a.config.data.update(name="Sam", setup_done=True, stt_source="builtin")
    a.hub.configChanged.emit()
    a.hub.dataChanged.emit()
    QCursor.setPos(0, 0)

    def pump(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            a.qt.processEvents()
            time.sleep(0.005)

    pump(1)
    for theme in ("light", "dark"):
        a.hub.set("theme", theme)
        for name, page, width, height in (("home", 0, 1080, 740), ("dictionary", 2, 900, 640), ("style", 4, 900, 640)):
            a.window.setWidth(width)
            a.window.setHeight(height)
            a.window.setProperty("page", page)
            pump(0.7)
            a.window.grabWindow().save(str(out / f"{name}-{theme}.png"))
    e = a.engine
    for name, state, free, quiet, notice, action in (("hold", "recording", False, False, "", ""), ("free", "recording", True, False, "", ""), ("thinking", "processing", False, False, "", ""),
                                                     ("undo", "notice", False, False, "Cancelled", "Undo"), ("quiet", "recording", False, True, "", "")):
        e._free, e._quiet, e._live = free, quiet, True
        e._set(state, notice, action)
        e._on_level([0.0] * 7 if quiet else [0.95, 0.7, 0.85, 0.5, 0.6, 0.3, 0.2])
        pump(0.4)
        a.pill.grabWindow().save(str(out / f"pill-{name}.png"))
    from sotto import asking
    from sotto.memory import Moment
    from sotto.recall import Answer
    app.Client.writer = property(lambda c: "builtin")
    e._set("idle")
    said = "Sam, the spare key is with Mrs. Halloran on the second floor, in case you're locked out again."  # and the answer is a real one too, from Qwen 3.5 4B
    m = Moment("history", 1, 0, datetime.combine(date.today() - timedelta(154), dtime(8, 40)).timestamp(), "dictation", said, "WhatsApp")
    a.asking._card = asking.Asked("done", "Who has the spare key?", Answer("Who has the spare key?", "Mrs. Halloran has the spare key.", True, [m], by="this computer", read=10))
    a.asking.changed.emit()
    pump(0.6)
    a.answer_card.grabWindow().save(str(out / "answer.png"))
    a.pill.grabWindow().save(str(out / "pill-rest.png"))


def call_page(w: int, h: int, k: float, slide_only: bool = False):
    """A call in Jitsi Meet where somebody shares a slide: made up, and drawn `k` times as sharp."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
    im = QImage(round(w * k), round(h * k), QImage.Format.Format_RGB32)
    im.fill(QColor("#131313"))
    p = QPainter(im)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.scale(k, k)

    def text(r, words, size, colour="#FFFFFF", weight=QFont.Weight.Normal, how=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter):
        f = QFont("Figtree")
        f.setPixelSize(size)
        f.setWeight(weight)
        p.setFont(f)
        p.setPen(QColor(colour))
        p.drawText(QRectF(*r), how, words)

    def box(x, y, a, b, colour, r=10):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(colour))
        p.drawRoundedRect(QRectF(x, y, a, b), r, r)
    shared = (20, 20, 836, 520)
    box(*shared, "#FFFFFF", 10)
    text((78, 66, 600, 60), "Release plan", 42, "#1A1A1A", QFont.Weight.Medium)
    for i, (what, when) in enumerate((("Launch", "March 10"), ("Price", "$12 a month, first month free"), ("Camera fix for Android 12", "Thursday"), ("Support inbox", "80 messages to answer"))):
        y = 168 + i * 78
        box(78, y, 720, 1, "#E4E4EA", 0)
        text((78, y + 8, 340, 60), what, 22, "#1A1A1A", QFont.Weight.Medium)
        text((430, y + 8, 380, 60), when, 22, "#55555E")
    if slide_only:
        p.end()
        return im.copy(*(round(v * k) for v in shared))
    middle = Qt.AlignmentFlag.AlignCenter
    for i, (who, colour) in enumerate((("Priya", "#5B7DB1"), ("Tom", "#7A5AA6"), ("Sam", "#2F7D6B"))):
        y = 20 + i * 178
        box(872, y, 176, 164, "#292929", 10)
        box(926, y + 44, 68, 68, colour, 34)
        text((926, y + 44, 68, 68), who[0], 27, weight=QFont.Weight.Medium, how=middle)
        text((884, y + 132, 150, 24), who, 13, "#E8E8E8")
    p.setPen(QPen(QColor("#6FA8FF"), 2.5))  # who is speaking
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(872, 20, 176, 164), 10, 10)
    left = w / 2 - 176
    box(left, 556, 352, 52, "#262626", 10)
    for i in range(7):  # microphone, camera, screen, chat, hand, people, leave
        x, y = left + 26 + i * 50, 582
        if i == 6:
            box(x - 20, y - 18, 44, 36, "#CB2233", 8)
        p.setPen(QPen(QColor("#FFFFFF"), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        q = QPainterPath()
        if i == 0:
            q.addRoundedRect(QRectF(x - 3, y - 9, 6, 11), 3, 3)
            q.moveTo(x - 6.5, y - 1)
            q.arcTo(QRectF(x - 6.5, y - 7, 13, 12), 180, 180)
            q.moveTo(x, y + 5)
            q.lineTo(x, y + 9)
        elif i == 1:
            q.addRoundedRect(QRectF(x - 9, y - 5.5, 12, 11), 2.5, 2.5)
            q.moveTo(x + 3, y - 1.5)
            q.lineTo(x + 9, y - 5)
            q.lineTo(x + 9, y + 5)
            q.lineTo(x + 3, y + 1.5)
        elif i == 2:
            q.addRoundedRect(QRectF(x - 9, y - 7, 18, 12), 2.5, 2.5)
            q.moveTo(x - 4, y + 9)
            q.lineTo(x + 4, y + 9)
        elif i == 3:
            q.addRoundedRect(QRectF(x - 8.5, y - 8, 17, 13), 3, 3)
            q.moveTo(x - 4, y + 5)
            q.lineTo(x - 4, y + 9)
            q.lineTo(x + 1, y + 5)
        elif i == 4:
            for j, top in enumerate((-5, -9, -8, -5)):
                q.moveTo(x - 5 + j * 3.6, y + 1)
                q.lineTo(x - 5 + j * 3.6, y + top)
            q.moveTo(x - 5, y + 1)
            q.arcTo(QRectF(x - 5, y - 6, 10.8, 15), 180, 180)
        elif i == 5:
            q.addEllipse(QPointF(x - 2, y - 4), 3.6, 3.6)
            q.moveTo(x - 9, y + 8)
            q.arcTo(QRectF(x - 9, y + 2, 14, 12), 180, -180)
            q.moveTo(x + 5, y - 7)
            q.arcTo(QRectF(x + 1, y - 7.5, 7, 7), 70, -140)
        else:
            p.setPen(QPen(QColor("#FFFFFF"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            q.moveTo(x - 6.5, y + 2)
            q.quadTo(x + 2, y - 6, x + 10.5, y + 2)
        p.drawPath(q)
    p.end()
    return im


def scenes() -> None:
    import subprocess

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
    from PySide6.QtWidgets import QApplication, QWidget

    if len(sys.argv) > 2:  # the window that notes are taken of: a program of its own
        from PySide6.QtWidgets import QLabel
        a = QApplication(["firefox"])
        from PySide6.QtGui import QFontDatabase
        for f in (here.parents[1] / "sotto/ui/fonts").glob("Figtree*.ttf"):
            QFontDatabase.addApplicationFont(str(f))
        page = QPixmap.fromImage(call_page(1068, 624, 3 * 940 / 1068))
        page.setDevicePixelRatio(3)
        w = QLabel()
        w.setPixmap(page)
        w.setWindowTitle("Weekly meeting | Jitsi Meet - Mozilla Firefox")
        w.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        w.setFixedSize(940, 549)  # by itself, Qt would keep it to two thirds of the screen
        w.move(80, 100)
        w.show()
        sys.exit(a.exec())
    from sotto import app, playing
    playing.available = lambda: False  # no sound is played or recorded for a picture
    app.Client.check = lambda self, warm=False: {"ok": True, "llm": True, "message": "", "clean": ""}
    app.Client.writer = property(lambda c: "server")
    a = app.App(sys.argv[:1], hidden=True)
    made.append(a)
    a.hub.poll.stop()
    a.config.data.update(name="Sam", setup_done=True, stt_source="builtin", sound="off", capture_known=["lecture", "meeting"], notes_write=False, capture={"meeting": {"screen": True, "sound": True, "voice": False}},
                         capture_folder="")

    def pump(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            a.qt.processEvents()
            time.sleep(0.005)

    class Desktop(QWidget):
        dark = False

        def paintEvent(self, _):
            g = QLinearGradient(QPointF(0, 0), QPointF(self.width(), self.height()))
            for at, light, dark in ((0, "#F8E8BE", "#33290F"), (1, "#EFE9DA", "#17231F")):
                g.setColorAt(at, QColor(dark if self.dark else light))
            q = QPainter(self)
            q.fillRect(self.rect(), g)
            q.end()
    # The notes a model wrote from a meeting that was read out for this, with the slide that was on the screen.
    note = json.loads((here / "pictures/meeting.json").read_text(encoding="utf-8"))
    s = a.store
    n = s.new_note("meeting")
    s.set_note(n, title=note["title"], written=note["body"], seconds=1560)
    s.db.execute("UPDATE notes SET started=? WHERE id=?", (time.time() - 5400, n))
    s.add_part(n, 0, 0, "Welcome back.", "Welcome back.")
    slide = call_page(1068, 624, 2, slide_only=True)
    slide.save(str(tmp / "slide.png"))
    s.set_slide(n, 1, 12, str(tmp / "slide.png"), "Release plan")
    s.db.commit()
    a.hub.dataChanged.emit()
    a.show()
    a.window.setWidth(1080)
    a.window.setHeight(860)
    a._open_recording(n)
    pump(1)
    for theme in ("light", "dark"):
        a.hub.set("theme", theme)
        pump(0.7)
        a.window.grabWindow().save(str(out / f"notes-{theme}.png"))
    a.window.hide()
    back = Desktop()
    back.setAttribute(Qt.WidgetAttribute.WA_X11NetWmWindowTypeDesktop)  # below everything else
    back.setGeometry(0, 0, 1100, 800)
    back.show()
    film = subprocess.Popen([sys.executable, __file__, "scenes", "window"])
    pump(2.5)
    w = next(w for w in a.engine.desktop.windows() if "Jitsi" in w["title"])
    a.capture.begin(window=w["id"], clear=True)
    pump(12.4)
    a.engine._dismiss()
    pump(0.4)
    screen = a.qt.primaryScreen()
    for theme in ("light", "dark"):
        back.dark = theme == "dark"
        back.update()
        pump(0.3)
        screen.grabWindow(0, 0, 0, 1100, 800).save(str(out / f"capture-{theme}.png"))
    a.notes.stop()
    film.kill()


def art() -> None:
    import numpy as np
    from PySide6.QtCore import Qt, QUrl
    from PySide6.QtGui import QColor, QFontDatabase
    from PySide6.QtQuick import QQuickView
    from PySide6.QtWidgets import QApplication
    os.environ["QSG_DISTANCEFIELD_ANTIALIASING"] = "gray"
    a = QApplication(sys.argv[:1])
    for f in (here.parents[1] / "sotto/ui/fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))
    with wave.open(str(speech)) as w:
        sound = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float)
    loud = np.array([np.sqrt((part ** 2).mean()) for part in np.array_split(sound[2000:-6000], 21)])
    bars = [float(v) for v in (loud / loud.max()) ** 0.8]

    def make(name, qml, dark=False, /, **properties):
        v = QQuickView()
        v.engine().addImportPath(str(here.parents[1] / "sotto/ui"))
        v.setColor(QColor(0, 0, 0, 0))
        v.setFlag(Qt.WindowType.FramelessWindowHint)
        v.setInitialProperties(properties)
        v.setSource(QUrl.fromLocalFile(str(here / "pictures" / qml)))
        v.engine().singletonInstance("Sotto", "Theme").setProperty("dark", dark)
        v.show()
        for _ in range(20):
            a.processEvents()
            time.sleep(0.01)
        v.grabWindow().save(str(out / f"{name}.png"))
        v.close()

    def file(name):
        return QUrl.fromLocalFile(str(out / f"{name}.png"))

    for theme in ("light", "dark"):
        dark = theme == "dark"
        make(f"art-banner-{theme}", "Banner.qml", dark, wave=bars)
        for name, shown in (("home", 1), ("dictionary", 0.97), ("style", 0.96), ("notes", 0.86)):
            make(f"art-{name}-{theme}", "Shot.qml", dark, image=file(f"{name}-{theme}"), shown=shown)
        make(f"art-answer-{theme}", "Answer.qml", dark, card=file("answer"), pill=file("pill-rest"))
        make(f"art-pill-{theme}", "Pills.qml", dark, pills=[
            [file("pill-hold"), "Listening", 77, 30], [file("pill-free"), "Hands-free", 129, 30], [file("pill-thinking"), "Tidying up", 77, 30],
            [file("pill-undo"), "After pressing Esc", 205, 68], [file("pill-quiet"), "Six seconds of silence", 293, 82]])
    make("art-social-preview", "Banner.qml", wave=bars, card=True)
    for name in ("Windows", "macOS", "Linux"):
        make(f"art-download-{name.lower()}", "Button.qml", name=name)


{"demo": demo, "pages": pages, "scenes": lambda *a: scenes(), "art": art}[stage](*sys.argv[2:])
for app_ in made:  # the model servers don't end by themselves when this does
    app_.client.local.close(), app_.client.local_llm.stop(), app_.client.local_big.stop()
sys.stdout.flush()
os._exit(0)
