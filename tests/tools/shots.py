"""Renders every page to PNGs with sample data. Run on a throwaway display: python shots.py OUTDIR [WIDTH ...]"""
import os
import sys
import tempfile
import time
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="sotto-shots-")
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = f"{tmp}/{v.lower()}"
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
widths = [int(w) for w in sys.argv[2:]] or [1080]

from PySide6.QtCore import QObject, QTimer  # noqa: E402

from sotto import app  # noqa: E402

app.Client.check = lambda self, warm=False: {"ok": True, "llm": True, "message": "", "clean": ""}
app.microphones = lambda: [{"value": v, "label": v or "System default"} for v in ("", "Built-in microphone", "USB headset")]
a = app.App(sys.argv[:1])
s = a.store
for raw, t, cls in [
    ("um can you uh send me the draft by friday no wait thursday", "Can you send me the draft by Thursday?", "Slack"),
    ("three things first the login bug second docs third ship two point one", "Three things:\n1. Fix the login bug\n2. Update the docs\n3. Ship 2.1", "ghostty"),
    ("so i looked at the table saw", "So I looked at the table saw and the blade was completely dull. I ordered a new one, it should be here Friday.", "firefox"),
]:
    s.add(raw, t, cls, 5.2, 640, True, True)
s.db.execute("UPDATE history SET ts=ts-86400 WHERE id=1")
for words in ("Look at why the import fails on empty rows, and write a test for it first.", "Good. Now make the same change in reader.py and run everything.", "Update the README to match."):
    s.add(words, words, "ghostty", 4, 600, True, True, "/home/sam/code/importer")
for w, m in [("Cloudflare", "cloud flare, cloud flair"), ("llama-swap", "lama swap"), ("Qwen", "quen"), ("SilverBullet", "")]:
    s.add_word(w, m)
s.learn_correction("ask cloud code about it", "ask Claude Code about it")
s._learn_word("Anoushka", "used", 5)
s._learn_word("Tailscale", "notes", 12)
s._personal = None
s.db.commit()
from sotto.habits import Habit  # noqa: E402

learned = [Habit("pull request", "PR", ("work", "prompts"), 7), Habit("blood pressure <1> over <2>", "BP <1>/<2>", ("other",), 4), Habit("number <1>", "#<1>", ("email", "other"), 3), Habit("back and sides", "back & sides", ("email",), 2)]
s.add_night(learned, [], [], 21, 34, 12, 0)
a.config.data["overnight"] = True
s.add_snippet("my calendar link", "https://cal.example.com/sam/30min")
s.add_snippet("review prompt", "Review this diff for correctness bugs only. For each one, give the file, the line, and an input that triggers it.")
n = s.new_note()
for i, (at, t) in enumerate([(0, "Okay, today is about sedimentary rock and how you can read a river's history from it. The short version is that fast water carries big grains and slow water drops small ones."),
                             (41, "So when you see coarse gravel sitting on top of fine mud, something sped the river up. That could be a flood, or it could be the channel moving sideways over a few hundred years."),
                             (96, "For the exam, know the difference between bedding and cross-bedding, and be able to say which way the current was going from a photo.")]):
    s.add_part(n, i, at, t, t)
s.set_note(n, seconds=5423)
s.set_note(n, written="""Fast water carries big grains and slow water drops small ones, so layers of rock record how a river behaved.

**To do**

- [ ] For the exam: tell bedding from cross-bedding, and name the current's direction from a photo.

### Reading a river's history (0:00)

- **Sedimentary rock** shows how fast the water was: big grains need **fast water**.
- Coarse gravel on top of fine mud means that the river **sped up**.

| Possible cause | How long it takes |
|---|---|
| A flood | Days |
| The channel moving sideways | A few hundred years |""")
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402

im = QImage(1280, 720, QImage.Format.Format_RGB32)
im.fill(QColor("white"))
p = QPainter(im)
p.setFont(QFont("Figtree", 34))
p.drawText(90, 130, "Bedding and cross-bedding")
p.setFont(QFont("Figtree", 22))
for i, t in enumerate(("Flat layers: still water", "Slanted layers: a current", "The slope points downstream")):
    p.drawText(120, 260 + i * 80, "\u2022  " + t)
p.end()
im.save(f"{tmp}/slide.jpg")
s.set_slide(n, 1, 90, f"{tmp}/slide.jpg", "# Bedding and cross-bedding")
m = s.new_note("talk")
s.add_part(m, 0, 0, "x", "Notes for the shed. We need two more sheets of plywood and a better hinge for the side door.")
s.set_note(m, seconds=212)
s.db.execute("UPDATE notes SET started=started-90000 WHERE id=?", (n,))
s.db.commit()
a.hub.poll.stop()
a.config.data.update(name="Sam", setup_done=True, stt_source="builtin", llm_url="", llm_model="", updates="no")
a.hub.configChanged.emit()
a.hub.dataChanged.emit()



