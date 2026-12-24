"""An older LibreWispr and this one, in turn on the same home folder: nothing may get lost, whichever way somebody goes.

usage: nested.sh quiet.sh python older.py OLDER   where OLDER is the other version's folder, with a .venv in it"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from Xlib import XK, X, display
from Xlib.ext import xtest

here = Path(__file__).resolve().parent
OLDER, NEWER = Path(sys.argv[1]).resolve() / ".venv/bin", Path(sys.executable).parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-older-"))
env = {**os.environ, "HOME": str(tmp), **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "PYTHONDONTWRITEBYTECODE": "1"}
says, d, failures = [""], display.Display(), []


class Server(BaseHTTPRequestHandler):
    """Hears whatever `says` has."""
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.answer({"data": []})

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        self.answer({"text": says[0]})

    def answer(self, what):
        body = json.dumps(what).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=srv.serve_forever, daemon=True).start()
(tmp / "speech.pcm").write_bytes((here.parent / "data/speech.wav").read_bytes()[44:])
(tmp / "sotto").mkdir()
settings, base = tmp / "sotto/config.json", tmp / "sotto/sotto.db"
settings.write_text(json.dumps({"setup_done": True, "sound": "off", "cleanup": False, "name": "Sam", "stt_source": "server", "stt_url": f"http://127.0.0.1:{srv.server_port}/v1", "stt_model": "x",
                                "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {tmp / 'speech.pcm'}"}))
box = tmp / "box.txt"
box.write_text("")
text = subprocess.Popen([sys.executable, here / "textbox.py", box], env=env)


def wait(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.03)
    return cond()


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def key(*names, hold=0.06):
    codes = [d.keysym_to_keycode(XK.string_to_keysym(n)) for n in names]
    for c in codes:
        xtest.fake_input(d, X.KeyPress, c), d.sync(), time.sleep(hold)
    for c in reversed(codes):
        xtest.fake_input(d, X.KeyRelease, c), d.sync()


def rows(table, what="*"):
    with sqlite3.connect(base) as c:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(f"SELECT {what} FROM {table}")] if c.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone() else []


TABLES = ("history", "dictionary", "confusions", "snippets", "notes", "parts", "daily", "habits", "unwanted", "seen")


def everything():
    return {t: rows(t) for t in TABLES}


def kept(before, now):
    """What was there and isn't any more, or is different. A newer version may have more columns."""
    key_ = {"history": "id", "dictionary": "word", "snippets": "trigger", "notes": "id", "habits": "id"}
    gone = []
    for t, old in before.items():
        for r in old:
            same = [x for x in now[t] if all(x.get(k) == v for k, v in r.items() if k in x and k not in ("uses", "near", "seen", "words", "speech_s", "count", "n"))]
            if not same:
                gone.append((t, r.get(key_.get(t, ""), r)))
    return gone


class Running:
    """One version of the app, from start to quit."""
    def __init__(self, where, name):
        self.where, self.name, self.log = where, name, tmp / f"{name}.log"

    def __enter__(self):
        self.app = subprocess.Popen([self.where / "sotto", "run", "--hidden"], env=env, stderr=open(self.log, "a"), cwd=tmp)
        time.sleep(3.5)
        expect(self.app.poll() is None, f"{self.name} starts")
        return self

    def say(self, words, comes=""):
        says[0], n, before = words, len(rows("history")), box.read_text()
        words = comes or words
        key("Control_R", hold=1.2)
        expect(wait(lambda: len(rows("history")) == n + 1, 8) and wait(lambda: words in box.read_text()[len(before):], 5), f"{self.name}: {words!r} is typed and in the history")
        time.sleep(1.2)

    def run(self, *args):
        return subprocess.run([self.where / "sotto", *args], env=env, capture_output=True, text=True, cwd=tmp, timeout=60).stdout

    def __exit__(self, *_):
        self.run("quit")
        ended = wait(lambda: self.app.poll() is not None, 8)
        self.app.kill()
        said = self.log.read_text()
        expect(ended and self.app.returncode == 0 and "Traceback" not in said, f"{self.name} quits, without a complaint" + (": " + said[-900:] if "Traceback" in said else f" ({self.app.returncode})"))


