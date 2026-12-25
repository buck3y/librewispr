"""The installer script, with a pretend release in a folder and a home of its own. The real files are tried in CI, see build.yml."""
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "packaging/install.sh"
pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux") or platform.machine() != "x86_64", reason="for Linux")
APP = """#!/bin/sh
# Written by the LibreWispr installer. (This stands in for the AppImage.)
case $1 in
  --version) echo 9.9.9 ;;
  --help) echo "usage: librewispr, disconnect" ;;
  quit) [ -s "$HOME/running" ] || exit 1; echo quit >> "$HOME/ran"; sed -i 1d "$HOME/running" ;;
  *) echo "$*" >> "$HOME/ran" ;;
esac
"""


@pytest.fixture(params=[s for s in ("dash", "bash", "busybox") if shutil.which(s)])
def run(request, tmp_path):
    release, home = tmp_path / "release", tmp_path / "home"
    release.mkdir()
    home.mkdir()
    app = release / "LibreWispr-9.9.9-x86_64.AppImage"
    app.write_text(APP)
    (release / "SHA256SUMS.txt").write_text(f"{'0' * 64}  LibreWispr-9.9.9-setup.exe\n{hashlib.sha256(app.read_bytes()).hexdigest()}  {app.name}\n{'1' * 64}  librewispr_9.9.9_amd64.deb\n")
    # Whoever runs the tests may have LibreWispr from apt. The script must not see it, let alone stop it or take it away.
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in ("dpkg-query", "sudo", "apt-get"):
        (bin_ / name).write_text("#!/bin/sh\nexit 1\n")
        (bin_ / name).chmod(0o755)
    env = {"HOME": str(home), "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "SOTTO_FROM": release.as_uri(), "TMPDIR": str(tmp_path), "SOTTO_AS_ROOT": "1"}
    shell = ["busybox", "sh"] if request.param == "busybox" else [request.param]

    def go(*args, script=None):  # through standard input, as from curl
        return subprocess.run([*shell, "-s", "--", *args], input=script or SCRIPT.read_text(), capture_output=True, text=True, env=env, start_new_session=True)
    go.home, go.release, go.shell = home, release, request.param
    return go


def test_installs_once_and_goes_away(run):
    app = run.home / ".local/bin/librewispr"
    r = run("--appimage")
    assert r.returncode == 0 and "LibreWispr 9.9.9 is in" in r.stdout and "librewispr connect" in r.stdout, r.stderr
    assert app.read_text() == APP and os.access(app, os.X_OK)
    assert (run.home / "ran").read_text() == "install\n"  # nobody to ask, so nothing is connected
    r = run("--appimage")
    assert r.returncode == 0 and "already installed" in r.stdout and "Downloading" not in r.stdout
    r = run("--uninstall", "--yes")
    assert r.returncode == 0 and "LibreWispr is gone" in r.stdout and not app.exists()
    assert "disconnect" in (run.home / "ran").read_text()
    assert "isn't installed" in run("--uninstall").stdout
    assert not list(run.release.parent.glob("librewispr-install.*"))


def test_an_update_ends_the_old_version_and_starts_the_new_one(run):
    """The old one went on running, and starting LibreWispr only showed its window."""
    app, ran = run.home / ".local/bin/librewispr", run.home / "ran"
    app.parent.mkdir(parents=True)
    app.write_text(APP.replace("9.9.9", "0.9.4"))
    app.chmod(0o755)
    (run.home / "running").write_text("it takes a moment\nuntil it has gone\n")
    r = run("--appimage", "--no-connect")
    assert r.returncode == 0 and "the new version is started" in r.stdout and "recording has ended and is saved" in r.stdout and "Start it from" not in r.stdout, r.stderr
    end = time.monotonic() + 5
    while "--hidden" not in ran.read_text() and time.monotonic() < end:
        time.sleep(0.02)
    assert ran.read_text() == "install\nquit\nquit\n--hidden\n" and app.read_text() == APP
    app.write_text(APP.replace("9.9.9", "0.9.4"))
    (run.home / "running").write_text("it hangs\n" * 50)
    r = run("--appimage", "--no-connect", script=SCRIPT.read_text().replace("sleep 0.5", "sleep 0.01"))
    assert "The old version is still running" in r.stdout and "is started" not in r.stdout and "Start it from" in r.stdout


def test_an_update_on_a_mac_that_was_cut_off(run):
    """The next one copied the whole app into the half one, said that it worked, and left one that doesn't start."""
    if run.shell == "busybox":
        pytest.skip("it brings a uname and a cp of its own, and no Mac has it")
    apps, disk, bin_ = run.home / "Applications", run.release.parent / "disk", run.release.parent / "bin"
    for where, version in ((apps, "0.9.4"), (disk, "9.9.9")):
        inside = where / "LibreWispr.app/Contents/MacOS"
        inside.mkdir(parents=True)
        (inside / "LibreWispr").write_text(APP.replace("9.9.9", version))
        (inside / "LibreWispr").chmod(0o755)
        (inside.parent / "library").write_text(version)
    dmg = run.release / "LibreWispr-9.9.9-apple-silicon.dmg"
    dmg.write_text("dmg")
    (run.release / "SHA256SUMS.txt").write_text(f"{hashlib.sha256(b'dmg').hexdigest()}  {dmg.name}\n")
    for name, does in {"uname": "echo Darwin", "sw_vers": "echo 26.4", "sysctl": "echo 1", "defaults": "exit 1", "hdiutil": f'[ "$1" = attach ] && {shutil.which("cp")} -R {disk}/. "$6" || true',
                       "cp": f'for to; do :; done; mkdir -p "$to/Contents"; echo half > "$to/Contents/library"; {shutil.which("kill")} -9 $PPID'}.items():
        (bin_ / name).write_text(f"#!/bin/sh\n{does}\n")
        (bin_ / name).chmod(0o755)
    assert run("--yes", "--no-connect").returncode and (apps / "LibreWispr.app/Contents/library").read_text() == "0.9.4", "the old one still works"
    assert (apps / ".LibreWispr-new.app/Contents/library").read_text() == "half\n"
    (bin_ / "cp").unlink()
    r = run("--yes", "--no-connect")
    assert r.returncode == 0 and (apps / "LibreWispr.app/Contents/library").read_text() == "9.9.9", r.stderr
    assert len([p for p in apps.rglob("*") if p.is_file()]) == 2, "and nothing else is left there"


def test_a_wrong_checksum_is_refused(run):
    (run.release / "LibreWispr-9.9.9-x86_64.AppImage").write_text(APP + "echo something else\n")
    r = run("--appimage")
    assert r.returncode == 1 and "checksum" in r.stderr and not (run.home / ".local/bin/librewispr").exists()


def test_someone_elses_program_stays(run):
    app = run.home / ".local/bin/librewispr"
    app.parent.mkdir(parents=True)
    app.write_text("#!/bin/sh\necho hello\n")
    app.chmod(0o755)
    assert run("--appimage").returncode == 1 and "hello" in app.read_text()
    run("--uninstall", "--yes")
    assert "hello" in app.read_text()


def test_from_its_old_name(run):
    """It was called Sotto until 0.9: that file is replaced, and the command goes on working."""
    old, new = run.home / ".local/bin/sotto", run.home / ".local/bin/librewispr"
    old.parent.mkdir(parents=True)
    old.write_text(APP.replace("9.9.9", "0.6.0").replace("usage: librewispr", "usage: sotto"))
    old.chmod(0o755)
    r = run("--appimage")
    assert r.returncode == 0 and new.read_text() == APP and old.is_symlink() and old.read_text() == APP, r.stderr
    r = run("--uninstall", "--yes")
    assert r.returncode == 0 and "LibreWispr is gone" in r.stdout and not list(new.parent.iterdir()), r.stdout


def test_another_program_called_sotto_stays(run):
    other = run.home / ".local/bin/sotto"
    other.parent.mkdir(parents=True)
    other.write_text("#!/bin/sh\necho hello\n")
    other.chmod(0o755)
    assert run("--appimage").returncode == 0 and "hello" in other.read_text()
    run("--uninstall", "--yes")
    assert "hello" in other.read_text()


def test_half_a_script_does_nothing(run):
    text = SCRIPT.read_text()
    for part in (0.3, 0.7, 0.99):
        run(script=text[:int(len(text) * part)])
    assert not list(run.home.iterdir())


def test_nothing_to_download(run):
    shutil.rmtree(run.release)
    r = run("--appimage")
    assert r.returncode == 1 and "GitHub" in r.stderr and not list(run.home.iterdir())