def items(at=None):
    for c in (at or a.window.contentItem()).childItems():
        if c.isVisible():
            yield c
            yield from items(c)


def own_words():
    """The second step of the first run, with an answer of each kind."""
    a.hub._server = {"ok": True, "llm": True, "message": "", "clean": ""}
    a.hub.statusChanged.emit()
    next(c for c in items() if c.property("words") is False).setProperty("words", True)


def own_words_said():
    for field, words in zip([c for c in items() if c.metaObject().className().startswith("Field")], ("Kyra Nguyen", "Kubernetes, Priya, Tailscale")):
        field.setProperty("text", words)
    a.hub.teach._rows = [{"word": w, "heard": h, "how": how} for w, h, how in (("Kyra", "Kira", "sure"), ("Nguyen", "Win", "left"), ("Kubernetes", "Kubernetes", "right"), ("Priya", "Pria", "sure"), ("Tailscale", "", "missed"))]
    a.hub.teach.changed.emit()


def news(on):
    def go():
        a.config.data.update(updates="yes" if on else "no", updates_seen={"at": time.time(), "version": "v99.0", "news": ["Undo after deleting", "Your name comes out right from the first day"]} if on else {})
        a.hub.updates.changed.emit()
    return go


def welcome(on):
    def go():
        a.config.data["setup_done"] = not on
        a.hub._server = {"ok": not on, "llm": not on, "message": "The speech model isn't downloaded yet" if on else "", "clean": "none" if on else ""}
        a.hub.configChanged.emit()
        a.hub.statusChanged.emit()
        a.window.setProperty("page", 0)
    return go


steps = []
for theme in ("light", "dark"):
    steps.append(lambda th=theme: a.hub.set("theme", th))
    for width in widths:
        steps.append(lambda w=width: a.window.setWidth(w))
        for i, name in enumerate(("home", "recordings", "dictionary", "snippets", "style", "models", "settings")):
            steps += [lambda i=i: a.window.setProperty("page", i), lambda: None, lambda: None]  # a moment to appear, also on a busy computer
            steps.append(lambda n=f"{theme}-{name}" + f"-{width}" * (len(widths) > 1): a.window.grabWindow().save(str(out / f"{n}.png")))
        steps += [welcome(True), lambda: None, lambda n=f"{theme}-welcome" + f"-{width}" * (len(widths) > 1): a.window.grabWindow().save(str(out / f"{n}.png")), own_words, lambda: None, own_words_said, lambda: None,
                  lambda n=f"{theme}-own-words" + f"-{width}" * (len(widths) > 1): a.window.grabWindow().save(str(out / f"{n}.png")), welcome(False)]
        steps += [news(True), lambda: None, lambda n=f"{theme}-new-version" + f"-{width}" * (len(widths) > 1): a.window.grabWindow().save(str(out / f"{n}.png")), news(False)]


a.hub.set("theme", "light")
steps += [lambda: a.window.setProperty("recording", n), lambda: a.window.setProperty("page", 1), lambda: None, lambda: a.window.grabWindow().save(str(out / "light-recording.png")),
          lambda: a.window.findChild(__import__("PySide6.QtCore", fromlist=["QObject"]).QObject, "recordingsPage").setProperty("tab", "text"), lambda: None, lambda: None, lambda: a.window.grabWindow().save(str(out / "light-transcript.png")),
          lambda: a.window.setProperty("recording", 0)]
steps[-9:-9] = [lambda: a.hub.set("theme", "light")]


def pill(state, free=False, notice="", action="", detail="", live=True, quiet=False, bands=(0.95, 0.7, 0.85, 0.5, 0.6, 0.3, 0.2)):
    def go():
        a.engine._free, a.engine._live, a.engine._quiet = free, live, quiet
        a.engine._set(state, notice, action, detail)
        a.engine._on_level(list(bands))
    return go


