"""A made-up computer for the real engine: clock, timers, clipboard, programs, and somebody who works at it. Time is made up as well, so a day of ten seconds
takes a few thousandths of one, and the same number always gives the same day. day(monkeypatch, 7, {"windows"}) says what went wrong in day 7."""
import heapq
import itertools
import random
import re
import time
from contextlib import nullcontext

from PySide6.QtCore import QMimeData
from PySide6.QtGui import QClipboard

from sotto import config, engine, picture

real = time.monotonic


class Clock:
    def __init__(self, seed):
        self.now, self.jobs, self.count, self.dice = 1000.0, [], itertools.count(), random.Random(seed)
        self.monotonic, self.time = lambda: self.now, lambda: 1.8e9 + self.now

    def __getattr__(self, name):
        return getattr(time, name)

    def after(self, seconds, do):
        job = [self.now + max(0, seconds), next(self.count), do]
        heapq.heappush(self.jobs, job)
        return job

    def run(self, seconds):
        end = self.now + seconds
        while self.jobs and self.jobs[0][0] <= end:
            at, _, do = heapq.heappop(self.jobs)
            self.now = max(self.now, at) + 0.0001
            if do:
                do()
        self.now = end


class Bell:
    def __init__(self):
        self.to = []

    def connect(self, do):
        self.to.append(do)

    def emit(self):
        for do in list(self.to):
            do()


class Board:
    """The clipboard, as Qt shows it on X11."""
    Mode = QClipboard.Mode

    def __init__(self):
        self.on, self.ours, self.changes, self.dataChanged, self.selectionChanged = {m: QMimeData() for m in self.Mode}, False, 0, Bell(), Bell()

    def setMimeData(self, data, mode=QClipboard.Mode.Clipboard, ours=True):
        self.on[mode] = data
        if mode == self.Mode.Clipboard:
            self.ours, self.changes = ours, self.changes + 1
            self.dataChanged.emit()

    def mimeData(self, mode=QClipboard.Mode.Clipboard):
        return self.on[mode]

    def text(self, mode=QClipboard.Mode.Clipboard):
        return self.on[mode].text()

    def clear(self):
        self.setMimeData(QMimeData())

    def ownsClipboard(self):
        return self.ours


class Program:
    """A window with a text box. It deals with what comes one after the other, and with nothing at all while it stands still."""

    def __init__(self, clock, board, window, **target):
        self.clock, self.board, self.got, self.still, self.free, self.refused = clock, board, "", [], 0.0, False
        self.target = {"class": f"program {window}", "title": "", "terminal": False, "window": window, "pid": 0, **target}

    def soon(self, do, seconds=0.002):
        at = max(self.free, self.clock.now + seconds)
        self.free = next((b for a, b in self.still if a <= at < b), at)
        self.clock.after(self.free - self.clock.now, do)

    def fetch(self, known):
        """Qt refuses what is asked for if we have put something else there since the keys. Ghostty then crashes with the next paste."""
        if self.board.ours and self.board.changes != known:
            self.refused = True
        else:
            self.got += self.board.text()


class Desk:
    def __init__(self, clock, board):
        self.clock, self.board, self.programs, self.front, self.held, self.awake = clock, board, {}, None, set(), set()

    def focused(self):
        return dict(self.programs[self.front].target)

    def read_clipboard(self, found, until, which="CLIPBOARD"):
        pass

    def ping(self, target):
        came, program = [0.0], self.programs[target["window"]]
        program.soon(lambda: came.__setitem__(0, self.clock.now))
        return lambda last=False: came[0] and (self.awake.add(target["class"]), came[0])[1]

    def answers(self, target):
        return target["class"] in self.awake

    def silent(self, target):
        return False

    def modifiers_down(self):
        return bool(self.held)

    def shift_down(self):
        return False

    def key_down(self, _):
        return False

    def clicked(self):
        return False

    def clipboard_serial(self):
        return 0

    def paste(self, target):
        if not self.held:  # with Shift, it's another shortcut
            program, known = self.programs[self.front], self.board.changes
            program.soon(lambda: program.fetch(known))

    def press_enter(self):
        program = self.programs[self.front]
        program.soon(lambda: setattr(program, "got", program.got + "\n"))


class Anything:
    """The store, the keys and the client: nothing that they do matters here."""
    label = LAST = REPLY = ""
    peeks = short_pieces = False

    def __init__(self, *_):
        pass

    def __getattr__(self, name):
        return {"history": lambda **k: [], "snippets": lambda: [], "personal": engine.Personal, "add": lambda *a, **k: 1, "in_a_hurry": nullcontext}.get(name, lambda *a, **k: None)


