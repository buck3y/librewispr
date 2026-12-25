"""An update as people get it, with real installers: an older LibreWispr is installed, finds a newer one on a stand-in for GitHub on this computer, somebody clicks on
"Update now", and the newer one is there. Then one more, which doesn't start, and the older one has to come back.

update.py build FOLDER                      builds the installers of three versions for this system. That takes minutes
update.py run FOLDER [appimage | deb]       installs and updates. On Windows and macOS it replaces the LibreWispr of this computer, so it only does that in CI

The versions are built from this source with three changes: their number, the key and the addresses from tests/releases.py instead of the real ones, and somebody who clicks.
None of these three can be switched on in the real program."""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from releases import SEED, TEST_KEY, GitHub, listing, signed  # noqa: E402

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
PORT = 47650
FROM, TO, BROKEN = "98.0", "99.0", "100.0"  # the last one knows its number, and can't open its window
SAYS = '''"""Only in the versions that tests/tools/update.py builds: writes down what the card on Home says, and clicks on it."""
import json
import os
import time
from pathlib import Path

from PySide6.QtCore import QTimer

from . import __version__

FOLDER = Path({folder!r})


def items(at):
    for c in at.childItems():
        if c.isVisible():
            yield c
            yield from items(c)


def start(app):
    def look():
        shown = {{}}
        for c in items(app.window.contentItem()):
            shown.setdefault(str(c.property("text")), c)  # the button, and not the words on it
        now = {{"version": __version__, "pid": os.getpid(), "step": app.hub.updates.step, "title": app.hub.updates.title, "why": app.hub.updates.why, "button": "Update now" in shown, "at": time.time()}}
        new = FOLDER / f"says-{{os.getpid()}}"
        new.write_text(json.dumps(now))
        os.replace(new, FOLDER / "says")
        if (FOLDER / "click").exists() and "Update now" in shown:
            (FOLDER / "click").unlink()
            shown["Update now"].click()
    app.watching = QTimer(app.window, interval=200)
    app.watching.timeout.connect(look)
    app.watching.start()
'''


def edit(path: Path, *pairs: tuple[str, str]) -> None:
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert text.count(old) == 1, f"{path.name} no longer has {old!r}"
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