time.sleep(1.5)
with Running(OLDER, "older") as old:
    old.say("The spare key is with Mrs. Halloran")
    old.say("Please ask kowalsky about the roof")
    says[0] = "We settled on twelve dollars a month"
    key("Control_R", "space")
    time.sleep(6.5)
    key("Control_R", "space")
    expect(wait(lambda: len(rows("parts")) > 0, 12), "older: a long recording")
subprocess.run([OLDER / "python", "-c", "from sotto.store import Store; s = Store(); s.add_word('Qwen', 'quen'); s.add_word('Hetzner')"], env=env, cwd=OLDER.parents[1])
with sqlite3.connect(base) as c:
    c.execute("INSERT INTO snippets(trigger, text) VALUES('my address', '12 Elm Street')")
first = everything()
expect(len(first["history"]) == 2 and len(first["dictionary"]) >= 1 and first["notes"], f"to begin with: { {t: len(r) for t, r in first.items() if r} }")

with Running(NEWER, "newer") as new:
    expect(not kept(first, everything()), f"all of it is there in the newer one: {kept(first, everything())}")
    found = new.run("ask", "Who has the spare key?")
    expect("Halloran" in found, f"and it can be asked about at once: {' '.join(found.split())[:110]!r}")
    new.say("Tell kowalsky the ladder is here")
    key("Control_R", "j")
    time.sleep(1)
    key("Tab")
    for ch in "Kowalski":
        key(*(["Shift_L"] if ch.isupper() else []), ch.lower(), hold=0.01)
    key("Return")
    last = lambda: rows("history")[-1]["text"]  # noqa: E731
    expect(wait(lambda: last() == "Tell Kowalski the ladder is here", 4) and wait(lambda: "Tell Kowalski the ladder is here" in box.read_text(), 3), f"the last one is put right, in the history and in its place: {last()!r}")
    expect("Tell Kowalski" in new.run("ask", "Who gets told about the ladder?"), "and the answer has the right name")
with sqlite3.connect(base) as c:
    c.execute("INSERT INTO habits(said, typed, kinds, fixed, night) VALUES('blood pressure', 'BP', '[\"other\"]', 3, 1)")
subprocess.run([NEWER / "python", "-c", "from sotto.config import Config; Config().update({'overnight': True, 'fix_key': 'g', 'ask_key': 'm'})"], env=env, cwd=here.parents[1])
second = everything()

with Running(OLDER, "older again") as old:
    expect(not kept(second, everything()), f"back in the older one, nothing is gone: {kept(second, everything())}")
    old.say("The plumber comes on Tuesday")
    expect("Kowalski" in [r["word"] for r in rows("dictionary")], "and it knows the word that was learned meanwhile")
    old.say("Is kowalsky there", "Is Kowalski there")
    subprocess.run([OLDER / "python", "-c", "from sotto.config import Config; Config().set('idle_pill', False)"], env=env, cwd=tmp)
third = everything()

with Running(NEWER, "newer again") as new:
    expect(not kept(third, everything()) and not kept(second, everything()) and not kept(first, everything()), f"and in the newer one again, everything is there: {kept(first, everything()) + kept(second, everything()) + kept(third, everything())}")
    now = json.loads(subprocess.run([NEWER / "python", "-c", "import json; from sotto.config import Config; c = Config(); print(json.dumps([c[k] for k in ('overnight', 'fix_key', 'ask_key', 'idle_pill')]))"],
                                    env=env, cwd=here.parents[1], capture_output=True, text=True).stdout)
    expect(now == [True, "g", "m", False], f"with the settings of both: {now}")
    expect("Tuesday" in new.run("ask", "When does the plumber come?"), "what was said in the older one can be asked about")
    new.say("Her pressure is fine")
    says[0] = "The blood pressure is fine"
    key("Control_R", hold=1.2)
    expect(wait(lambda: rows("history")[-1]["text"] == "The BP is fine", 8), f"and the habit still works: {rows('history')[-1]['text']!r}")
    expect(all(r in rows("snippets") for r in first["snippets"]), "and the snippets are there")
with sqlite3.connect(base) as c:
    expect(c.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "the database is sound")
text.kill()
print(f"\n{len(failures)} failed" if failures else "\nall good", flush=True)
sys.exit(bool(failures))
