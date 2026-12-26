"""Putting a new version in place, for each way of having installed LibreWispr. The helper is the real one, in a process of its own. The programs, the installers and the
systems' own tools are stand-ins, see releases.py. tests/tools/update.py does it with real installers on real systems."""
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import releases
from releases import app, listing, signed, write

from sotto import release, replace

pytestmark = pytest.mark.skipif(os.name == "nt", reason="The stand-ins are shell scripts")
OLD, NEW = "0.1", "99.0"


class Started:
    """Which programs were started. The last one may still be about to write it down: nobody waits for it, and on a busy Mac that takes a moment."""

    def __init__(self, file):
        self.file = file

    def now(self):
        return [line for line in self.file.read_text().splitlines() if not line.startswith("{")] if self.file.exists() else []

    def __eq__(self, those):
        end = time.monotonic() + 3
        while self.now() != those and time.monotonic() < end:
            time.sleep(0.02)
        return self.now() == those

    def __repr__(self):
        return repr(self.now())


class Place:
    """A computer with LibreWispr on it, and the files of a new version already downloaded."""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp, self.folder = tmp_path, tmp_path / "cache/librewispr/update"
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.bin = tmp_path / "bin"
        self.folder.mkdir(parents=True)
        self.env = {**releases.alone(), "XDG_CACHE_HOME": str(tmp_path / "cache"), "HOME": str(self.home), "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}
        self.patches = {}
        monkeypatch.setattr(replace, "FOLDER", self.folder)

    def tool(self, name: str, script: str) -> None:
        """One of the system's own programs. It writes down how it was called."""
        write(self.bin / name, f'#!/bin/sh\necho "{name} $*" >> "{self.tmp}/tools"\n{script}\n')

    tools = property(lambda s: (s.tmp / "tools").read_text().splitlines() if (s.tmp / "tools").exists() else [])
    started = property(lambda s: Started(s.tmp / "started"))
    result = property(lambda s: json.loads((s.folder / "result.json").read_text()))

    def bring(self, name: str, data: bytes, version: str = NEW) -> None:
        files = {name: data}
        for n, d in {**files, "SHA256SUMS.txt": listing(files), "SHA256SUMS.txt.sig": signed(listing(files))}.items():
            (self.folder / n).write_bytes(d)

    def helper(self, kind: str, at: Path, version: str = NEW, *args: str) -> subprocess.Popen:
        self.process = subprocess.Popen([*releases.helper(self.tmp / "helper", **self.patches), "finish-update", version, kind, str(at), "run", *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=self.env)
        return self.process

    def update(self, kind: str, at: Path, *args: str, between=lambda: None) -> int:
        """All of it, with the app saying go and closing."""
        p = self.helper(kind, at, NEW, *args)
        assert p.stdout.readline() == "ready\n", p.stdout.read()
        assert self.started == []  # and nothing has been touched
        between()
        p.stdin.write("go\n")
        p.stdin.flush()
        time.sleep(0.3)
        assert p.poll() is None and self.started == []  # the app is still closing
        p.stdin.close()
        return p.wait(30)

    def refuses(self, kind: str, at: Path, version: str = NEW) -> str:
        p = self.helper(kind, at, version)
        said = p.stdout.read().strip()
        assert p.wait(10) == 1 and self.started == [] and not (self.folder / "result.json").exists()
        return said


@pytest.fixture
def place(tmp_path, monkeypatch):
    p = Place(tmp_path, monkeypatch)
    yield p
    if hasattr(p, "process") and p.process.poll() is None:
        p.process.kill()


# --- one file, the AppImage ---------------------------------------------------------------------------------

IMAGE = f"LibreWispr-{NEW}-x86_64.AppImage"


@pytest.fixture
def image(place):
    place.at = write(place.tmp / "Apps/LibreWispr with spaces.AppImage", app(OLD, place.folder))
    place.bring(IMAGE, app(NEW, place.folder).encode())
    return place


def alone(at: Path) -> bool:
    return [f.name for f in at.parent.iterdir()] == [at.name]


def test_an_appimage_is_replaced_and_started(image):
    image.at.chmod(0o755)
    assert image.update("appimage", image.at) == 0
    assert image.at.read_text() == app(NEW, image.folder) and image.at.stat().st_mode & 0o777 == 0o755
    assert image.started == ["99.0 run"] and image.result == {"version": NEW, "why": ""} and alone(image.at)


def test_it_opens_again_as_it_was(image):
    assert image.update("appimage", image.at, "--hidden") == 0 and image.started == ["99.0 run --hidden"]


@pytest.mark.parametrize("new", ["crashes", "hangs"])
def test_a_new_version_that_doesnt_start_goes_again(image, new):
    script = {"crashes": app(NEW, image.folder, works=False), "hangs": app(NEW, image.folder).replace("exec sleep 1", "").replace(f'printf %s "{NEW}"', "exec sleep 60; :")}[new]
    image.bring(IMAGE, script.encode())
    assert image.update("appimage", image.at) == 1 and image.at.read_text() == app(OLD, image.folder) and alone(image.at)  # exactly as it was
    assert image.started == ["99.0 run", "0.1 run"] and image.result == {"version": NEW, "why": replace.NO_START}


@pytest.mark.parametrize("program", ["#!/bin/sh\nexit 1\n", "not a program", app("98.0", Path("/no/where/at/all"))])
def test_one_that_cant_start_here_is_noticed_before_anything_closes(image, program):
    image.bring(IMAGE, program.encode())
    assert image.refuses("appimage", image.at) == f"no {replace.NO_START}"
    assert image.at.read_text() == app(OLD, image.folder) and alone(image.at)


def test_the_app_closes_without_a_go(image):
    """Somebody chose Quit while the update was waiting, or LibreWispr crashed."""
    for said in ("", "g", "stop\n"):
        p = image.helper("appimage", image.at)
        assert p.stdout.readline() == "ready\n"
        p.stdin.write(said)
        p.stdin.close()
        assert p.wait(10) == 1
    assert image.at.read_text() == app(OLD, image.folder) and image.started == [] and alone(image.at)


def test_a_file_that_was_changed_after_the_download(image):
    with open(image.folder / IMAGE, "ab") as f:
        f.write(b"\necho evil\n")
    assert image.refuses("appimage", image.at) == f"no {release.DAMAGED}" and alone(image.at)


def test_a_file_that_is_changed_while_the_update_waits(image):
    """Between the check and the closing of the app, minutes can pass. So it's checked once more, right before."""
    def swap():
        with open(image.at.with_name(f".{image.at.name}.new"), "ab") as f:
            f.write(b"\necho evil\n")
    assert image.update("appimage", image.at, between=swap) == 1
    assert image.at.read_text() == app(OLD, image.folder) and image.started == ["0.1 run"] and image.result["why"] == release.DAMAGED and alone(image.at)


def test_a_list_that_was_changed_after_the_download(image):
    evil = {IMAGE: b"evil"}
    (image.folder / IMAGE).write_bytes(b"evil")
    (image.folder / "SHA256SUMS.txt").write_bytes(listing(evil))
    assert image.refuses("appimage", image.at) == f"no {release.UNSIGNED}"
    (image.folder / "SHA256SUMS.txt.sig").unlink()
    assert image.refuses("appimage", image.at).startswith("no ")


def test_never_an_older_version(image):
    for version in ("0.1", release.__version__, "0.9.4", "nonsense", "../../x"):
        image.bring(f"LibreWispr-{version}-x86_64.AppImage" if "/" not in version else IMAGE, app(version, image.folder).encode())
        assert image.refuses("appimage", image.at, version) == "no That isn't a newer version"


def test_a_disk_without_links_and_a_full_one(image, monkeypatch):
    monkeypatch.setattr(replace.os, "link", lambda *a: (_ for _ in ()).throw(PermissionError()))
    how = replace.AppImage(image.at)
    sha = release.digest(image.folder / IMAGE)
    how.prepare(image.folder / IMAGE, NEW, sha)
    how.replace(image.folder / IMAGE, sha)
    assert image.at.read_text() == app(NEW, image.folder)
    how.undo()
    assert image.at.read_text() == app(OLD, image.folder) and os.access(image.at, os.X_OK)

    def full(*a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(replace.release, "check", full)
    with pytest.raises(OSError) as e:
        how.prepare(image.folder / IMAGE, NEW, sha)
    assert replace.said(e.value) == replace.FULL and image.at.read_text() == app(OLD, image.folder)
    how.tidy()
    assert alone(image.at)


def test_which_file_is_this_appimage(tmp_path, monkeypatch):
    real, link, mount = write(tmp_path / "real/LibreWispr.AppImage", "x"), tmp_path / "bin/librewispr", tmp_path / "mount"
    link.parent.mkdir()
    link.symlink_to(real)
    mount.mkdir()
    monkeypatch.setattr(sys, "executable", str(mount / "usr/lib/sotto/sotto"))
    monkeypatch.setenv("APPIMAGE", str(link))
    monkeypatch.setenv("APPDIR", str(mount))
    assert replace.AppImage.here() == real  # the file, and not the link to it
    monkeypatch.setattr(sys, "executable", "/opt/sotto/sotto")  # started from a terminal that is an AppImage itself: that one stays as it is
    assert replace.AppImage.here() is None
    monkeypatch.setattr(sys, "executable", str(mount / "usr/lib/sotto/sotto"))
    if os.geteuid():
        real.parent.chmod(0o555)
        assert replace.AppImage.here() is None
        real.parent.chmod(0o755)
    monkeypatch.delenv("APPIMAGE")
    assert replace.AppImage.here() is None


def test_through_a_link(image):
    link = image.tmp / "bin/librewispr"
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(image.at)
    assert image.update("appimage", link.resolve()) == 0
    assert link.is_symlink() and link.read_text() == app(NEW, image.folder)


def test_a_checkout_of_the_source_isnt_replaced(monkeypatch):
    assert replace.way() is None
    monkeypatch.setattr(replace, "FROZEN", True)  # a packaged copy that was put somewhere by hand
    assert replace.way() is None


# --- Debian and Ubuntu -----------------------------------------------------------------------------------------

DEB = f"librewispr_{NEW}_amd64.deb"


@pytest.fixture
def deb(place):
    """`dpkg-deb` and `apt-get` know only one package: the program itself. `pkexec` asks nobody."""
    place.at = write(place.tmp / "opt/sotto/sotto", app(OLD, place.folder))
    place.bring(DEB, app(NEW, place.folder).encode())
    place.patches = {"Package.AT": f"Path({str(place.at)!r})", "os.geteuid": "lambda: 0", "SAFE": repr({"PATH": f"{place.bin}{os.pathsep}/usr/bin{os.pathsep}/bin"})}
    place.tool("dpkg-deb", f'mkdir -p "$3{place.at.parent}" && cp "$2" "$3{place.at}" && chmod 755 "$3{place.at}"')
    place.tool("pkexec", f'shift 2; exec "{place.tmp}/helper" "$@"')
    place.tool("apt-get", f'for file; do :; done; stat -c %a "$file" "$(dirname "$file")" >> "{place.tmp}/modes"; cp "$file" "{place.at}.dpkg-new" && chmod 755 "{place.at}.dpkg-new" && mv "{place.at}.dpkg-new" "{place.at}"')
    return place


def left() -> list[Path]:
    end = time.monotonic() + 3  # another test that runs side by side may have one there for a moment
    while (there := list(Path("/var/tmp").glob("librewispr-update-*"))) and time.monotonic() < end:
        time.sleep(0.02)
    return there


def test_the_package_is_installed_with_a_password(deb):
    before = left()
    assert deb.update("deb", deb.at) == 0
    assert deb.at.read_text() == app(NEW, deb.folder) and deb.started == ["99.0 run"]
    asked = next(t for t in deb.tools if t.startswith("pkexec"))
    assert asked == f"pkexec --disable-internal-agent {deb.at} install-update {deb.folder} {NEW} --wait"
    apt = next(t for t in deb.tools if t.startswith("apt-get")).split()
    assert apt[1:3] == ["install", "-y"] and "--no-remove" in apt and apt[-1].startswith("/var/tmp/librewispr-update-") and apt[-1].endswith(DEB)  # not the user's own file
    if sys.platform == "linux":
        assert (deb.tmp / "modes").read_text().split() == ["644", "755"]
    assert left() == before and not (deb.folder / "trial").exists()


def test_the_administrator_checks_a_copy_that_nobody_else_can_change(deb):
    """The file is swapped after the helper has checked it, while the question for the password is open."""
    deb.tool("pkexec", f'shift 2; echo evil >> "{deb.folder}/{DEB}"; exec "{deb.tmp}/helper" "$@"')
    assert deb.refuses("deb", deb.at) == f"no {release.DAMAGED}"
    assert deb.at.read_text() == app(OLD, deb.folder) and not any(t.startswith("apt-get") for t in deb.tools)


def test_swapped_after_the_administrator_has_looked(deb):
    def swap():
        (deb.folder / DEB).write_bytes(b"evil")
    assert deb.update("deb", deb.at, between=swap) == 0 and deb.at.read_text() == app(NEW, deb.folder)


@pytest.mark.parametrize("args", [("0.1",), (release.__version__,), ("98.0",)])
def test_the_administrator_installs_nothing_else(deb, args):
    """Whoever starts that part, with whatever they like, gets only what the project has signed, and nothing older."""
    r = subprocess.run([*releases.helper(deb.tmp / "helper", **deb.patches), "install-update", str(deb.folder), *args], capture_output=True, text=True, env=deb.env)
    assert r.returncode == 1 and r.stdout.strip() in ("That isn't a newer version", "The new version has no file for this computer") and deb.tools == []


def test_closing_the_question_changes_nothing(deb):
    deb.tool("pkexec", "exit 126")
    assert deb.refuses("deb", deb.at) == "no You closed the question for your password, so nothing was changed"
    assert deb.at.read_text() == app(OLD, deb.folder)


@pytest.mark.parametrize("why", ["exit 127", None])
def test_where_nobody_can_be_asked_there_is_one_line_for_a_terminal(deb, why):
    if why:
        deb.tool("pkexec", why)
    else:
        (deb.bin / "pkexec").unlink()
        for name in ("mkdir", "cp", "chmod", "sleep", "cat"):
            (deb.bin / name).symlink_to(shutil.which(name))
        deb.env["PATH"] = str(deb.bin)
    assert deb.refuses("deb", deb.at) == f"hand sudo librewispr install-update {deb.folder} {NEW}"
    r = subprocess.run([str(deb.tmp / "helper"), "install-update", str(deb.folder), NEW], capture_output=True, text=True, env=deb.env)  # what sudo starts
    assert r.returncode == 0 and r.stdout == f"Installing LibreWispr {NEW}\n" and deb.at.read_text() == app(NEW, deb.folder)


def test_apt_fails(deb):
    deb.tool("apt-get", "exit 100")
    assert deb.update("deb", deb.at) == 1
    assert deb.started == ["0.1 run"] and deb.result["why"] == "Your system couldn't install the new version" and deb.at.read_text() == app(OLD, deb.folder)


def test_a_package_that_cant_start_here_isnt_installed(deb):
    """It couldn't be undone. So it's tried first, from a folder."""
    deb.bring(DEB, b"#!/bin/sh\nexit 1\n")
    assert deb.refuses("deb", deb.at) == f"no {replace.NO_START}" and not any(t.startswith("pkexec") for t in deb.tools)


def test_only_an_administrator(tmp_path, capsys):
    if os.geteuid():
        assert replace.administer([str(tmp_path), NEW]) == 2 and "sudo librewispr" in capsys.readouterr().err
    assert replace.administer([]) == 2


# --- macOS ----------------------------------------------------------------------------------------------------

DMG = f"LibreWispr-{NEW}-{'apple-silicon' if platform.machine() == 'arm64' else 'intel'}.dmg"


def bundle(at: Path, script: str) -> Path:
    write(at / "Contents/MacOS/LibreWispr", script)
    (at / "Contents/Info.plist").write_text(script[:40])
    return at


@pytest.fixture
def mac(place):
    """The disk image is the program itself, and "mounting" it makes a folder of it."""
    place.at = bundle(place.tmp / "Applications/LibreWispr.app", app(OLD, place.folder))
    place.bring(DMG, app(NEW, place.folder).encode())
    place.tool("hdiutil", 'case $1 in attach) for file; do d=$at; at=$file; done; mkdir -p "$d/LibreWispr.app/Contents/MacOS" && cp "$file" "$d/LibreWispr.app/Contents/MacOS/LibreWispr" && chmod 755 "$d/LibreWispr.app/Contents/MacOS/LibreWispr" ;; *) for d; do :; done; rm -rf "$d/LibreWispr.app" ;; esac')
    place.tool("ditto", 'cp -R "$1" "$2"')
    place.tool("codesign", "exit 0")
    place.tool("xattr", "exit 0")
    place.tool("pkill", "exit 0")
    place.tool("open", 'app=$3; shift 4; "$app/Contents/MacOS/LibreWispr" "$@"')
    return place


def says(at: Path) -> str:
    return (at / "Contents/MacOS/LibreWispr").read_text().splitlines()[1][2:]


def test_the_app_on_a_mac_is_replaced_and_opened(mac):
    assert mac.update("mac", mac.at) == 0
    assert says(mac.at) == NEW and not (mac.at / "Contents/Info.plist").exists() and alone(mac.at)  # nothing of the old one is mixed in
    assert mac.started == ["99.0 run"]
    names = [t.split()[0] for t in mac.tools]
    assert names == ["hdiutil", "ditto", "hdiutil", "xattr", "codesign", "open"]
    assert mac.tools[3] == f"xattr -dr com.apple.quarantine {mac.at.with_name('.LibreWispr-new.app')}"  # only the copy that was checked
    assert mac.tools[5].startswith(f"open -n -W {mac.at} --args run")


def test_on_a_mac_the_old_one_comes_back(mac):
    mac.bring(DMG, app(NEW, mac.folder, works=False).encode())
    assert mac.update("mac", mac.at) == 1
    assert says(mac.at) == OLD and (mac.at / "Contents/Info.plist").exists() and alone(mac.at) and mac.started == ["99.0 run", "0.1 run"] and mac.result["why"] == replace.NO_START


@pytest.mark.parametrize("tool, why", [("hdiutil", "macOS couldn't open the file with the new version"), ("ditto", "macOS didn't let LibreWispr write to the Applications folder, or the disk is full"), ("codesign", release.DAMAGED)])
def test_on_a_mac_something_doesnt_work(mac, tool, why):
    mac.tool(tool, "exit 1")
    assert mac.refuses("mac", mac.at) == f"no {why}" and says(mac.at) == OLD and alone(mac.at)


def test_on_a_mac_the_copy_is_changed_while_the_update_waits(mac):
    def swap():
        write(mac.at.with_name(".LibreWispr-new.app") / "Contents/MacOS/more", "evil")
    assert mac.update("mac", mac.at, between=swap) == 1
    assert says(mac.at) == OLD and mac.started == ["0.1 run"] and mac.result["why"] == release.DAMAGED and alone(mac.at)


def test_the_swap_leaves_one_of_them_in_any_case(tmp_path, monkeypatch):
    a, b = bundle(tmp_path / "a.app", "#\n# a"), bundle(tmp_path / "b.app", "#\n# b")
    replace._swap(a, b)
    assert says(b) == "a" and says(a) == "b"
    monkeypatch.setattr(replace.ctypes, "CDLL", lambda *_: None)
    real, n = os.rename, []

    def second_fails(x, y):
        n.append(x)
        if len(n) == 2:
            raise PermissionError
        real(x, y)
    monkeypatch.setattr(replace.os, "rename", second_fails)
    with pytest.raises(OSError):
        replace._swap(a, b)
    assert says(b) == "a" and says(a) == "b"


def test_which_app_on_a_mac(tmp_path, monkeypatch):
    for at, good in ((tmp_path / "Applications", True), (tmp_path / "Downloads", False), (tmp_path / "AppTranslocation/x/d", False)):
        program = bundle(at / "LibreWispr.app", "") / "Contents/MacOS/LibreWispr"
        monkeypatch.setattr(sys, "executable", str(program))
        monkeypatch.setattr(replace.Path, "home", lambda: tmp_path.resolve())
        assert replace.App.here() == ((at / "LibreWispr.app").resolve() if good else None)


# --- Windows --------------------------------------------------------------------------------------------------

EXE = f"LibreWispr-{NEW}-setup.exe"


@pytest.fixture
def windows(place):
    """The setup is a script that puts new files into the folder."""
    place.at = place.tmp / "Programs/LibreWispr"
    install(place.at, OLD, place.folder)
    place.patches = {"_run": "lambda *cmd, wrong, _run=replace._run: _run('sh', *cmd, wrong=wrong)"}
    place.bring(EXE, setup(place, app(NEW, place.folder)))
    return place


def install(at: Path, version: str, folder: Path) -> None:
    write(at / "LibreWispr.exe", app(version, folder))
    write(at / "unins000.exe", "")
    write(at / "_internal/library.dll", version)


def setup(place, program: str, last: str = "exit 0") -> bytes:
    write(place.tmp / "new.exe", program)
    return f'''#!/bin/sh
echo "setup $*" >> "{place.tmp}/tools"
rm -rf "{place.at}/_internal"; mkdir "{place.at}/_internal"
cp "{place.tmp}/new.exe" "{place.at}/LibreWispr.exe"; echo {NEW} > "{place.at}/_internal/new.dll"
{last}
'''.encode()


def kept(place) -> None:
    how = replace.Setup(place.at)
    assert how.helper() == [str(place.folder / "old/sotto-cli.exe")]  # what the app does before


def test_the_setup_runs_silently_and_the_app_starts(windows):
    kept(windows)
    assert windows.update("windows", windows.at) == 0
    assert windows.started == ["99.0 run"] and [f.name for f in (windows.at / "_internal").iterdir()] == ["new.dll"]
    assert windows.tools == [f"setup /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /CLOSEAPPLICATIONS /NORESTARTAPPLICATIONS /DIR={windows.at} /LOG={windows.folder / 'setup.log'}"]


@pytest.mark.parametrize("how", ["setup fails halfway", "new version doesn't start"])
def test_on_windows_the_old_one_comes_back(windows, how):
    windows.bring(EXE, setup(windows, app(NEW, windows.folder, works=False), "exit 5" if how.startswith("setup") else "exit 0"))
    kept(windows)
    assert windows.update("windows", windows.at) == 1
    assert (windows.at / "LibreWispr.exe").read_text() == app(OLD, windows.folder) and [f.name for f in (windows.at / "_internal").iterdir()] == ["library.dll"]
    assert windows.started == (["0.1 run"] if how.startswith("setup") else ["99.0 run", "0.1 run"])
    assert windows.result["why"] == ("The setup of the new version didn't work" if how.startswith("setup") else replace.NO_START)


def test_on_windows_the_setup_is_changed_while_the_update_waits(windows):
    kept(windows)

    def swap():
        (windows.folder / EXE).write_bytes(b"#!/bin/sh\nexit 0\n")
    assert windows.update("windows", windows.at, between=swap) == 1
    assert windows.tools == [] and windows.started == ["0.1 run"] and windows.result["why"] == release.DAMAGED


def test_only_a_copy_that_came_with_a_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "LibreWispr.exe"))
    assert replace.Setup.here() is None
    (tmp_path / "unins000.exe").write_text("")
    assert replace.Setup.here() == tmp_path.resolve()


# --- two at once -----------------------------------------------------------------------------------------------

def test_the_new_one_was_opened_by_hand_at_the_same_moment(image):
    """The one that the helper starts finds another one running, and ends without a word. The other one says that it's there."""
    image.bring(IMAGE, app(NEW, image.folder).replace("run)", "run) exit 0 ;;\n  other)").encode())

    def by_hand():
        end = time.monotonic() + 10
        while time.monotonic() < end and image.at.read_text().splitlines()[1] != f"# {NEW}":
            time.sleep(0.05)
        time.sleep(1.5)
        (image.folder / "arrived").write_text(NEW)
    other = threading.Thread(target=by_hand)
    other.start()
    assert image.update("appimage", image.at) == 0
    other.join()
    assert image.at.read_text().splitlines()[1] == f"# {NEW}"
