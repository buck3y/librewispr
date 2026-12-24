"""desktop_for_phone.py PORT_FILE   a real Sotto and a real sync server on this computer, for the tests on an emulator to talk to.

The app runs without a window, in a home folder of its own that is thrown away, and with nothing in its surroundings that could lead it to a Sotto that somebody
uses here. An emulator reaches this computer as 10.0.2.2. What a person would do on the laptop, the tests ask for over HTTP: see `Laptop`. tools/phone.sh starts
this for the part "devices". SOTTO_DESKTOP is another copy of the desktop app, when this one doesn't sync yet."""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlsplit

DESKTOP = Path(os.environ.get("SOTTO_DESKTOP") or Path(__file__).parents[2])
FROM_PHONE = "10.0.2.2"

# The whole app, except that nothing listens to a keyboard or presses its keys: there is no screen.
APP = """
import sys
from sotto import app, config, engine
class Nothing:
    label, LAST = "", ""
    def __init__(self, *_): pass
    def __getattr__(self, name): return lambda *a, **k: None
engine.KeyWatcher = Nothing
engine.Desktop = type("Desktop", (Nothing,), {"focused": lambda s: None, "shift_down": lambda s: False, "key_down": lambda s, k: True, "hidden_panel": 0, "glance": 1000, "may_ask": False, "sees_windows": False})
app.microphones = lambda: [{"value": "", "label": "System default"}]
config.Config().update({"setup_done": True, "sound": "off", "cleanup": False, "stt_source": "server"})
sys.exit(app.App(["sotto"], hidden=True).run())
"""
HELPER = """
import json, sys
from sotto.store import Store
do, q, s = sys.argv[1], json.loads(sys.argv[2]), Store()
out = {
    "word": lambda: s.add_word(q["word"], q.get("sounds", "")), "snippet": lambda: s.add_snippet(q["trigger"], q["text"]),
    "say": lambda: s.add(q["text"].lower(), q["text"], "ghostty", 3, 500, True, True, "/home/sam/code/importer"),
    "all": lambda: {"words": {w["word"]: w["sounds"] for w in s.words()}, "snippets": {x["trigger"]: x["text"] for x in s.snippets()},
                    "history": [[h["text"], h["from"]] for h in s.history()], "notes": [n["name"] for n in s.notes()]},
}
def note():
    n = s.new_note("meeting")
    for i, (who, words) in enumerate(json.loads(q["said"])):
        s.add_part(n, i * 1000, i * 9.0, words, words, s.note(n)["started"] + i * 9, who=who)
    s.set_note(n, title=q["title"], written=q["written"], seconds=60, private=int(q.get("private", 0)))
out["note"] = note
print(json.dumps(out[do]()))
"""


