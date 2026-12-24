"""The installer script, with a pretend release in a folder and a home of its own. The real files are tried in CI, see build.yml."""
import hashlib
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "packaging/install.sh"
pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux") or platform.machine() != "x86_64", reason="for Linux")
APP = """#!/bin/sh
# Written by the Sotto installer. (This stands in for the AppImage.)
case $1 in
  --version) echo "Sotto Desktop 9.9.9, from here" ;;
  --help) echo "usage: sotto, disconnect" ;;
  *) echo "$*" >> "$HOME/ran" ;;
esac
"""


@pytest.fixture(params=[s for s in ("dash", "bash", "busybox") if shutil.which(s)])
def run(request, tmp_path):
    release, home = tmp_path / "release", tmp_path / "home"
    release.mkdir()
    home.mkdir()
    app = release / "Sotto-9.9.9-x86_64.AppImage"
    app.write_text(APP)
    (release / "SHA256SUMS.txt").write_text(f"{'0' * 64}  Sotto-9.9.9-setup.exe\n{hashlib.sha256(app.read_bytes()).hexdigest()}  {app.name}\n{'1' * 64}  sotto_9.9.9_amd64.deb\n")
    # Whoever runs the tests may have Sotto from apt. The script must not see it, let alone stop it or take it away.
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name in ("dpkg-query", "sudo", "apt-get"):
        (bin_ / name).write_text("#!/bin/sh\nexit 1\n")
        (bin_ / name).chmod(0o755)
    env = {"HOME": str(home), "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}", "SOTTO_FROM": release.as_uri(), "TMPDIR": str(tmp_path), "SOTTO_AS_ROOT": "1"}
    shell = ["busybox", "sh"] if request.param == "busybox" else [request.param]

    def go(*args, script=None):  # through standard input, as from curl
        return subprocess.run([*shell, "-s", "--", *args], input=script or SCRIPT.read_text(), capture_output=True, text=True, env=env, start_new_session=True)
    go.home, go.release = home, release
    return go


def test_installs_once_and_goes_away(run):
    sotto, command = run.home / ".local/bin/sotto-desktop", run.home / ".local/bin/sotto"
    r = run("--appimage")
    assert r.returncode == 0 and "Sotto 9.9.9 is in" in r.stdout and "sotto connect" in r.stdout, r.stderr
    assert sotto.read_text() == APP and os.access(sotto, os.X_OK) and command.readlink() == sotto  # the CLI comes along
    assert (run.home / "ran").read_text() == "install\n"  # nobody to ask, so nothing is connected
    r = run("--appimage")
    assert r.returncode == 0 and "already installed" in r.stdout and "Downloading" not in r.stdout
    r = run("--uninstall", "--yes")
    assert r.returncode == 0 and "Sotto is gone" in r.stdout and not sotto.exists() and not command.is_symlink()
    assert "disconnect" in (run.home / "ran").read_text()
    assert "isn't installed" in run("--uninstall").stdout
    assert not list(run.release.parent.glob("sotto-install.*"))


def test_a_wrong_checksum_is_refused(run):
    (run.release / "Sotto-9.9.9-x86_64.AppImage").write_text(APP + "echo something else\n")
    r = run("--appimage")
    assert r.returncode == 1 and "checksum" in r.stderr and not (run.home / ".local/bin/sotto-desktop").exists()


def test_someone_elses_program_stays(run):
    sotto = run.home / ".local/bin/sotto-desktop"
    sotto.parent.mkdir(parents=True)
    sotto.write_text("#!/bin/sh\necho hello\n")
    sotto.chmod(0o755)
    assert run("--appimage").returncode == 1 and "hello" in sotto.read_text()


def test_next_to_sotto_cli(run):
    """That was installed by itself. It stays, and so do the agents that it connected."""
    cli = run.home / ".local/bin/sotto"
    cli.parent.mkdir(parents=True)
    cli.write_text("#!/bin/sh\necho 'usage: sotto, disconnect'; echo \"cli $*\" >> \"$HOME/ran\"\n")
    cli.chmod(0o755)
    assert run("--appimage").returncode == 0 and (run.home / ".local/bin/sotto-desktop").exists() and "usage" in cli.read_text()
    r = run("--uninstall", "--yes")
    assert r.returncode == 0 and cli.exists() and not (run.home / ".local/bin/sotto-desktop").exists()
    assert "disconnect" not in (run.home / "ran").read_text()


def test_half_a_script_does_nothing(run):
    text = SCRIPT.read_text()
    for part in (0.3, 0.7, 0.99):
        run(script=text[:int(len(text) * part)])
    assert not list(run.home.iterdir())


def test_nothing_to_download(run):
    shutil.rmtree(run.release)
    r = run("--appimage")
    assert r.returncode == 1 and "GitHub" in r.stderr and not list(run.home.iterdir())