def build(folder: Path, versions=(FROM, TO, BROKEN)) -> None:
    source = folder / "source"
    for version in versions:
        shutil.rmtree(source / "sotto", ignore_errors=True)
        for name in subprocess.run(["git", "ls-files", "sotto", "packaging", "LICENSE", "README.md", "pyproject.toml"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines():
            (source / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, source / name)
        (source / "sotto/__init__.py").write_text(f'__version__ = "{version}"\n')
        edit(source / "sotto/release.py", (next(x for x in (source / "sotto/release.py").read_text(encoding="utf-8").splitlines() if x.startswith("KEY = ")), f'KEY = "{TEST_KEY}"'))
        site, store = f"http://127.0.0.1:{PORT}", f"http://127.0.0.1:{PORT + 1}"
        edit(source / "sotto/updates.py", ('URL = "https://api.github.com/', f'URL = "{site}/'), ('FILES = "https://github.com/librewispr-org/librewispr-app/releases/download/"', f'FILES = "{site}/download/"'),
             ('GITHUB = {', f'GITHUB = {{"{site}", "{store}", '))
        (source / "sotto/says.py").write_text(SAYS.format(folder=str(folder)), encoding="utf-8")
        edit(source / "sotto/app.py", ("    def run(self) -> int:\n", "    def run(self) -> int:\n        " + ("raise SystemExit(3)\n" if version == BROKEN else "from . import says\n        says.start(self)\n")))
        run = lambda *cmd: subprocess.run([str(c) for c in cmd], cwd=source, check=True, env={**os.environ, "PYTHONPATH": str(source)})  # noqa: E731
        run(sys.executable, "packaging/icon.py")
        run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "packaging/sotto.spec")
        if WINDOWS:
            run(sys.executable, "-c", "from PIL import Image; Image.open('build/icon.png').save('build/icon.ico', sizes=[(s, s) for s in (16, 32, 48, 256)])")
            iscc = Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe")
            iscc.exists() or run("choco", "install", "innosetup", "-y", "--no-progress")
            run(iscc, "/Qp", f"/DVersion={version}", r"packaging\windows.iss")
        else:
            shutil.rmtree(source / "build/dmg", ignore_errors=True)
            run("bash", "packaging/macos.sh" if MAC else "packaging/linux.sh")
        print("built", version, flush=True)


failures = []


def expect(ok, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what, flush=True)
    ok or failures.append(what)


class Computer:
    """What somebody has in front of them, with LibreWispr installed."""

    def __init__(self, folder: Path, kind: str):
        self.folder, self.kind = folder, kind
        self.files = {v: {f.name: f.read_bytes() for f in sorted((folder / "source/release").iterdir()) if re.search(rf"[-_]{re.escape(v)}[-_]", f.name)} for v in (FROM, TO, BROKEN)}
        self.github = GitHub(PORT)
        own = folder / "own"
        shutil.rmtree(own, ignore_errors=True)
        own.mkdir()
        self.env = {k: v for k, v in os.environ.items() if k not in ("APPIMAGE", "APPDIR", "PYTHONPATH")}
        if MAC:  # opened by the system, a program doesn't get our variables
            self.config = Path.home() / "Library/Application Support/LibreWispr"
            shutil.rmtree(self.config, ignore_errors=True)
        else:
            self.env |= {f"XDG_{n}_HOME": str(own / n.lower()) for n in ("CONFIG", "DATA", "CACHE")}
            self.config = own / "config/librewispr"
        self.config.mkdir(parents=True)
        self.at = {"windows": Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/LibreWispr/LibreWispr.exe", "mac": Path("/Applications/LibreWispr.app"), "appimage": own / "Apps/Talk.AppImage", "deb": Path("/opt/sotto/sotto")}[kind]
        self.program = self.at / "Contents/MacOS/LibreWispr" if kind == "mac" else self.at

    def install(self, version: str) -> None:
        name = next(n for n in self.files[version] if n.endswith({"windows": ".exe", "mac": ".dmg", "appimage": ".AppImage", "deb": ".deb"}[self.kind]))
        file = self.folder / "source/release" / name
        if self.kind == "windows":
            subprocess.run([file, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/CURRENTUSER"], check=True)
        elif self.kind == "mac":
            shutil.rmtree(self.at, ignore_errors=True)
            subprocess.run(["hdiutil", "attach", "-quiet", "-nobrowse", "-mountpoint", "/tmp/update-dmg", file], check=True)
            subprocess.run(["cp", "-R", "/tmp/update-dmg/LibreWispr.app", self.at], check=True)
            subprocess.run(["hdiutil", "detach", "-quiet", "/tmp/update-dmg"], check=True)
        elif self.kind == "appimage":
            self.at.parent.mkdir()
            shutil.copy2(file, self.at)
            self.at.chmod(0o755)
            self.program = self.folder / "own/librewispr"
            self.program.symlink_to(self.at)
        else:
            subprocess.run(["sudo", "apt-get", "install", "-y", "-q", "--allow-downgrades", str(file.resolve())], check=True)

    def version(self) -> str:
        cli = self.at.with_name("sotto-cli.exe") if WINDOWS else self.program  # LibreWispr.exe has no output
        return subprocess.run([str(cli), "--version"], capture_output=True, text=True, env=self.env).stdout.strip()

    def words(self) -> str:
        to = self.folder / "own/words.csv"
        subprocess.run([str(self.at.with_name("sotto-cli.exe") if WINDOWS else self.program), "words", "--save", str(to)], env=self.env, check=True, stdout=subprocess.DEVNULL)
        return to.read_text(encoding="utf-8")

    def open(self) -> None:
        (self.folder / "says").unlink(missing_ok=True)
        if MAC:
            subprocess.run(["open", "-n", str(self.at)], check=True)
        else:
            subprocess.Popen([str(self.program)], env=self.env, start_new_session=not WINDOWS, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def quit(self) -> None:
        subprocess.run([str(self.program), "quit"], env=self.env)
        time.sleep(4)

    def says(self) -> dict:
        try:
            return json.loads((self.folder / "says").read_text())
        except (OSError, ValueError):
            return {}

    def wait(self, seconds: float, until) -> dict:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until(self.says()):
            time.sleep(0.2)
        return self.says()

    def publish(self, version: str) -> None:
        self.github.releases[f"v{version}"] = {**self.files[version], "SHA256SUMS.txt": listing(self.files[version]), "SHA256SUMS.txt.sig": signed(listing(self.files[version]), SEED)}
        self.github.newest = f"v{version}"


def alive(pid: int) -> bool:
    if WINDOWS:
        return str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def update(folder: Path, kind: str) -> None:
    pc = Computer(folder, kind)
    (folder / "click").unlink(missing_ok=True)
    pc.install(FROM)
    expect(pc.version() == FROM, f"{FROM} is installed")
    (pc.config / "config.json").write_text(json.dumps({"setup_done": True, "name": "Kyra", "updates": "yes", "sound": "off"}))
    (folder / "own/list.txt").write_text("Anoushka\nTailscale\n")
    subprocess.run([str(pc.at.with_name("sotto-cli.exe") if WINDOWS else pc.program), "words", str(folder / "own/list.txt")], env=pc.env, check=True)
    words = pc.words()
    expect("Anoushka" in words, "it has words of its own")
    pc.publish(TO)
    pc.open()
    said = pc.wait(90, lambda s: s.get("button"))
    expect(said.get("version") == FROM and said.get("title") == "Update available" and said.get("button"), f"it finds {TO}: {said}")
    first = said.get("pid", 0)
    time.sleep(3)
    expect(pc.version() == FROM and len(pc.github.asked) == 1, "and does nothing until somebody clicks")
    (folder / "click").touch()
    clicked = time.monotonic()
    seen = set()
    said = pc.wait(240, lambda s: seen.add((s.get("step"), s.get("why"))) or s.get("version") == TO or s.get("step") in ("failed", "hand"))
    if said.get("step") == "hand":  # Debian and Ubuntu where nobody can be asked
        subprocess.run(said["why"], shell=True, check=True)
        pc.quit()
        pc.open()
        said = pc.wait(60, lambda s: s.get("version") == TO)
        expect(said.get("version") == TO, "one line in a terminal, and the new version is there")
    else:
        expect(said.get("version") == TO and said.get("title") == f"LibreWispr is up to date: {TO}", f"one click, and {time.monotonic() - clicked:.0f} s later the new version is there: {said}, by way of {sorted(map(str, seen))}")
    expect(pc.version() == TO and not alive(first), "it has taken the place of the old one, which has closed")
    expect(pc.words() == words and json.loads((pc.config / "config.json").read_text())["name"] == "Kyra", "words and settings are as they were")
    time.sleep(25)  # it clears up after itself
    cache = {"mac": Path.home() / "Library/Caches/LibreWispr"}.get(kind, folder / "own/cache/librewispr") / "update"
    beside = [f.name for f in pc.at.parent.glob("*") if "LibreWispr" in f.name or "Talk" in f.name] + [f.name for f in pc.at.parent.glob(".*")]
    expect(not cache.exists() and not [n for n in beside if n.endswith((".new", ".old", "-new.app", ".aside"))], f"nothing is left lying around: {beside}")

    if kind != "deb":  # that one is tried from a folder first, and there's no way back afterwards
        pc.quit()
        settings = json.loads((pc.config / "config.json").read_text())
        (pc.config / "config.json").write_text(json.dumps({**settings, "updates_seen": {}}))
        pc.publish(BROKEN)
        pc.open()
        said = pc.wait(90, lambda s: s.get("button"))
        expect(said.get("version") == TO and said.get("button"), f"it finds {BROKEN}, which doesn't start: {said}")
        first = said.get("pid", 0)
        (folder / "click").touch()
        said = pc.wait(300, lambda s: s.get("pid") != first and s.get("step") == "failed")
        expect(said.get("version") == TO and said.get("step") == "failed" and "doesn't start" in said.get("why", ""), f"the old one comes back, and says why: {said}")
        expect(pc.version() == TO and pc.words() == words, "and is the one that is installed")
    pc.quit()
    left = pc.says().get("pid", 0)
    if left and alive(left) and not WINDOWS:
        os.kill(left, signal.SIGTERM)
    pc.github.close()


if __name__ == "__main__":
    what, folder, *kind = sys.argv[1:]
    folder = Path(folder).absolute()
    folder.mkdir(parents=True, exist_ok=True)
    if what == "build":
        build(folder, kind or (FROM, TO, BROKEN))
        sys.exit()
    kind = kind[0] if kind else "windows" if WINDOWS else "mac" if MAC else "appimage"
    if kind != "appimage" and not os.environ.get("CI"):
        sys.exit("This would replace the LibreWispr of this computer. It's for CI, or for a computer made for it: set CI=1 there")
    update(folder, kind)
    print(f"{len(failures)} failures" if failures else "all good")
    sys.exit(bool(failures))
