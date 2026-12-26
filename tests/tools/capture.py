"""Capture, for real: a video in a window, the real keys, the outline, the sound, the notes. On a hidden display and with a sound system of its own:

  quiet.sh nested.sh python capture.py MODELS_FOLDER [lecture] [escape] [meeting] [offer] [over] [pick] [screen] [selection] [away] [screens]

Needs ffmpeg and ffplay. The model for notes is a stand-in (stand_in.py)."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

assert os.environ.get("SOTTO_QUIET"), "only inside quiet.sh: it makes a microphone, which has no business in the real sound system"
here = Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parent), str(here.parents[1])]
import stand_in  # noqa: E402  (starts Qt, off the screen)
import screens  # noqa: E402
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
import numpy as np  # noqa: E402
from Xlib import XK, X, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402
from Xlib.protocol import event  # noqa: E402

from sotto import shared  # noqa: E402

wanted = sys.argv[2:] or ["lecture", "escape", "meeting", "offer", "over", "pick", "screen", "selection", "away", "screens"]
tmp = Path(tempfile.mkdtemp(prefix="sotto-capture-"))
shots = Path(os.environ.get("SOTTO_SHOTS", tmp / "shots"))
shots.mkdir(parents=True, exist_ok=True)
docs = tmp / "docs"
env = {**os.environ, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1",
       "QT_QPA_PLATFORM": "xcb", "SDL_VIDEODRIVER": "x11", "SDL_AUDIODRIVER": "pulseaudio", "SDL_RENDER_DRIVER": "software"}
url = f"http://127.0.0.1:{stand_in.start()}/v1"
speech = [here.parent / "data/speech.wav", here.parent / "data/code.wav"]
SLIDE_S = 9
(tmp / "sotto").mkdir()


def configure(**more):
    (tmp / "sotto/config.json").write_text(json.dumps({
        "setup_done": True, "sound": "off", "language": "en", "stt_source": "builtin", "stt_local": os.environ.get("SOTTO_TEST_MODEL", "parakeet-small"), "cleanup": False, "learn": False, "name": "Sam",
        "llm_source": "server", "llm_url": url, "llm_model": "stand-in", "capture_folder": str(docs), "hotkey": "Control_R", "theme": os.environ.get("SOTTO_TEST_THEME", "light"),
        "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'mic.pcm'}", **more}))


def silence(seconds):
    return b"\0" * (int(seconds * 16000) * 2)


def pcm(path):
    with wave.open(str(path)) as f:
        return f.readframes(f.getnframes())


# The film: four slides with a "camera" in the corner, and somebody talking.
said = (silence(1) + pcm(speech[0]) + silence(1.2) + pcm(speech[1]) + silence(1.2)) * 3
(tmp / "film.pcm").write_bytes(said)
(tmp / "mic.pcm").write_bytes(silence(8) + pcm(speech[1]))
for n in range(4):
    for t in range(3):
        im = QImage(1280, 720, QImage.Format.Format_RGB32)
        p = QPainter(im)
        screens.slide(p, QRect(0, 0, 1280, 720), n)
        screens.face(p, QRect(1080, 560, 180, 140), n, t)
        p.end()
        im.save(str(tmp / f"s{n}-{t}.png"))
(tmp / "film.txt").write_text("".join(f"file 's{n}-{t % 3}.png'\nduration 0.5\n" for n in range(4) for t in range(SLIDE_S * 2)) + "file 's3-0.png'\n")
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-i", tmp / "film.txt", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", tmp / "film.pcm",
                "-r", "10", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", str(4 * SLIDE_S), tmp / "film.mp4"], check=True)

d = display.Display()
root = d.screen().root
failures = []


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)
    return ok


def wait(cond, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := cond():
            return got
        time.sleep(0.05)
    return cond()


def key(name, down):
    xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, d.keysym_to_keycode(XK.string_to_keysym(name)))
    d.sync()


def tap(name):
    key(name, True)
    time.sleep(0.05)
    key(name, False)


def move(letter="n", shift=False):
    """Hold the dictation key and press N, or with Shift, to choose."""
    key("Control_R", True)
    time.sleep(0.12)
    if shift:
        key("Shift_L", True)
        time.sleep(0.05)
    tap(letter)
    time.sleep(0.05)
    if shift:
        key("Shift_L", False)
    key("Control_R", False)


def pointer(x, y):
    xtest.fake_input(d, X.MotionNotify, x=int(x), y=int(y))
    d.sync()


def click(button=1):
    for what in (X.ButtonPress, X.ButtonRelease):
        xtest.fake_input(d, what, button)
        d.sync()
        time.sleep(0.05)


def drag(a, b):
    pointer(*a)
    time.sleep(0.1)
    xtest.fake_input(d, X.ButtonPress, 1)
    for i in range(1, 9):
        pointer(a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8)
        time.sleep(0.03)


def plain(title, x, y, wide, high, program="zoom"):
    """A window that notices every click and key it gets."""
    w = root.create_window(x, y, wide, high, 0, d.screen().root_depth, X.InputOutput, X.CopyFromParent, background_pixel=0x3A5A40,
                           event_mask=X.ButtonPressMask | X.ButtonReleaseMask | X.KeyPressMask)
    w.set_wm_name(title)
    w.set_wm_class(program, program)
    w.map()
    d.sync()
    wait(lambda: named(title), 5)
    w.configure(x=x, y=y)
    d.sync()
    time.sleep(0.5)
    return w


MODIFIERS = {d.keysym_to_keycode(XK.string_to_keysym(k)) for k in ("Control_R", "Shift_L")}  # these are never kept from anybody


def noticed():
    """What the windows made by plain() got since the last time: clicks, and keys other than Ctrl and Shift."""
    d.sync()
    got = [d.next_event() for _ in range(d.pending_events())]
    return [type(e).__name__ for e in got if e.type in (X.ButtonPress, X.ButtonRelease) or e.type == X.KeyPress and e.detail not in MODIFIERS]


def covers():
    return named("Click a window to take notes of it")


def tree(w=None):
    try:
        inside = (w or root).query_tree().children
    except Exception:  # closed meanwhile
        return
    for c in inside:
        yield c
        yield from tree(c)


def named(name, shown=True):
    out = []
    for w in tree():
        try:
            if (w.get_wm_name() or "") == name and (not shown or w.get_attributes().map_state == X.IsViewable):
                out.append(w)
        except Exception:
            continue
    return out


def place(w):
    g, at = w.get_geometry(), root.translate_coords(w, 0, 0)
    return at.x, at.y, g.width, g.height


def with_frame(w):
    x, y, a, b = place(w)
    p = w.get_full_property(d.intern_atom("_NET_FRAME_EXTENTS"), X.AnyPropertyType)
    left, right, top, bottom = p.value if p else (0, 0, 0, 0)
    return x - left, y - top, a + left + right, b + top + bottom


def outline():
    """The frame that the four sides make, or None."""
    sides = [place(w) for w in named("LibreWispr outline")]
    if len(sides) != 4:
        return None
    x, y = min(s[0] for s in sides), min(s[1] for s in sides)
    return x, y, max(s[0] + s[2] for s in sides) - x, max(s[1] + s[3] for s in sides) - y


def around(w):
    x, y, a, b = with_frame(w)
    return x - 3, y - 3, a + 6, b + 6


def shoot(name):
    subprocess.run(["import", "-window", "root", str(shots / f"{name}.png")], stderr=subprocess.DEVNULL)
    return QImage(str(shots / f"{name}.png"))


def ask_wm(w, what, *data):
    e = event.ClientMessage(window=w, client_type=d.intern_atom(what), data=(32, [*data, 0, 0, 0, 0, 0][:5]))
    root.send_event(e, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
    d.sync()


def activate(w):
    ask_wm(w, "_NET_ACTIVE_WINDOW", 2, X.CurrentTime)


def film(title, loop=1):
    p = subprocess.Popen(["ffplay", "-loglevel", "quiet", "-autoexit", "-loop", str(loop), "-window_title", title, "-x", "800", "-y", "450", "-left", "300", "-top", "160", tmp / "film.mp4"], env=env)
    w = wait(lambda: named(title), 10)
    if not w:
        raise SystemExit("the film didn't open")
    time.sleep(0.8)
    activate(w[0])
    time.sleep(0.3)
    return p, w[0]


def sotto(*a):
    r = subprocess.run([Path(sys.executable).parent / "sotto", *a], env=env, capture_output=True, text=True, cwd=tmp, timeout=30, stdin=subprocess.DEVNULL)
    return (r.stdout + r.stderr).strip()


def run(**config):
    configure(**config)
    p = subprocess.Popen([Path(sys.executable).parent / "sotto", "run", "--hidden"], env=env, stderr=open(tmp / "log", "a"), stdout=subprocess.DEVNULL)
    expect(wait(lambda: named("LibreWispr pill", False), 60), "LibreWispr is running")
    time.sleep(1.5)
    return p


def end(p):
    p.terminate()
    p.wait(15)


def written(before):
    """The new file with notes in it."""
    return wait(lambda: next((f for f in docs.glob("*.md") if f not in before and "## Notes" in f.read_text()), None), 60)


def files():
    return set(docs.glob("*.md")) if docs.exists() else set()


def log():
    return (tmp / "log").read_text()


def cost(p, seconds):
    """Processor time and memory of the app itself, without the speech model's process."""
    ticks = lambda: sum(map(int, Path(f"/proc/{p.pid}/stat").read_text().rsplit(")", 1)[1].split()[11:13]))  # noqa: E731
    a = ticks()
    time.sleep(seconds)
    used = (ticks() - a) / os.sysconf("SC_CLK_TCK") / seconds * 100
    return used, int(re.search(r"Pss:\s+(\d+)", Path(f"/proc/{p.pid}/smaps_rollup").read_text())[1]) / 1024


