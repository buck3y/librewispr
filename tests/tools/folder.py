"""Somebody who wants to lose their data: nested.sh python folder.py [HOW MANY DICTATIONS]
Everything from an earlier version moves into the folder while the engine is killed again and again. Then changes from all sides, more kills, a full disk, a drive that
goes away, and an index that is thrown away. The engine is a real one, the home and all data are made up, and no model is needed."""
import json
import os
import random
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if not os.environ.get("SOTTO_TEST_BUS"):  # a message bus of its own, or the notifications would come up on the real desktop
    os.execvpe("dbus-run-session", ["dbus-run-session", f"--config-file={Path(__file__).resolve().parent / 'bus.conf'}", "--", sys.executable, *sys.argv], {**os.environ, "SOTTO_TEST_BUS": "1"})
N = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
bin_ = Path(sys.executable).parent
tmp = Path(tempfile.mkdtemp(prefix="sotto-folder-"))
home, data = tmp / ".sotto", tmp / "sotto"
env = {**{k: v for k, v in os.environ.items() if not k.startswith(("TMUX", "HERDR", "CLAUDE", "SSH_"))}, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "HOME": str(tmp), "TMPDIR": str(tmp),
       "SOTTO_HOME": str(home), "SOTTO_MODELS": str(tmp / "none"), "PATH": f"{bin_}:/usr/bin:/bin"}
rng, failures = random.Random(N), []

MAKE = """
import random, sys, time
from pathlib import Path
from sotto.store import Store
n, data = int(sys.argv[1]), Path(sys.argv[2])
rng, now = random.Random(1), time.time()
s = Store(data / "sotto.db")
with s.db:
    s.db.executemany("INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms,polished,folder) VALUES(?,?,?,?,?,?,?,1,?)",
                     [(now - i * 997 + rng.random(), f"uh dictation {i}", f"Dictation number {i}." + " And some more of it." * rng.randint(0, 6), rng.choice(["ghostty", "slack", ""]), 9, 4.0, 300, rng.choice(["", "/x/api"])) for i in range(n, 0, -1)])
for i in range(100):
    s.add_word(f"Word{i}", "wurd, ward" if i % 3 else "")
s.add_snippet("my address", "1 Main Street")
for i in range(5):
    note = s.new_note("meeting")
    d = data / f"recordings/{note}/slides"
    d.mkdir(parents=True)
    for k in range(200):
        s.add_part(note, k, k * 9.0, f"uh said {i} {k}", f"Said {i} {k}.", 0, "you" if k % 2 else "call")
    for k in range(1, 9):
        (d / f"{k:04}.jpg").write_bytes(bytes(rng.randbytes(40000)))
        s.set_slide(note, k, k * 100.0, str(d / f"{k:04}.jpg"), f"Slide {k}")
    s.set_note(note, title=f"Call {i}", written="Summary.\\n\\n### Topic (0:10)\\n\\n- One", seconds=1800)
    s.db.execute("UPDATE notes SET started=? WHERE id=?", (now - 86400 * (i + 1), note))
s.db.commit()
"""


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def wait(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.02)
    return cond()


def begin(*around):
    p = subprocess.Popen([*around, str(bin_ / "sotto-engine"), "--stay"], env=env, stdout=subprocess.DEVNULL, stderr=open(tmp / "log", "a"), start_new_session=True)
    return p


def ready(p=None):
    began, state = time.monotonic(), data / "state"
    ok = wait(lambda: state.exists() and sotto("words").returncode == 0, 30)
    return time.monotonic() - began if ok else 0


def kill(p):
    os.killpg(p.pid, signal.SIGKILL)
    p.wait()
    (data / "state").unlink(missing_ok=True)


def sotto(*args):
    return subprocess.run([str(bin_ / "sotto"), *args], env=env, capture_output=True, text=True, timeout=300)


