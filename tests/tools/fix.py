"""Putting the last text right, in real programs: only what was typed is ever touched, or nothing.

usage: nested.sh quiet.sh python fix.py [NAME…]      on a hidden X11 display. Programs that aren't installed are left out."""
import faulthandler
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

assert os.environ.get("DISPLAY", ":0") != ":0" or os.environ.get("CI"), "only on a hidden display"
assert os.environ.get("SOTTO_QUIET"), "only inside quiet.sh: on the real message bus, programs that are already open would show the new window on the real screen"
here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-fix-"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = str(tmp)
sys.path.insert(0, str(here.parents[1]))
(tmp / "sotto").mkdir()
(tmp / "silence.pcm").write_bytes(bytes(32000))
(tmp / "sotto/config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "stt_source": "server", "stt_url": "http://127.0.0.1:9/v1", "cleanup": False,
                                                   "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'silence.pcm'}"}))

from PySide6.QtGui import QGuiApplication  # noqa: E402
from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from sotto import app  # noqa: E402

faulthandler.dump_traceback_later(int(os.environ.get("AT_MOST", 570)), exit=True)  # if it ever hangs, say where
a = app.App(sys.argv[:1], hidden=True)
d = display.Display()
failures, running, only = [], [], sys.argv[1:]
OLD, NEW = "Please ask Kowalsky about it.", "Please ask Kowalski about it."


def pump(seconds, until=lambda: False):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        a.qt.processEvents()
        if until():
            return True
        time.sleep(0.002)
    return until()


def key(name, *held, hold=0.0):
    codes = [d.keysym_to_keycode(XK.string_to_keysym(n)) for n in (*held, name)]
    for c in codes:
        xtest.fake_input(d, X.KeyPress, c)
        d.sync()
        pump(hold)
    for c in reversed(codes):
        xtest.fake_input(d, X.KeyRelease, c)
    d.sync()


NAMES = {" ": "space", ".": "period", ",": "comma", "'": "apostrophe", "-": "minus", "!": "exclam", "?": "question"}


def typed(words):
    for ch in words:
        key(NAMES.get(ch, ch), *(["Shift_L"] if ch.isupper() or ch in "!?" else []))
        pump(0.012)


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)
    return ok


