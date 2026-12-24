"""A whole lecture, for real on a hidden display: nested.sh python lecture.py MODELS_FOLDER SPEECH.pcm [SPEED]

Notes come from the model in SOTTO_NOTES_URL, SOTTO_NOTES_MODEL and SOTTO_KEY, or from the notes model in MODELS_FOLDER."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parents[1] / "evals"))
from notes import CHECKS  # noqa: E402

bin_, speech, speed = Path(sys.executable).parent, Path(sys.argv[2]).resolve(), float(sys.argv[3]) if len(sys.argv) > 3 else 8
tmp = Path(tempfile.mkdtemp(prefix="sotto-lecture-"))
env = {**os.environ, **{f"XDG_{v}_HOME": str(tmp) for v in ("CONFIG", "DATA", "CACHE")}, "SOTTO_HOME": str(tmp / "home"), "SOTTO_MODELS": os.path.abspath(sys.argv[1]), "SOTTO_DEBUG": "1", "SOTTO_MIC_SPEED": str(speed)}
url = os.environ.get("SOTTO_NOTES_URL", "")
(tmp / "sotto").mkdir()
(tmp / "sotto/config.json").write_text(json.dumps({
    "setup_done": True, "sound": "off", "language": "en", "stt_source": "builtin", "stt_local": os.environ.get("SOTTO_TEST_MODEL", "parakeet-en"), "mic_command": f"{sys.executable} {here / 'fake_mic.py'} {speech}",
    "llm_source": "server" if url else "builtin", "llm_url": url, "llm_model": os.environ.get("SOTTO_NOTES_MODEL", ""), "llm_key": "$SOTTO_KEY", "llm_guard": os.environ.get("SOTTO_GUARD", ""), "cleanup": bool(url)}))
failures = []


def expect(ok, what):
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


def wait(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not cond():
        time.sleep(0.2)
    return cond()


def sotto(*a):
    r = subprocess.run([bin_ / "sotto", *a], env=env, capture_output=True, text=True, cwd=tmp)
    return (r.stdout + r.stderr).strip()


app = subprocess.Popen([bin_ / "sotto", "run", "--hidden"], env=env, stderr=open(tmp / "log", "a"))
time.sleep(3)
file = tmp / "week 3.md"
seconds = speech.stat().st_size / 32000 / speed
show = subprocess.Popen([sys.executable, here / "slideshow.py", str(seconds / 4)])
time.sleep(1)
print(sotto("record", "--to", "week 3.md", "--lecture", "--slides", "zoom"))
expect(wait(lambda: file.exists() and file.read_text().count("**") >= 4, 40), "the text arrives in the file while it's being said")
body = file.read_text()
file.write_text(body.replace("## Transcript", "ask about the convoy effect\n\n## Transcript", 1) + "MY OWN LINE\n\n")
begun = time.monotonic()
wait(lambda: False, max(0, seconds - 12))
subprocess.run(["import", "-window", "root", os.environ.get("SOTTO_SHOTS", str(tmp)) + "/lecture.png"])
wait(lambda: False, 6)
print(sotto("record", "--stop"))
stopped = time.monotonic()
expect(wait(lambda: "## Notes" in file.read_text() or "No notes this time" in (tmp / "log").read_text(), 500), f"the notes are added after it stops ({time.monotonic() - stopped:.0f} s)")
body = file.read_text()
expect("MY OWN LINE" in body and "ask about the convoy effect" in body, "and what was typed meanwhile is still there")
pictures = sorted(p.name for p in (tmp / "week 3 slides").glob("*.jpg"))
expect(len(pictures) == 4 and body.count("![Slide](week%203%20slides/") == 4, f"each of the four slides is there once: {pictures}")
expect(all(w in body for w in ("T_arrival", "becomes FIFO", "sched_setscheduler", "chrt -r 10")), "with everything that was on them")
show.kill()
notes = body.split("## Notes")[-1].split("## Transcript")[0]
print(body[:9000])
missing = [c[0] if c[0] != "not" else "not " + c[1] for c in CHECKS["lecture"] if bool(re.search(c[-1], notes)) == (c[0] == "not")]
print("facts:", len(CHECKS["lecture"]) - len(missing), "of", len(CHECKS["lecture"]), "missing or wrong:", missing)
app.terminate()
app.wait()
print(f"{len(failures)} failures" if failures else "all good", tmp)
sys.exit(bool(failures))