def before():
    return {str(p.relative_to(data)): (p.stat().st_size, p.stat().st_mtime_ns) for p in [data / "sotto.db", data / "config.json", *(data / "recordings").rglob("*")] if p.is_file()}


def texts():
    return "".join(f.read_text() for f in sorted((home / "history").glob("*.md")))


(data / "recordings").mkdir(parents=True)
subprocess.run([sys.executable, "-c", MAKE, str(N), str(data)], env=env, check=True)
(data / "config.json").write_text(json.dumps({"setup_done": True, "sound": "off", "keep_days": 0, "style_notes": {"chat": "No emoji"}}))
was = before()

# --- moving over, with the power going again and again ----------------------------------------------------------
for i in range(12):
    p = begin()
    time.sleep(0.25 + i * 0.35)
    kill(p)
expect(before() == was, "after 12 kills, the old places are as they were")
print(f"     so far {len(list(home.rglob('*.md')))} files", flush=True)
p, began = begin(), time.monotonic()
expect(ready(), "it starts again")
expect(wait(lambda: "still to write" not in sotto("folder", "check").stderr, 120), "and moves the rest over")
print(f"     after {time.monotonic() - began:.1f} s", flush=True)
said = sotto("folder", "check")
expect(said.returncode == 0 and "100 words" in said.stdout and f"{N:,} dictations" in said.stdout and "5 recordings" in said.stdout, f"everything is there: {(said.stdout + said.stderr).strip()}")
all_ = texts()
expect(all(f"Dictation number {i}." in all_ for i in range(1, N + 1)) and all_.count("Dictation number") == N, "every dictation is in a file, once")
rec = sorted((home / "recordings").iterdir())
expect(len(rec) == 5 and all(len(list((r / "slides").iterdir())) == 8 and (r / "transcript.md").read_text().count("Said ") == 200 and "![" in (r / "notes.md").read_text() for r in rec), "and every recording, with its slides")
expect(before() == was, "the old places are still as they were")
expect(not list(home.rglob(".sotto-*")) and not (data / "work/recordings").exists() or not list((data / "work/recordings").rglob("*.jpg")), "nothing half-finished lies about")
modes = {oct(f.stat().st_mode & 0o777) for f in home.rglob("*") if f.is_file()} | {oct(f.stat().st_mode & 0o777) for f in [home, *home.rglob("*")] if f.is_dir()}
expect(modes == {"0o600", "0o700"}, f"only the user can read it {modes - {'0o600', '0o700'} or ''}")

# --- changes from both sides, and kills in between ------------------------------------------------------------------
began = time.monotonic()
with open(home / "words.txt", "a") as f:
    f.write("Byhand: buy hand\n")
expect(wait(lambda: "Byhand" in sotto("words").stdout, 5), f"a word that is typed into the file is known {time.monotonic() - began:.1f} s later")
(home / "config.toml").write_text((home / "config.toml").read_text().replace('sound = "off"', 'sound = "wood"  # mine'))
expect(wait(lambda: "wood" in sotto("config", "sound").stdout, 5), "and a setting")
sotto("config", "keep_audio", "on")
expect(wait(lambda: "keep_audio = true" in (home / "config.toml").read_text(), 5) and "# mine" in (home / "config.toml").read_text(), "a setting changed in Sotto is in the file, and the remark stays")
added, typed = [], []
for i in range(30):
    if rng.random() < 0.6:
        if sotto("words", "add", f"App{i}").returncode == 0:
            added.append(f"App{i}")
        sotto("snippets", "add", "my address", f"{i} Main Street")
    else:
        time.sleep(rng.random() * 0.8)
        text = (home / "words.txt").read_text() + f"Hand{i}\n"
        (home / "words.tmp").write_text(text)
        os.replace(home / "words.tmp", home / "words.txt")
        typed.append(f"Hand{i}")
    if rng.random() < 0.5:
        time.sleep(rng.random())
        kill(p)
        p = begin()
        ready()