def start(cmd, wait):
    home = tempfile.mkdtemp(prefix="home-", dir=tmp)
    p = subprocess.Popen([str(c) for c in cmd], env={**os.environ, "HOME": home, **{f"XDG_{v}_HOME": home for v in ("CONFIG", "DATA", "CACHE")}}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    running.append(p)
    pump(wait)
    return p


def stop(p):
    running.remove(p)
    for s in (signal.SIGCONT, signal.SIGKILL):
        try:
            os.killpg(p.pid, s)
        except ProcessLookupError:
            pass
    pump(0.4)


def dictate(words):
    """As if it had been said: from here on, everything is real."""
    e = a.engine
    s = e._new_session(e.card.target if e.card.active else e.desktop.focused())
    e.pending.append(s)
    e._done.emit(s, {"raw": words, "text": words, "polished": False, "plain": words, "enter": False})
    pump(3, lambda: not e.working)
    pump(0.35)


def ask():
    """The dictation key plus J."""
    key("j", "Control_R", hold=0.06)
    return pump(3, lambda: a.fix.active)


def edit(new):
    """What the card says from now on. Typed by hand where it's about the typing."""
    a.right.findChild(object, "edit").setProperty("text", new)


def said():
    return a.engine._notice, a.engine._detail


def copied():
    return QGuiApplication.clipboard().text()


def primary():
    p = subprocess.Popen(["xclip", "-o", "-selection", "primary"], stdout=subprocess.PIPE, text=True)
    pump(8, lambda: p.poll() is not None)  # the program in front may be waiting for LibreWispr's clipboard meanwhile, and LibreWispr runs in this very process
    p.poll() is None and p.kill()
    return p.communicate()[0]


def everything():
    """All that is in the box in front, as the program itself gives it."""
    key("a", "Control_L")
    pump(0.4)
    return primary()


def settled():
    pump(1, lambda: not a.fix.isOpen)
    pump(4, lambda: not a.engine.working)
    pump(0.3)


def round_trip(name, cmd, wait, read=everything, there=True, tries=3):
    """Text before and after, a dictation in between, a wrong word put right. Or, if not `there`, on the clipboard. On a busy computer a browser
    can take so long that LibreWispr rather leaves the text alone. That's fine now and then, touching anything else never is."""
    if only and name not in only or not shutil.which(str(cmd[0])):
        return
    p, slow = start(cmd, wait), False
    try:
        for _ in range(8):  # a browser may still be loading, and swallow the first letters
            typed("before after")
            pump(0.4)
            if read().strip().lower() == "before after":
                break
            pump(1)
            key("a", "Control_L"), key("BackSpace")
        key("End")
        for _ in range(5):
            key("Left")
        pump(0.3)
        dictate(OLD)
        if not expect(ask(), f"{name}: the card opens and has the keyboard. In front before: {a.fix._front.get('class')!r}"):
            return
        key("Tab")  # to the name, which it doesn't know
        pump(0.1)
        typed("Kowalski")
        begun = time.monotonic()
        key("Return", hold=0.05)
        settled()
        took = a.engine._caret.at - begun if a.engine._caret else 0
        now = read().strip()
        if there and now == f"before {OLD}after" and copied() == NEW and tries > 1:
            slow = True
            print(f"     {name}: that took too long, so the text was left alone and the right version copied", flush=True)
        elif there:
            expect(now == f"before {NEW}after", f"{name}: just that word is right now, {took * 1000:.0f} ms after Enter: {now!r}")
        else:
            expect(now.lower() == f"before {OLD}after".lower() and copied() == NEW, f"{name}: left alone, and the right version is copied: {now!r}")
    finally:
        stop(p)
        a.engine._caret = None
    if slow:
        round_trip(name, cmd, wait, read, there, tries - 1)


def has_gtk(what="Gtk", version="3.0"):
    return subprocess.run(["/usr/bin/python3", "-c", f"import gi; gi.require_version('{what}', '{version}')"], capture_output=True).returncode == 0


def chrome():
    found = [shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser")] + sorted(map(str, Path.home().glob(".cache/ms-playwright/chromium-*/*/chrome")))
    return next(filter(None, found), "no-chrome")


def page(name, body):
    p = tmp / f"{name}.html"
    p.write_text(f"<!doctype html><meta charset=utf-8><title>{name}</title><style>#t{{width:600px;min-height:120px;border:1px solid}}</style>{body}<script>t.focus()</script>")
    return p.as_uri()


def browser(uri):
    return [chrome(), "--no-first-run", "--no-default-browser-check", "--no-sandbox", "--disable-gpu", f"--user-data-dir={tempfile.mkdtemp(dir=tmp)}", uri]


AREA = page("Area", "<textarea id=t></textarea>")
RICH = page("Rich", "<div id=t contenteditable></div>")
LIST = page("List", "<div id=t contenteditable><ul><li id=l>one</li></ul></div>")
# Paragraphs as many editors on the web have them: a blank line is one step for the cursor, not two.
PARAS = page("Paragraphs", """<div id=t contenteditable><p><br></p></div><script>
document.execCommand('defaultParagraphSeparator', false, 'p')
t.onpaste = e => { e.preventDefault(); const parts = e.clipboardData.getData('text/plain').split(/\\n+/)
  parts.forEach((x, i) => { if (i) document.execCommand('insertParagraph'); document.execCommand('insertText', false, x) }) }</script>""")
BLUR = page("Blur", "<input id=t onblur=\"this.disabled = true\"><script>setInterval(() => document.title = 'Blur ' + t.disabled + ' ' + t.value, 50)</script>")
box = [sys.executable, here / "boxes.py"]
GTK = "import gi; gi.require_version('Gtk', '3.0')\nfrom gi.repository import Gtk\nw = Gtk.Window(); w.set_default_size(620, 300)\n"
pump(2)

# 1. Real programs, from the key to the text ----------------------------------------------------------------------------------
file = tmp / "box.txt"
round_trip("qt", [*box, "plain", file], 1.5, file.read_text)
if not only or "qt" in only:
    expect(a.store.history()[0]["text"] == NEW and a.store.db.execute("SELECT edited FROM history ORDER BY id DESC").fetchone()[0] == "1", "the history has the right version")
    expect("Kowalski" in [w["word"] for w in a.store.words()], "and LibreWispr has learned the word, as from the pen on Home")
    expect(a.store.personal().fix("ask kowalsky about it")[0] == "ask Kowalski about it", "so next time it's right")
round_trip("qt-line", [*box, "line", file], 1.5, file.read_text)
round_trip("gtk", ["xed"], 3)
has_gtk() and round_trip("gtk-entry", ["/usr/bin/python3", "-c", GTK + "w.add(Gtk.Entry()); w.show_all(); Gtk.main()"], 2)
round_trip("chrome", browser(AREA), 5)
round_trip("chrome-rich", browser(RICH), 5)
round_trip("firefox", ["firefox", "--no-remote", "--profile", tempfile.mkdtemp(dir=tmp), AREA], 9)
has_gtk("WebKit2", "4.1") and round_trip("webkit", ["/usr/bin/python3", "-c", GTK.replace("\nfrom gi.repository import Gtk", "; gi.require_version('WebKit2', '4.1')\nfrom gi.repository import Gtk, WebKit2")
                      + f"v = WebKit2.WebView(); w.add(v); w.show_all(); v.load_uri('{RICH}'); v.grab_focus(); Gtk.main()"], 5)
round_trip("writer", ["soffice", "--writer", "--norestore", "--nologo"], 14, there=False)
round_trip("cursor", ["cursor", "--no-sandbox", "--disable-gpu", "--user-data-dir", tempfile.mkdtemp(dir=tmp), "--extensions-dir", tempfile.mkdtemp(dir=tmp), "--wait", str(tmp / "note.txt")], 16, there=False)


# 2. Whatever else can happen, nothing else is touched ---------------------------------------------------------------------------
def case(name, kind="plain", cmd=None, wait=1.5, before="before ", words=OLD):
    """A box with the text typed into it, and the card not yet open."""
    if only and name not in only and "cases" not in only or cmd and not shutil.which(str(cmd[0])):
        return None
    file.write_text("")
    p = start(cmd or [*box, kind, file], wait)
    if before:
        typed(before)
    pump(0.2)
    dictate(words)
    return p


def untouched(name, was, read=file.read_text, new=NEW):
    settled()
    now = read()
    expect(now == was, f"{name}: the text is as it was: {now!r}" if now == was else f"{name}: was {was!r}, is {now!r}")
    expect(copied() == new and "opied" in " ".join(said()), f"{name}: the right version is on the clipboard, and LibreWispr says so: {said()}")


if p := case("typed-since"):
    typed("so")
    was = file.read_text()
    ask(), edit(NEW), key("Return", hold=0.05)
    untouched("typed since", was)
    stop(p)
if p := case("clicked-since"):
    w = a.engine.desktop.place(a.engine.desktop.focused()["window"])["rect"]
    xtest.fake_input(d, X.MotionNotify, x=w[0] + 60, y=w[1] + w[3] - 20)
    xtest.fake_input(d, X.ButtonPress, 1), xtest.fake_input(d, X.ButtonRelease, 1), d.sync()
    pump(0.3)
    was = file.read_text()
    ask(), edit(NEW), key("Return", hold=0.05)
    untouched("clicked since", was)
    stop(p)
if p := case("other-window"):
    was, second = file.read_text(), tmp / "second.txt"
    q = start([*box, "plain", second], 1.5)
    ask(), edit(NEW), key("Return", hold=0.05)
    untouched("another window came to the front", was)
    expect(not second.exists() or second.read_text() == "", "and nothing went into that one")
    stop(q), stop(p)
if p := case("clicked-meanwhile"):
    was = file.read_text()
    ask(), edit(NEW + " ")
    w = a.engine.desktop.place(a.fix._front["window"])["rect"]
    xtest.fake_input(d, X.MotionNotify, x=w[0] + 60, y=w[1] + w[3] - 20)
    xtest.fake_input(d, X.ButtonPress, 1), xtest.fake_input(d, X.ButtonRelease, 1), d.sync()
    pump(0.5)
    a.right.requestActivate(), a.engine.desktop.to_front(int(a.right.winId()))
    pump(1, lambda: a.fix.active)
    key("Return", hold=0.05)
    untouched("clicked into the app with the card open", was)
    stop(p)
for kind in ("corrects", "adds"):
    if p := case(kind, kind, words="Well, it's Kowalsky who asked."):
        pump(0.3)
        was = file.read_text()
        ask(), edit("Well, it's Kowalski who asked."), key("Return", hold=0.05)
        settled()
        if kind == "corrects":  # what it changed comes before the wrong word, so the end is still what was typed
            now = file.read_text()
            expect(now == was.replace("Kowalsky", "Kowalski"), f"an app that improves an earlier word keeps its version: {now!r}")
            stop(p)
            p = case(kind, kind, words="Ask Kowalsky, it's urgent.")
            was = file.read_text()
            ask(), edit("Ask Kowalski, it's urgent."), key("Return", hold=0.05)
            untouched("an app that improves what is typed", was, new="Ask Kowalski, it's urgent.")
        else:
            untouched("an app that adds a space", was, new="Well, it's Kowalski who asked.")
        typed("x")
        pump(0.2)
        expect(file.read_text().strip() == was.strip() + ("x" if kind == "corrects" else " x"), f"and the cursor is where it was: {file.read_text()!r}")
        stop(p)
if p := case("password", "password", before="secret"):
    was = file.read_text()
    ask(), edit(NEW), key("Return", hold=0.05)
    untouched("a password box", was)
    typed("x")
    pump(0.2)
    expect(file.read_text() == was + "x", "and nothing is highlighted in it")
    stop(p)
if p := case("closed"):
    ask(), edit(NEW)
    stop(p)
    key("Return", hold=0.05)
    settled()
    expect(copied() == NEW and "opied" in " ".join(said()), f"the window was closed meanwhile: {said()}")
if p := case("frozen"):
    was = file.read_text()
    ask(), edit(NEW)
    os.killpg(p.pid, signal.SIGSTOP)
    key("Return", hold=0.05)
    settled()
    os.killpg(p.pid, signal.SIGCONT)
    pump(0.6)
    typed("x")
    pump(0.3)
    expect(file.read_text() == was + "x" and copied() == NEW, f"an app that hangs: nothing is lost once it's back: {file.read_text()!r}")
    stop(p)
if p := case("right-to-left", words="שלום Kowalsky, מה שלומך?"):
    was = file.read_text()
    ask(), edit("שלום Kowalski, מה שלומך?"), key("Return", hold=0.05)
    untouched("right-to-left text", was, new="שלום Kowalski, מה שלומך?")
    stop(p)
if p := case("blur", cmd=browser(BLUR), wait=5):
    ask(), edit(NEW), key("Return", hold=0.05)
    settled()
    title = a.engine.desktop.focused()["title"]
    expect(NEW in title or OLD in title, f"a page that locks its box when the window loses the keyboard: nothing is lost: {title!r}, {said()}")  # Chrome fetches the clipboard all the same, so LibreWispr can't tell
    stop(p)
LONG = "Dear all,\n\nthe meeting is on Friday at 9:30. " + "Please bring your own notes, and read the plan before you come. " * 9 + "\n\nIt's about two things:\n- the roof;\n- the garden.\n\nPlease ask Kowalsky 🙂 who pays for it. Thanks, and see you then"
for name, cmd, read in (("long", None, file.read_text), ("long-page", browser(AREA), everything), ("long-paragraphs", browser(PARAS), everything), ("list", browser(LIST), everything)):
    words = LONG if name != "list" else "Buy nails\nask Kowalsky, then pay. "
    for new in (words.replace("Kowalsky", "Kowalski"), words.replace("Friday", "Thursday").replace("nails", "screws")):
        before = "" if name == "list" else "before "
        if p := case(name, cmd=cmd, wait=5 if cmd else 1.5, words=words.strip() if name != "list" else words, before=before):
            was = read()
            if cmd:  # looking at it has moved the cursor
                stop(p)
                p = case(name, cmd=cmd, wait=5, words=words, before=before)
            ask(), edit(new)
            begun = time.monotonic()
            key("Return", hold=0.05)
            settled()
            took, now, there = max(0, a.engine._caret.at - begun) if a.engine._caret else 0, read(), "Kowalski" in new
            want = was.replace("Kowalsky", "Kowalski") if there else was
            expect(now == want and (took or copied() == new.strip()), f"{name}, {len(words)} characters: {f'put right in {took:.1f} s' if took else 'only copied, because lines come after the wrong word'}" + ("" if now == want else f"\n     {was!r}\n     {now!r}"))
            expect(bool(took) is there, "as it should be")
            stop(p)
if (not only or {"cases", "gnome-terminal"} & set(only)) and Path("/usr/libexec/gnome-terminal-server").exists():
    start(["/usr/libexec/gnome-terminal-server"], 1)
for name, cmd in (("xterm", ["xterm", "-e"]), ("gnome-terminal", ["gnome-terminal", "--wait", "--"]), ("ghostty", ["ghostty", "--gtk-single-instance=false", "-e"]), ("unknown-terminal", ["xterm", "-class", "Something", "-name", "something", "-e"])):
    got = tmp / f"{name}.txt"
    if p := case(name, cmd=[*cmd, sys.executable, here / "ttybox.py", got], wait=4, before=""):
        was = got.with_name(got.name + ".raw").read_bytes() if got.exists() else b""
        ask(), edit(NEW), key("Return", hold=0.05)
        settled()
        now = got.with_name(got.name + ".raw").read_bytes() if got.exists() else b"?"
        expect(now == was and copied() == NEW, f"{name}: not one key arrives there: {now[len(was):]!r}; {said()}")
        stop(p)

# 3. Said into the card -----------------------------------------------------------------------------------------------------------------
if p := case("said"):
    n = len(a.store.history())
    ask(), key("Tab"), pump(0.1)
    dictate("Anna.")
    now = a.right.findChild(object, "edit").property("text")
    expect(now == "Please ask Anna about it." and len(a.store.history()) == n, f"what is said goes into the card, over the word that is marked: {now!r}")
    key("Return", hold=0.05)
    settled()
    expect(file.read_text() == "before Please ask Anna about it.", f"and from there to where it belongs: {file.read_text()!r}")
    stop(p)

if p := case("from-the-menu"):  # a click on the pill isn't a click in the text
    menu = a.pill.findChild(object, "menu")
    menu.open("")
    pump(0.6)
    from PySide6.QtCore import QPointF
    row = next(c for c in menu.findChildren(object) if c.property("text") == "Fix the last one" and c.property("glyph"))
    at = a.pill.position() + row.mapToScene(QPointF(60, 17)).toPoint()
    xtest.fake_input(d, X.MotionNotify, x=at.x(), y=at.y()), d.sync(), pump(0.2)
    xtest.fake_input(d, X.ButtonPress, 1), d.sync(), pump(0.05), xtest.fake_input(d, X.ButtonRelease, 1), d.sync()
    expect(pump(3, lambda: a.fix.active), "the pill's menu opens the card as well")
    edit(NEW), key("Return", hold=0.05)
    settled()
    expect(file.read_text() == "before " + NEW, f"and the text can still be put right in its place: {file.read_text()!r}")
    stop(p)

if p := case("cards"):  # one at a time above the pill
    from sotto import asking
    from sotto.recall import Answer
    replies = []

    def standing():
        return [n for n, w in (("agent", a.card), ("answer", a.answer_card), ("fix", a.right)) if w and w.isVisible()]
    a.cards.news({"event": "permission", "does": "run", "text": "rm -rf build", "name": "docs", "session": "s", "ask": "1", "pane": "p"}, replies.append)
    pump(1)
    expect(standing() == ["agent"], f"an agent asks: {standing()}")
    a.asking._card = asking.Asked("done", "Who has the key?", Answer("Who has the key?", "Mrs. Halloran.", True))
    a.asking.changed.emit(), pump(0.6)
    expect(standing() == ["answer"] and a.deck.waiting == "docs", f"an answer comes: {standing()}, and says who waits: {a.deck.waiting!r}")
    ask(), pump(0.6)
    expect(standing() == ["fix"], f"the key plus J: {standing()}")
    key("Escape", hold=0.05), pump(0.6)
    expect(standing() == ["answer"], f"afterwards the answer is back: {standing()}")
    ask(), pump(0.6)
    key("Return", "Control_R", "Alt_L", hold=0.05), pump(0.5)  # allows what is on an agent's card, if that is on the screen
    expect(replies == [], "what can't be seen can't be allowed")
    if a.fix.isOpen:
        key("Escape", hold=0.05)
    pump(0.6)
    expect(standing() == ["agent"], f"but whoever reaches for the agent's key gets its card next: {standing()}")
    a.cards.later(), pump(0.6)
    expect(standing() == ["answer"], f"and then the answer: {standing()}")
    a.asking.close(), pump(0.3)
    expect(standing() == [], "and then there's none")
    stop(p)

# 4. At the worst moment -------------------------------------------------------------------------------------------------------------------
if not only or "races" in only:
    rng, second, seen = random.Random(7), tmp / "second.txt", {"right": 0, "copied": 0}
    p = start([*box, "plain", file], 1.5)
    front = a.engine.desktop.focused()["window"]
    second.write_text("")
    q = start([*box, "plain", second], 1.5)
    other = a.engine.desktop.focused()["window"]
    lost = []
    for i in range(int(os.environ.get("ROUNDS", 40))):
        a.engine.desktop.to_front(front)
        pump(0.4)
        key("a", "Control_L"), key("BackSpace"), pump(0.15)
        typed("before ")
        dictate(OLD)
        if not ask():
            lost.append("no card")
            continue
        edit(NEW)
        second_was = second.read_text()
        key("Return")
        at = time.monotonic() + rng.uniform(0, 0.25)
        pump(1, lambda: time.monotonic() >= at)
        a.engine.desktop.to_front(other)  # another window comes to the front, just then
        settled()
        now, there = file.read_text(), second.read_text()
        seen["right" if now == "before " + NEW else "copied"] += 1
        if now not in ("before " + NEW, "before " + OLD) or there != second_was:
            lost.append((now, there))
        a.engine.desktop.to_front(front)
        pump(0.3)
        typed("x")  # nothing may still be highlighted
        pump(0.15)
        if file.read_text() != now + "x":
            lost.append(("highlighted", now, file.read_text()))
    expect(not lost, f"another window comes to the front at any moment, {sum(seen.values())} times: {seen}, lost: {lost}")
    stop(q), stop(p)

# 5. Somebody goes on typing at once, on a real keyboard: nested.sh hands.sh quiet.sh python fix.py hands --------------------------------
if os.environ.get("SOTTO_HANDS"):
    outer = display.Display(os.environ["SOTTO_HANDS"])

    def by_hand(ch):
        c = outer.keysym_to_keycode(XK.string_to_keysym(ch))
        xtest.fake_input(outer, X.KeyPress, c), outer.sync(), pump(0.02)
        xtest.fake_input(outer, X.KeyRelease, c), outer.sync()

    rng, seen, lost, late = random.Random(11), {}, [], []
    p = start([*box, "plain", file], 1.5)
    front = a.engine.desktop.focused()["window"]
    by_hand("q")
    pump(0.3)
    expect(file.read_text() == "q" and time.monotonic() - a.engine.keys.touched < 1, "keys pressed on the outer display look like those of a real keyboard")
    for i in range(int(os.environ.get("ROUNDS", 40))):
        a.engine.desktop.to_front(front)
        key("a", "Control_L"), key("BackSpace"), pump(0.15)
        typed("before ")
        dictate(OLD)
        if not ask():
            lost.append("no card")
            continue
        edit(NEW)
        key("Return", hold=0.07)  # as long as a finger takes
        wait = rng.uniform(0, float(os.environ.get("WITHIN", 0.3)))
        at = time.monotonic() + wait
        pump(1, lambda: time.monotonic() >= at)
        for ch in "xyz":
            by_hand(ch)
            pump(0.06)
        settled()
        now = file.read_text()
        good = {"before " + NEW + "xyz": "right", "before " + OLD + "xyz": "copied"}
        kind = good.get(now) or ("typed into the card" if now in ("before " + OLD, "before " + NEW) else "typed into the card, in part" if now.startswith(("before " + OLD, "before " + NEW)) and "xyz".endswith(now[len("before " + OLD):]) else "")
        seen[kind or "else"] = seen.get(kind or "else", 0) + 1
        if not kind:
            lost.append((round(wait * 1000), now, copied()[:60]))
    # Nobody can keep such a key back. So it has to be over quickly, only our own words may be hit, and they are on the clipboard.
    within, hit = float(os.environ.get("WITHIN", 0.3)), [x for x in lost if x != "no card"]
    window = len(hit) / max(1, sum(seen.values())) * within * 1000
    expect(window < 15, f"somebody types on, right after letting go of Enter: {seen}. The moment in which a key replaces what is highlighted takes about {window:.0f} ms")
    expect(all(now.startswith("before Please ask ") and "xyz" == "".join(c for c in now if c in "xyz")[-3:] and (there == NEW or "Kowalski about it." in now) for _, now, there in hit) and "no card" not in lost, f"and only our own words are hit, which are on the clipboard: {lost}")
    stop(p)

print(f"\n{len(failures)} failed" if failures else "\nall good", flush=True)
for p in list(running):
    stop(p)
a.engine.shutdown()
os._exit(bool(failures))