# Another app that plays something else all the time. It must not get into the notes of the film.
(tmp / "other.wav").write_bytes(b"")
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=700:duration=60", str(tmp / "other.wav")], check=True)
other = subprocess.Popen(["paplay", "--client-name=Music", str(tmp / "other.wav")])

if "lecture" in wanted:
    print("--- a lecture video, the first time")
    app = run()
    before = cost(app, 3)
    player, w = film("CPU scheduling, lecture 7", loop=3)
    move()
    card = wait(lambda: named("Take notes of a window"), 5)
    expect(card, "the first time, the card appears")
    time.sleep(0.8)
    shoot("card-lecture")
    expect(not outline(), "and nothing is looked at yet")
    tap("Return")
    begun = time.monotonic()
    expect(wait(outline, 3), f"Enter starts it, and the outline is there ({(time.monotonic() - begun) * 1000:.0f} ms)")
    expect(wait(lambda: outline() == around(w), 1), f"around the window: {outline()}, window {with_frame(w)}")
    expect(wait(lambda: not named("Take notes of a window"), 2), "the card is gone")
    time.sleep(1)
    picture = shoot("outline")
    x, y, a, b = outline()
    colours = {picture.pixelColor(*p).name() for p in ((x + 1, y + b // 2), (x + a - 2, y + b // 2), (x + 60, y + 1), (x + a // 2, y + b - 2))}
    expect(colours == {"#f2b93b"}, f"all four sides are gold: {colours}")
    focus = d.get_input_focus().focus
    late = []
    for i in range(12):  # drag it about
        w.configure(x=300 + i * 17, y=160 + i * 9)
        d.sync()
        t = time.monotonic()
        wait(lambda: outline() == around(w), 1)
        late.append((time.monotonic() - t) * 1000)
    expect(outline() == around(w), f"it follows the window when that moves (at most {max(late):.0f} ms behind)")
    w.configure(width=900, height=520)
    d.sync()
    expect(wait(lambda: outline() == around(w), 1), f"and when it changes its size: {outline()}")
    at_rest = cost(app, 5)
    print(f"     idle: {before[0]:.1f} % of one processor, {before[1]:.0f} MB; while capturing: {at_rest[0]:.1f} %, {at_rest[1]:.0f} MB")
    cover = subprocess.Popen([sys.executable, here / "textbox.py", str(tmp / "box.txt")], env=env)
    box = wait(lambda: named("Untitled document") or named("Untitled document — textbox.py"), 10)
    if box:
        box[0].configure(x=420, y=260)
        d.sync()
        time.sleep(1)
    shoot("covered")
    expect(outline() == around(w), "it stays when another window lies on top")
    ask_wm(w, "WM_CHANGE_STATE", 3)
    expect(wait(lambda: not outline(), 2), "minimised: no outline")
    ask_wm(w, "_NET_ACTIVE_WINDOW", 2, X.CurrentTime)
    expect(wait(lambda: outline() == around(w), 3), "back again: there it is")
    time.sleep(0.5)
    cover.kill()
    env["DISPLAY"] = os.environ["DISPLAY"]
    ask_wm(w, "_NET_WM_STATE", 1, d.intern_atom("_NET_WM_STATE_MAXIMIZED_VERT"), d.intern_atom("_NET_WM_STATE_MAXIMIZED_HORZ"))
    time.sleep(1.2)
    x, y, a, b = outline() or (0, 0, 0, 0)
    screen = d.screen()
    expect(x >= 0 and y >= 0 and x + a <= screen.width_in_pixels and y + b <= screen.height_in_pixels and a > 900, f"maximised, it stays on the screen: {(x, y, a, b)}")
    shoot("maximised")
    ask_wm(w, "_NET_WM_STATE", 0, d.intern_atom("_NET_WM_STATE_MAXIMIZED_VERT"), d.intern_atom("_NET_WM_STATE_MAXIMIZED_HORZ"))
    expect(wait(lambda: outline() == around(w), 2), "and back")
    file = wait(lambda: next(iter(docs.glob("*.md")), None), 5)
    expect(file and "CPU scheduling, lecture 7" in file.name, f"the file is named after the window: {file and file.name}")
    expect(wait(lambda: "report" in file.read_text().lower(), 40), "the film's sound arrives in the file as text")
    time.sleep(max(0.0, 58 - (time.monotonic() - begun)))  # once more from the start, because the window was covered for a while
    move()
    stopped = time.monotonic()
    expect(wait(lambda: not outline(), 2), f"the same keys end it, and the outline is gone ({(time.monotonic() - stopped) * 1000:.0f} ms)")
    expect(wait(lambda: "## Notes" in file.read_text(), 60), f"the notes are there {time.monotonic() - stopped:.0f} s later")
    time.sleep(1)
    shoot("done")
    body = file.read_text()
    pictures = sorted((tmp / "docs").glob("* slides/*.jpg"))
    seen = [stand_in.which(p.read_bytes()) for p in pictures]
    expect(len(seen) >= 4 and sorted({s for s in seen if s is not None}) == [0, 1, 2, 3] and len(seen) == len(set(seen)), f"each slide is there once: {[(p.name, s) for p, s in zip(pictures, seen)]}")

    def gold(p):  # any of the outline in it?
        a = shared.pixels(QImage(str(p)), 1)  # blue, green, red
        return float((np.abs(a - np.array([0x3B, 0xB9, 0xF2])).sum(2) < 40).mean())
    expect(all(gold(p) < 0.0005 for p in pictures), "and the outline is in none of the pictures")
    kept = sorted((tmp / "sotto/recordings").glob("*/slides/*.jpg"))
    print("     kept in LibreWispr:", [(p.name, stand_in.which(p.read_bytes()), QImage(str(p)).size().toTuple()) for p in kept])
    expect("![Slide at" in body.split("## Transcript")[0], "the slides are with their topics in the notes")
    print(body[:2600])
    sotto("show")
    time.sleep(1)
    shoot("window")
    player.kill()
    end(app)

if "escape" in wanted:
    print("--- a second time, and Escape")
    app = run(capture_known=["lecture", "meeting"])
    player, w = film("Rivers and rocks")
    before = files()
    begun = time.monotonic()
    move()
    expect(wait(outline, 3) and not named("Take notes of a window"), f"known already: it starts at once ({(time.monotonic() - begun) * 1000:.0f} ms from the first key)")
    time.sleep(1.5)
    tap("Escape")
    expect(wait(lambda: not outline(), 2), "Escape in the first seconds ends it")
    time.sleep(1.5)
    shoot("thrown-away")
    expect("Thrown away" in log() and files() == before, "says so, and leaves no file behind")
    expect("Rivers" in sotto("capture", "rivers") and wait(outline, 3), "`librewispr capture rivers` starts it from a terminal")
    expect(sotto("capture") == "Stopped" and wait(lambda: not outline(), 3), "and `librewispr capture` ends it")
    expect("no window" in sotto("capture", "nonsense"), "a window that isn't there is said so")
    subprocess.run([Path(sys.executable).parent / "sotto", "record"], env=env, timeout=10)
    time.sleep(8.3)  # somebody talks from here on
    print("     for comparison, an ordinary recording: %.1f %% of one processor, %.0f MB" % cost(app, 3.5))
    subprocess.run([Path(sys.executable).parent / "sotto", "record"], env=env, timeout=10)
    time.sleep(1)
    player.kill()
    end(app)

if "meeting" in wanted:
    print("--- a call")
    app = run(capture_known=["lecture"])
    player, w = film("Zoom Meeting")
    move()
    expect(wait(lambda: named("Take notes of a window"), 5), "the first call: the card appears once more")
    time.sleep(0.8)
    shoot("card-meeting")
    tap("Return")
    expect(wait(outline, 3), "and it starts")
    time.sleep(24)
    shoot("meeting")
    player.kill()
    expect(wait(lambda: not outline(), 2), "the window closes, the outline goes with it")
    expect(wait(lambda: "The window was closed" in log(), 10), "and the capture ends by itself")
    file = next((f for f in docs.glob("*Zoom call.md")), None)
    expect(file and wait(lambda: "## Notes" in file.read_text(), 60), f"notes of the call: {file and file.name}")
    text = file.read_text().lower() if file else ""
    expect("report" in text and ("function" in text or "code" in text or "test" in text), "with both sides in it")
    print(file and file.read_text()[:1500])
    end(app)

if "offer" in wanted:
    print("--- an offer when a call starts")
    app = run(capture_known=["lecture", "meeting"], offer_calls=True)
    player, w = film("Zoom Meeting")
    time.sleep(7)
    expect("Take notes of this call?" not in log().split("offer_mark")[-1], "a window alone is no call")
    mic = subprocess.Popen(["parecord", "--client-name=Zoom", "--device=@DEFAULT_MONITOR@", str(tmp / "call.wav")])
    if not wait(lambda: "Take notes of this call?" in log(), 3):
        mic.kill()  # a monitor isn't a microphone: make one
        subprocess.run(["pactl", "load-module", "module-virtual-source", "source_name=sotto_mic", "master=sotto_test.monitor"], capture_output=True)
        mic = subprocess.Popen(["parecord", "--client-name=Zoom", "--device=sotto_mic", str(tmp / "call.wav")])
    expect(wait(lambda: "Take notes of this call?" in log(), 12), "with the microphone in use, the pill asks")
    time.sleep(0.5)
    shoot("offer")
    expect(not outline(), "and nothing starts by itself")
    time.sleep(12)
    expect(log().count("Take notes of this call?") == 1, "it asks once")
    mic.kill()
    player.kill()
    end(app)

if "over" in wanted:
    print("--- a call in a browser ends, and its window stays")
    app = run(capture_known=["lecture", "meeting"])
    page = plain("Meet - Planning - Google Chrome", 60, 90, 620, 400, "google-chrome")
    activate(page)
    subprocess.run(["pactl", "load-module", "module-virtual-source", "source_name=sotto_mic", "master=sotto_test.monitor"], capture_output=True)
    mic = subprocess.Popen(["parecord", "--client-name=Chrome", "--device=sotto_mic", str(tmp / "call.wav")])
    time.sleep(0.5)
    before = set(docs.glob("*.md")) if docs.exists() else set()
    move()
    expect(wait(outline, 3), "notes of the call")
    time.sleep(6)
    key("Control_R", True)  # the microphone of the notes hears somebody from the eighth second on. All of that is a dictation
    time.sleep(2 + len(pcm(speech[1])) / 32000 + 1)
    key("Control_R", False)
    page.set_wm_name("Inbox - Mail - Google Chrome")
    d.sync()
    time.sleep(24)
    expect("call seems to be over" not in log(), "another tab, but the microphone is in use: they go on")
    mic.kill()
    expect(wait(lambda: "The call seems to be over" in log(), 27), "both are gone: the pill says so")
    time.sleep(0.6)
    shoot("over")
    expect(wait(lambda: "The call is over" in log(), 18), "and they end by themselves")
    expect(not outline(), "the outline is gone")
    file = next(iter(set(docs.glob("*.md")) - before), None)
    text = file.read_text().lower() if file else ""
    expect(file and not any(word in text for word in ("function", "code", "test")), f"what was dictated meanwhile isn't in the notes: {text[-300:]!r}")
    page.destroy()
    d.sync()
    end(app)

if "pick" in wanted:
    print("--- choosing a window")
    app = run(capture_known=["lecture", "meeting"])
    call = plain("Zoom Meeting", 60, 90, 620, 400)
    player, w = film("Rivers and rocks", loop=0)
    w.configure(x=690, y=330)
    d.sync()
    time.sleep(0.5)
    noticed()
    move(shift=True)
    expect(wait(covers, 3), "the keys with Shift open pick mode")
    x, y, a, b = with_frame(w)
    pointer(x + a // 2, y + b // 2)
    time.sleep(0.4)
    shoot("pick-window")
    x, y, a, b = with_frame(call)
    pointer(x + 80, y + 120)
    time.sleep(0.03)
    shoot("pick-moving")
    time.sleep(0.4)
    picture = shoot("pick-call")
    edge = {picture.pixelColor(*p).name() for p in ((x - 2, y + b // 2), (x + a + 1, y + b // 2), (x + 60, y + b + 1))}
    expect(edge == {"#f2b93b"}, f"the window under the pointer has the outline: {edge}")
    expect(not outline(), "but nothing is captured yet")
    pointer(5, 5)
    time.sleep(0.4)
    tap("Tab")
    time.sleep(0.3)
    shoot("pick-tab")
    tap("Escape")
    expect(wait(lambda: not covers(), 2), "Escape leaves")
    time.sleep(0.3)
    move(shift=True)
    wait(covers, 3)
    time.sleep(0.3)
    pointer(x + 80, y + 120)
    time.sleep(0.2)
    click(3)
    expect(wait(lambda: not covers(), 2) and not outline(), "so does a right click")
    move(shift=True)
    wait(covers, 3)
    pointer(x + 80, y + 120)
    time.sleep(0.4)
    click()
    expect(wait(lambda: not covers() and outline() == around(call), 2), f"a click starts it, and the outline stays there: {outline()}")
    time.sleep(0.6)
    got = noticed()
    expect(not got, f"the window underneath noticed nothing: {got}")
    shoot("picked")
    expect("Taking notes of" in log(), "and the pill says so")
    move()
    expect(wait(lambda: not outline(), 3), "and it ends")
    move(shift=True)
    wait(covers, 3)
    pointer(5, 5)
    time.sleep(0.6)
    for _ in range(4):  # by keyboard alone
        tap("Tab")
        time.sleep(0.25)
        if picture := shoot("pick-keys"):
            x, y, a, b = with_frame(w)
            if picture.pixelColor(x - 2, y + b // 2).name() == "#f2b93b":
                break
    tap("Return")
    expect(wait(lambda: outline() == around(w), 3), "Tab and Enter choose one too")
    move()
    wait(lambda: not outline(), 3)
    call.destroy()
    d.sync()
    player.kill()
    end(app)

if "screen" in wanted:
    before = files()
    print("--- the whole screen")
    app = run(capture_known=["lecture", "meeting"])
    player, w = film("Rivers and rocks", loop=2)
    ask_wm(w, "_NET_WM_STATE", 1, d.intern_atom("_NET_WM_STATE_FULLSCREEN"))
    time.sleep(1)
    move(shift=True)
    wait(covers, 3)
    time.sleep(0.5)
    tap("1")
    time.sleep(0.4)
    shoot("pick-screen")
    tap("Return")
    screen = (0, 0, d.screen().width_in_pixels, d.screen().height_in_pixels)
    expect(wait(lambda: outline() == screen, 3), f"1 and Enter take the whole screen: {outline()}")
    begun = time.monotonic()
    time.sleep(2)
    shoot("screen")
    time.sleep(max(0, 46 - (time.monotonic() - begun)))  # a little more than the whole film
    move()
    file = written(before)
    expect(file and "Screen" in file.name, f"its notes: {file and file.name}")
    pictures = sorted((docs / f"{file.stem} slides").glob("*.jpg")) if file else []
    seen = [stand_in.which(p.read_bytes()) for p in pictures]
    expect(sorted({s for s in seen if s is not None}) == [0, 1, 2, 3] and len(seen) == len(set(seen)), f"each slide once: {[(p.name, s) for p, s in zip(pictures, seen)]}")
    ours = [float((np.abs(shared.pixels(QImage(str(p)), 1) - np.array([0x3B, 0xB9, 0xF2])).sum(2) < 40).mean()) for p in pictures]
    expect(max(ours, default=1) < 0.0005, f"without the outline: {ours}")
    if pictures:
        shutil.copy(pictures[0], shots / "screen-slide.jpg")
    player.kill()
    end(app)

if "selection" in wanted:
    before = files()
    print("--- a part of the screen")
    app = run(capture_known=["lecture", "meeting"])
    player, w = film("Rivers and rocks", loop=2)
    x, y, a, b = place(w)
    move(shift=True)
    wait(covers, 3)
    time.sleep(0.5)
    tap("3")
    drag((x + 10, y + 8), (x + a - 10, y + b - 8))
    time.sleep(0.2)
    shoot("pick-selection")
    xtest.fake_input(d, X.ButtonRelease, 1)
    d.sync()
    want = (x + 7, y + 5, a - 14, b - 10)
    expect(wait(lambda: outline() and max(abs(p - q) for p, q in zip(outline(), want)) <= 1, 3), f"a dragged rectangle keeps its outline: {outline()}, wanted {want}")
    begun = time.monotonic()
    time.sleep(2)
    shoot("selection")
    time.sleep(max(0, 46 - (time.monotonic() - begun)))  # a little more than the whole film
    streams = [x for x in json.loads(subprocess.run(["pactl", "-f", "json", "list", "source-outputs"], capture_output=True, text=True).stdout) if x["properties"].get("application.name") == "LibreWispr"]
    print("     recorded:", [(x.get("source"), x["properties"].get("application.name"), x["properties"].get("media.name")) for x in streams])
    expect(len(streams) == 1 and "all sound" not in str([x.get_wm_name() for x in named("LibreWispr is taking notes")]), "only the sound of the app below it is recorded")
    move()
    file = written(before)
    pictures = sorted((docs / f"{file.stem} slides").glob("*.jpg")) if file else []
    seen = [stand_in.which(p.read_bytes()) for p in pictures]
    expect(sorted({s for s in seen if s is not None}) == [0, 1, 2, 3] and len(seen) == len(set(seen)), f"each slide once: {[(p.name, s) for p, s in zip(pictures, seen)]}")
    player.kill()
    end(app)

if "away" in wanted:
    before = files()
    print("--- on another workspace, with all sound")
    ask_wm(root, "_NET_NUMBER_OF_DESKTOPS", 3)
    app = run(capture_known=["lecture", "meeting"], capture={"lecture": {"screen": True, "sound": True, "voice": False, "everything": True}})
    player, w = film("Rivers and rocks", loop=4)
    move()
    expect(wait(outline, 3), "it starts")
    time.sleep(3)
    kept = lambda: [stand_in.which(p.read_bytes()) for p in sorted((tmp / "sotto/recordings").glob("*/slides/*.jpg"), key=lambda p: (int(p.parts[-3]), p.name)) if int(p.parts[-3]) == max(int(q.parts[-3]) for q in (tmp / "sotto/recordings").glob("*/slides/*.jpg"))]  # noqa: E731
    was = len(kept())
    ask_wm(root, "_NET_CURRENT_DESKTOP", 1)
    expect(wait(lambda: not outline(), 3), "the outline stays with the window, so it's gone here")
    calls = plain("My bank", 200, 200, 700, 400)
    time.sleep(SLIDE_S * 2 + 2)
    shoot("away")
    drawn = d.create_resource_object("window", w.id).get_attributes().map_state == X.IsViewable
    print(f"     this window manager {'still draws' if drawn else 'puts away'} windows elsewhere; slides before {was}, now {kept()}")
    expect(len(kept()) >= was + 2 if drawn else len(kept()) == was, "slides go on where the window is still drawn")
    streams = [x for x in json.loads(subprocess.run(["pactl", "-f", "json", "list", "source-outputs"], capture_output=True, text=True).stdout) if x["properties"].get("application.name") == "LibreWispr"]
    expect(len(streams) == 1, f"one sound is recorded, that of everything: {[x['properties'].get('media.name') for x in streams]}")
    ask_wm(root, "_NET_CURRENT_DESKTOP", 0)
    expect(wait(lambda: outline() == around(w), 3), "back again: the outline is there")
    time.sleep(SLIDE_S * 4)
    expect(sorted(kept()) == [0, 1, 2, 3], f"each slide once, and nothing of the other window: {kept()}")
    move()
    file = written(before)
    expect(file and "report" in file.read_text().lower(), "with its sound")
    calls.destroy()
    d.sync()
    player.kill()
    end(app)

if "screens" in wanted:
    print("--- two screens, the right one twice as sharp")
    wide, high = d.screen().width_in_pixels, d.screen().height_in_pixels
    half = wide // 2
    for name, x in (("LEFT", 0), ("RIGHT", half)):
        subprocess.run(["xrandr", "--setmonitor", name, f"{half}/300x{high}/200+{x}+0", "none"], check=True)
    env["QT_SCREEN_SCALE_FACTORS"] = "LEFT=1;RIGHT=2"
    app = run(capture_known=["lecture", "meeting"])
    left, right = plain("Zoom Meeting", 40, 90, 480, 360), plain("Notes of the call", half + 60, 160, 560, 380)
    for w in (left, right):
        move(shift=True)
        expect(wait(lambda: len(covers()) >= 2, 3), f"both screens are covered: {[place(c) for c in covers()]}")
        x, y, a, b = with_frame(w)
        pointer(x + a // 2, y + b // 2)
        time.sleep(0.5)
        shoot(f"screens-{'left' if w is left else 'right'}")
        click()
        thick = 3 if w is left else 6
        want = (x - thick, y - thick, a + 2 * thick, b + 2 * thick)
        expect(wait(lambda: outline() and max(abs(p - q) for p, q in zip(outline(), want)) <= 1, 3), f"the outline is around it: {outline()}, wanted {want}")
        time.sleep(0.5)
        shoot(f"screens-{'left' if w is left else 'right'}-on")
        if w is left:
            left.configure(x=half + 100, y=300)  # over to the other screen
            d.sync()
            time.sleep(0.4)
            x, y, a, b = with_frame(left)
            want2 = (x - 6, y - 6, a + 12, b + 12)
            expect(wait(lambda: outline() and max(abs(p - q) for p, q in zip(outline(), want2)) <= 1, 3), f"and follows it to the sharp screen: {outline()}, wanted {want2}")
            time.sleep(0.3)
            shoot("screens-moved")
        move()
        wait(lambda: not outline(), 3)
        time.sleep(0.5)
    for w in (left, right):
        w.destroy()
    d.sync()
    end(app)
    env.pop("QT_SCREEN_SCALE_FACTORS")
    for name in ("LEFT", "RIGHT"):
        subprocess.run(["xrandr", "--delmonitor", name])

other.kill()
if failures:  # what the app had to say, without the keys
    print("\n".join(line for line in log().splitlines() if " key " not in line and "portal" not in line)[-6000:])
print(f"{len(failures)} failures: {failures}" if failures else "all good", tmp)
if not failures and "KEEP" not in os.environ:
    shutil.rmtree(tmp, ignore_errors=True)
os._exit(bool(failures))