expect(wait(lambda: all(w in (home / "words.txt").read_text() for w in added), 10), "after more kills, every word that was added is in the file")
known = sotto("words").stdout
print(f"     {len(added)} added in Sotto, {len(typed)} by hand", flush=True)
expect(all(w in known for w in added) and all(f"Word{i}" in known for i in range(100)), "and Sotto knows it")
missing = [w for w in typed if w not in known]
expect(len(missing) <= 1, f"words typed into the file while Sotto was writing to it are known too {missing or ''}")  # one that replaced the file at the very same moment is the user's to win or lose
r = sotto("folder", "check")
expect(r.returncode == 0, f"nothing is wrong with any file {r.stderr.strip()}")

# --- a drive that goes away ----------------------------------------------------------------------------------------------
home.rename(tmp / "drive")
r = sotto("folder", "check")
expect("isn't there" in r.stderr and sotto("words", "add", "Meanwhile").returncode == 0 and f"{N:,} dictations" in r.stdout and not home.exists(), "without the folder, Sotto goes on and deletes nothing")
(tmp / "drive").rename(home)
expect(sotto("folder", "check").returncode == 0 and "Meanwhile" in (home / "words.txt").read_text(), "and catches up when it's back")

# --- a new index ---------------------------------------------------------------------------------------------------------
counts = sotto("folder", "check").stdout
sotto("stop")
p.wait(20)
for f in data.glob("index.db*"):
    f.unlink()
p, began = begin(), time.monotonic()
ready()
expect(wait(lambda: sotto("folder", "check").stdout == counts, 120), f"without its index, it makes a new one from the files, in {time.monotonic() - began:.0f} s: {counts.strip()}")
expect(texts() == all_ and before() == was, "which are the same as before")
took = []
for _ in range(3):
    sotto("stop")
    p.wait(20)
    p = begin()
    took.append(ready())
print(f"     it answers {min(took):.2f} s after it was started", flush=True)
sotto("stop")
p.wait(20)

# --- a full disk ---------------------------------------------------------------------------------------------------------
small = tmp / "small"
small.mkdir()
env["SOTTO_HOME"] = str(small)
p = begin("unshare", "-rm", "sh", "-c", f'mount -t tmpfs -o size=200k none {small}; "$@" & while [ ! -e {tmp}/more ]; do sleep 0.1; done; mount -t tmpfs -o remount,size=90m none {small}; touch {tmp}/bigger; wait', "sh")
if ready():
    expect("isn't there" in sotto("folder", "check").stderr, "another folder that's empty isn't taken for the user's")
    r = sotto("folder", "again")
    r = sotto("folder", "check")
    expect("Nothing is lost" in r.stderr and "o space" in r.stderr and f"{N:,} dictations" in r.stdout, f"on a full disk it says so: {r.stderr.splitlines()[0] if r.stderr else r.stdout}")
    expect(sotto("words", "add", "Fulldisk").returncode == 0 and "Fulldisk" in sotto("words").stdout, "and goes on working")
    (tmp / "more").touch()
    wait(lambda: (tmp / "bigger").exists(), 5)
    r = sotto("folder", "check")
    inside = Path(f"/proc/{subprocess.run(['pgrep', '-P', str(p.pid), '-f', 'sotto-engine'], capture_output=True, text=True).stdout.split()[0]}/root{small}")
    there = "".join(f.read_text() for f in (inside / "history").glob("*.md"))
    expect(r.returncode == 0 and there.count("Dictation number") == N and "Fulldisk" in (inside / "words.txt").read_text(), f"with room again, everything goes there: {(r.stdout + r.stderr).strip()}")
    expect(texts() == all_, "and the other folder is as it was")
else:
    print("     no small disk here, so that wasn't tried", flush=True)
kill(p)
print(f"{len(failures)} failures" if failures else "All good", flush=True)
print(*failures, sep="\n") if failures else None
sys.exit(bool(failures))