def start(patch, seed):
    clock, board = Clock(seed), Board()

    class Timer:
        def __init__(self, parent=None, interval=0, singleShot=False):
            self.ms, self.once, self.timeout, self.job = interval, singleShot, Bell(), None

        def start(self, ms=None):
            self.stop()
            self.ms = self.ms if ms is None else ms
            self.job = clock.after(self.ms / 1000, self.ring)

        def ring(self):
            self.job = None
            if not self.once:
                self.start()
            self.timeout.emit()

        def stop(self):
            if self.job:
                self.job[2] = None
            self.job = None

        def isActive(self):
            return self.job is not None

        @staticmethod
        def singleShot(ms, do):
            clock.after(ms / 1000 + clock.dice.uniform(0, 0.0015), do)

    class Copied:
        """What the user had copied, read a few hundredths of a second later."""

        def __init__(self, read, **_):
            self.found, self.complete, self.late, self.at = {}, False, False, clock.now + 0.02
            clock.after(0.02, self.look)

        def look(self):
            if not self.complete:
                self.found, self.complete = {"UTF8_STRING": board.text().encode()} if board.mimeData().hasText() else {}, True

        def is_alive(self):
            return clock.now < self.at

        @property
        def done(self):
            return not self.is_alive() and (self.look() or True)

        def data(self):
            return engine.from_formats(self.found)
    for module in (engine, picture):
        patch.setattr(module, "time", clock)
        patch.setattr(module, "QTimer", Timer)
        patch.setattr(module, "QGuiApplication", type("App", (), {"clipboard": staticmethod(lambda: board)}))
    for name, what in {"Copied": Copied, "KeyWatcher": Anything, "Desktop": lambda: Desk(clock, board), "LINUX": True, "MAC": False, "WINDOWS": False}.items():
        patch.setattr(engine, name, what)
    settings = config.Config(config.CONFIG_DIR / "none.json")
    settings.data.update({"sound": "off", "history": False, "press_enter": True, "hotkey": "Control_R"})
    client = Anything()
    client.config = settings
    return engine.Engine(settings, Anything(), client), clock, board


def day(patch, number, may) -> list[str]:
    """`may`: "windows" (they change), "still" (programs that do nothing for a while), "keys" (Shift is held), "enter", "manager" (a clipboard manager that takes over)."""
    e, clock, board = start(patch, number)
    dice, d = clock.dice, e.desktop
    for window, more in ((1, {"terminal": True}), (2, {}), (3, {"insert": True})):
        d.programs[window] = Program(clock, board, window, **more)
        d.awake.add(f"program {window}")  # it's asked whenever somebody begins to talk, so this is known
        t = clock.now
        while "still" in may and t < clock.now + 15:
            t += dice.expovariate(0.5)
            d.programs[window].still.append((t, t := t + dice.choice([0.05, 0.3, 1.0, 2.5, 5.0, 5.0 if "windows" in may else 20.0])))
    d.front = dice.choice([1, 2, 3])
    board.setMimeData(engine.plain("OLD"), ours=False)
    if "manager" in may:
        late = dice.choice([0, 0.03, 0.2])
        board.dataChanged.connect(lambda: board.ours and clock.after(late, lambda words=board.text(), was=board.mimeData(): board.mimeData() is was and board.setMimeData(engine.plain(words), ours=False)))
    said, told = {}, []
    e.changed.connect(lambda: e.notice and told.append(e.detail))
    leave, deliver = e._leave, e._deliver

    def left(words, *why):
        said[words.split("w")[0].strip(" d")]["left"] = True
        leave(words, *why)

    def delivered(session, result):
        said[str(result["n"])]["front"] = d.front
        deliver(session, result)
    e._leave, e._deliver = left, delivered

    def say(n):
        words = " ".join(f"d{n}w{i}." for i in range(dice.choice([1, 3, 20, 250])))
        said[str(n)] = {"words": words, "enter": "enter" in may and dice.random() < 0.3}
        session = e._new_session(d.focused())
        e.pending.append(session)
        clock.after(dice.choice([0, 0.1, 0.6, 1.5]), lambda: e._on_done(session, {"raw": words, "text": words, "polished": False, "enter": said[str(n)]["enter"], "n": n}))
    for n in range(dice.randint(2, 9)):
        what = dice.choice(["say", "say", *(k for k in ("windows", "keys") if k in may)])
        if what == "windows":
            d.front = dice.choice([1, 2, 3])
        elif what == "keys":
            d.held.add("Shift")
            clock.after(dice.choice([0.05, 0.2, 1.0]), d.held.clear)
        else:
            say(n)
        clock.run(dice.choice([0.01, 0.05, 0.15, 0.4, 1.0, 2.0]))
    clock.run(90)
    wrong = ["it never ended"] if e.working or e.holding or e._parts else []
    for n, s in said.items():
        there = {w: re.findall(rf"d{n}w\d+\.", p.got) for w, p in d.programs.items()}
        here = there.pop(s["front"])
        if any(there.values()):
            wrong.append(f"{n} went into another window")
        if s.get("left"):
            if s["words"] not in map(str.strip, told):
                wrong.append(f"nobody was told about {n}")
        elif here != s["words"].split():
            wrong.append(f"{n} arrived {'twice' if len(here) > len(set(here)) else 'in part' if here else 'nowhere'}")
        elif s["enter"] and "windows" not in may and "keys" not in may and not re.search(rf"d{n}w\d+\.\n", d.programs[s["front"]].got):
            wrong.append(f"no Enter after {n}")
    if any(p.refused for p in d.programs.values()):
        wrong.append("a program came too late for the words")
    if any("OLD" in p.got for p in d.programs.values()):
        wrong.append("what had been copied was pasted")
    if not any(s.get("left") for s in said.values()) and board.text() != "OLD":
        wrong.append("what had been copied is gone")
    return wrong