menu = a.pill.findChild(QObject, "menu")
for name, st in {"idle": pill("idle"), "starting": pill("recording", live=False), "hold": pill("recording"), "free": pill("recording", True), "processing": pill("processing"),
                 "quiet": pill("recording", quiet=True, bands=(0, 0, 0, 0, 0, 0, 0)),
                 "cancelled": pill("notice", notice="Cancelled", action="Undo"), "error": pill("notice", notice="Didn't catch that"),
                 "failed": pill("notice", notice="Can't reach the speech server", action="Try again", detail="What you said is in your history."),
                 "copied": pill("notice", notice="Copied. Click a text box, then press Ctrl+V", detail="So I looked at the table saw and the blade was completely dull. I ordered a new one, it should be here Friday."),
                 "menu": lambda: (a.engine._set("idle"), menu.open("")), "microphones": lambda: menu.open("mics")}.items():
    steps += [st, lambda: None, lambda n=name: a.pill.grabWindow().save(str(out / f"pill-{n}.png"))]


def note_pill(paused=False):
    def go():
        menu.close()
        a.engine._set("idle")
        a.notes._recorder = type("R", (), {"seconds": 754.0, "stop": lambda self: b""})()
        a.notes._paused = paused
        a.notes._bands = [0.9, 0.7, 0.55, 0.4, 0.3, 0.2, 0.1]
        a.notes.changed.emit()
        a.notes.bandsChanged.emit()
    return go


steps += [note_pill(), lambda: None, lambda: a.pill.grabWindow().save(str(out / "pill-note.png")), lambda: setattr(a.notes, "_recorder", None)]


# --- cards, as they look above the pill on a light and on a dark desktop ---
from types import SimpleNamespace  # noqa: E402

from PySide6.QtCore import QPointF, QRectF  # noqa: E402
from PySide6.QtGui import QColor, QCursor, QImage, QPainter  # noqa: E402

from sotto import cards, consent, route  # noqa: E402

cards.LOOK_S, cards.STOP_MS = -1, 1500
api, docs = (route.Agent(n, "claude", f"/home/sam/{n}", f"tmux:s:{n}", False, "tmux") for n in ("api", "docs"))
route.agents = lambda: [api, docs]  # never the ones that are really open
QUESTION = {"event": "asks", "questions": [{"text": "The orders table still has the old price column. Drop it now, or keep it for one more release?", "options": ["Drop it", "Keep it"]}]}
OPEN = {"event": "asks", "questions": [{"text": "What should the new endpoint be called?"}]}


def runs(text):
    return {"event": "permission", "does": "run", "text": text}


def show(*waiting, then=lambda c: None, key="Alt"):
    def go():
        c = a.cards
        c._stop.stop()
        a.notes._recorder = None
        a.notes.changed.emit()
        c._cards, c._aside, c._ask, c._outgoing, c._open, a.engine.session = [], [], None, None, set(), None
        a.engine._set("idle")
        a.engine.keys = SimpleNamespace(REPLY=key, LAST="Alt + Shift + Z", label="", set_last=lambda on: None, capture_escape=lambda on: None, set_hotkey=lambda k: None, ignore_for=lambda s: None, stop=lambda: None)
        for name, news in zip(("api", "docs", "tests", "web"), waiting):
            c.news({"name": name, "pane": f"tmux:s:{name}", "session": name, "ask": "1", **news}, lambda got: None)
        c.view
        then(c)
        c.changed.emit()
        a.engine.changed.emit()
    return go


def talk(c):
    reply, _ = c.begin()
    c._found(c._mine, [api, docs])
    a.engine.session = SimpleNamespace(reply=reply, asking=False)
    a.engine._set("recording")
    a.engine._on_level([0.95, 0.7, 0.85, 0.5, 0.6, 0.3, 0.2])


def moved_on(c):
    talk(c)
    c._cards.clear()


def aside(c):
    c.later()
    a.engine._set("idle")


def desktop(name):
    """What the pill and the card cover of a screen, put together here because the test display can't show anything through them."""
    pill, over = a.pill.grabWindow(), a.card.grabWindow() if a.card.isVisible() else None
    for tone, ground in (("light", "#E9E7E1"), ("dark", "#20242B")):
        image = QImage(520, 420, QImage.Format.Format_RGB32)
        image.fill(QColor(ground))
        p = QPainter(image)
        p.drawImage(QPointF((520 - pill.width()) / 2, 420 - pill.height()), pill)
        if over:
            p.drawImage(QRectF(40, 420 - 64 - a.card.height() + 6, a.card.width(), a.card.height()), over)
        p.end()
        image.save(str(out / f"card-{name}-{tone}.png"))


longest = "rsync " + " ".join(f"--exclude build/{'x' * 24}{n:02}" for n in range(20))
while not consent.fits(longest):
    longest = longest.rpartition(" ")[0]