class Laptop:
    def __init__(self, home: Path):
        self.home = home
        for d in ("t", "run"):
            (home / d).mkdir(mode=0o700)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home), "TMPDIR": str(home / "t"), "XDG_RUNTIME_DIR": str(home / "run"), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nowhere", "USER": "tester",
                    "LOGNAME": "tester", "LANG": "C.UTF-8", "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(DESKTOP), "PYTHONDONTWRITEBYTECODE": "1"}
        sys.path[:0] = [str(DESKTOP), str(DESKTOP / "tests")]
        os.environ.update({k: self.env[k] for k in ("HOME", "TMPDIR", "XDG_RUNTIME_DIR", "USER", "LOGNAME")})  # before anything of Sotto is loaded here
        from syncing import RealServer
        self.server = RealServer(home / "server")
        self.app = subprocess.Popen([sys.executable, "-c", APP], env=self.env, stdout=open(home / "app.log", "wb"), stderr=subprocess.STDOUT)
        for _ in range(300):
            try:
                self.sync()
                break
            except (OSError, KeyError):  # not yet, or not quite
                if self.app.poll() is not None:
                    raise SystemExit("Sotto ended:\n" + (home / "app.log").read_text()[-3000:]) from None
                time.sleep(0.2)
        self.done("setup", address=self.server.url, code=self.server.invite(), name="Laptop")
        self.done("written")

    def ask(self, request: dict) -> dict:
        """Only this app: the ways in sotto/agent.py would also find another one."""
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(60)
            s.connect(str(self.home / "t" / "sotto-tester"))
            s.sendall(b"json\t" + json.dumps(request).encode() + b"\n")
            got = b""
            while not got.endswith(b"\n") and (chunk := s.recv(65536)):
                got += chunk
        return json.loads(got)

    def sync(self, act: str = "", **more) -> dict:
        state = self.ask({"do": "sync", "act": act, **more})["sync"]
        assert not state.get("refused"), state["refused"]
        return state

    def done(self, act: str, **more) -> dict:
        state = self.sync(act, **more)
        while state["busy"]:
            time.sleep(0.1)
            state = self.sync()
        return {k: v for k, v in state.items() if k not in ("qr", "words")}

    # --- what the tests ask for -----------------------------------------------------------------------
    def connect(self, typed: str = "") -> dict:
        self.done("connect", typed=bool(typed))
        for _ in range(100):
            s = self.sync()
            if s["link"] or s["code"]:
                break
            time.sleep(0.1)
        mine, theirs = quote(self.server.url, safe=""), quote(self.server.url.replace("127.0.0.1", FROM_PHONE), safe="")
        return {"link": s["link"].replace(mine, theirs), "code": s["code"], "address": self.server.url.replace("127.0.0.1", FROM_PHONE), "qr": s["qr"].partition(",")[2], "said": s["link"]}

    def state(self) -> dict:
        return self.done("")

    def yes(self) -> dict:
        return self.done("yes")

    def no(self) -> dict:
        return self.done("no")

    def now(self) -> dict:
        return self.done("now")

    def switch(self, group: str, on: str) -> dict:
        return self.done(group, on=on == "1")

    def remove(self, name: str) -> dict:
        return self.done("remove", device=next(d["id"] for d in self.sync()["devices"] if d["name"] == name))

    def do(self, what: str, **q) -> object:
        """Something a person does on the laptop. It goes to the server right away."""
        got = subprocess.run([sys.executable, "-c", HELPER, what, json.dumps(q)], env=self.env, capture_output=True, check=True)
        if what != "all":
            self.now()
        return json.loads(got.stdout)

    def server_(self, do: str) -> dict:
        s, copy = self.server, self.home / "backup.db"
        if do == "stop":
            s.stop()
        elif do == "start" and s.proc.poll() is not None:
            s.start()
        elif do == "backup":
            copy.unlink(missing_ok=True)
            s.run("backup", str(copy))
        elif do == "restore":
            s.stop()
            s.run("restore", str(copy))
            s.start()
        elif do == "flip":  # one bit in the newest envelope
            s.stop()
            db = sqlite3.connect(s.folder / "sync.db")
            (id_, envelope), = db.execute("SELECT id, envelope FROM items ORDER BY seq DESC LIMIT 1").fetchall()
            db.execute("UPDATE items SET envelope=? WHERE id=?", (envelope[:-1] + bytes([envelope[-1] ^ 1]), id_))
            db.commit()
            db.close()
            s.start()
        elif do == "read":  # everything the server has, for looking for words in it
            return {"held": base64.b64encode(b"".join(f.read_bytes() for f in s.folder.rglob("*") if f.is_file())).decode()}
        return {}

    def close(self) -> None:
        for p in [x for x in (getattr(self, "app", None), getattr(getattr(self, "server", None), "proc", None)) if x]:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()


def main(port_file: Path) -> None:
    home = Path(tempfile.mkdtemp(prefix="sotto-laptop-"))
    laptop = Laptop.__new__(Laptop)
    try:
        laptop.__init__(home)
        serve(laptop, port_file)
    finally:
        laptop.close()
        shutil.rmtree(home, ignore_errors=True)


def serve(laptop: Laptop, port_file: Path) -> None:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urlsplit(self.path)
            try:
                what = getattr(laptop, {"server": "server_"}.get(u.path[1:], u.path[1:]))
                status, out = 200, json.dumps(what(**dict(parse_qsl(u.query, keep_blank_values=True))))
            except Exception:
                status, out = 500, traceback.format_exc()
            self.send_response(status)
            self.end_headers()
            self.wfile.write(out.encode())
    http = HTTPServer(("127.0.0.1", 0), Handler)
    port_file.write_text(str(http.server_port))
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    import signal
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    main(Path(sys.argv[1]))