for name, state in {
        "question": show(OPEN), "choices": show(QUESTION, OPEN), "several-waiting": show(QUESTION, OPEN, OPEN, OPEN), "yes-or-no": show(runs("npm test")),
        "needs-enter": show(runs("git push --force origin main && rm -rf build/old-assets && npm publish --access public")), "longest-command": show(runs(longest)),
        "edit": show({"event": "permission", "does": "Edit", "text": "file_path: engine.py\nold_string: TAP_S = 0.28\nnew_string: TAP_S = 0.25"}),
        "too-long": show({"event": "permission", "does": "Write", "text": "file_path: engine.py\ncontent: " + "x = 1  # and so on\n" * 60}),
        "listening": show(QUESTION, then=talk), "moved-on": show(OPEN, then=moved_on), "say-a-name": show(then=talk), "sending": show(then=lambda c: c._soon(api, "Run the tests again, and only the failing ones.")),
        "who-is-it-for": show(then=lambda c: (c._found(c._mine, [api, docs]), c._address("Kubernetes, run the tests again."))),
        "send-anyway": show(then=lambda c: c._soon(route.Agent("shop", "codex", "/home/sam/shop", "tmux:s:shop", None, "tmux"), "Run the tests again.")),
        "set-aside": show(OPEN, then=aside), "no-reply-key-question": show(QUESTION, key=""), "no-reply-key-command": show(runs("git push"), key="")}.items():
    steps += [state, lambda: None, lambda: None, lambda n=name: desktop(n)]
steps += [show(OPEN, then=aside), lambda: QCursor.setPos(a.pill.x() + a.pill.width() // 2, a.pill.y() + a.pill.height() - 18), lambda: None, lambda: None, lambda: desktop("set-aside-hover"), lambda: QCursor.setPos(5, 5)]


def capture_card(kind, title, app):
    """The choices before the first capture, without starting one."""
    def go():
        c = a.capture
        c._windows = [{"id": 1, "app": app, "title": title, "pid": 0}, {"id": 2, "app": "firefox", "title": "Lecture 7: CPU scheduling", "pid": 0}]
        c._window, c._kind, c._folder, c._permission = c._windows[0], kind, os.path.expanduser("~/Documents/LibreWispr"), ""
        a.config.data["capture_known"] = []
        c._recall()
        c._show_card()
    return go


for kind, title, app_ in (("lecture", "Lecture 7: CPU scheduling", "firefox"), ("meeting", "Zoom Meeting", "zoom")):
    steps += [capture_card(kind, title, app_), lambda: None, lambda: None, lambda k=kind: a.choices.grabWindow().save(str(out / f"capture-{k}.png")), a.capture.close]


def fix_card(words, raw=""):
    """The last text, ready to be put right."""
    def go():
        a.engine._last_id, a.engine._last_text, a.engine._last_raw = 0, words, raw
        a.fix.open()
    return go


SAID = "Hi Anna, can you ask Kowalsky about the invoice? He said it's on its way, but nothing came."
for name, words in (("short", SAID), ("long", "\n\n".join([SAID] * 5))):
    steps += [fix_card(words), lambda: None, lambda: None, lambda n=name: a.right.grabWindow().save(str(out / f"fix-{n}.png")),
              lambda: a.right.findChild(object, "edit").select(21, 29), lambda: None, lambda n=name: a.right.grabWindow().save(str(out / f"fix-{n}-tab.png")), a.fix.close]


def answered():
    """An answer, while an agent waits underneath."""
    from sotto import asking
    from sotto.recall import Answer
    a.cards.news({"event": "permission", "does": "run", "text": "npm test", "name": "docs", "session": "s", "ask": "1", "pane": "p"}, lambda got: None)
    a.asking._card = asking.Asked("done", "Who has the spare key?", Answer("Who has the spare key?", "Mrs. Halloran has the spare key.", True, by="this computer", read=10))
    a.asking.changed.emit()


steps += [answered, lambda: None, lambda: None, lambda: a.answer_card.grabWindow().save(str(out / "answer-and-agent.png")), lambda: (a.cards.later(), a.asking.close())]
steps += [lambda: a.engine.tell("Got it. LibreWispr listens for Kowalski now."), lambda: None, lambda: a.pill.grabWindow().save(str(out / "pill-learned.png")),
          lambda: a.engine.leave("x", "Got it. LibreWispr listens for Kowalski now.", {}), lambda: None, lambda: a.pill.grabWindow().save(str(out / "pill-learned-copied.png"))]


def tick():
    if not steps:
        return a.qt.quit()
    steps.pop(0)()


t = QTimer(interval=260)
t.timeout.connect(tick)
QTimer.singleShot(900, t.start)
sys.exit(a.run())
