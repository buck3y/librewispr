"""What counts as a new version from the project, and how it gets here. The files are stand-ins, see releases.py."""
import base64
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest
from releases import SEED, TEST_KEY, GitHub, listing, signed

from sotto import release, replace, updates
from sotto.release import DAMAGED, UNSIGNED, Trouble

NAME = "LibreWispr-99.0-x86_64.AppImage"
DATA = os.urandom(300_000)


@pytest.fixture
def github(monkeypatch, tmp_path):
    there = GitHub()
    there.stand_in(monkeypatch)
    monkeypatch.setattr(replace, "FOLDER", tmp_path / "update")
    there.files = there.publish("99.0", {NAME: DATA, "LibreWispr-99.0-setup.exe": b"x" * 2000})
    yield there
    there.close()


def get(name=NAME, room=2, step=lambda done, size: None, stopped=lambda: False):
    updates.fetch("v99.0", name, room, step, stopped)
    return replace.FOLDER / name


def fails(**how) -> str:
    with pytest.raises(Trouble) as e:
        get(**how)
    assert not (replace.FOLDER / how.get("name", NAME)).exists()  # nothing that could be mistaken for a checked file
    return str(e.value)


def test_no_test_key_and_nothing_made_up_in_the_program():
    assert release.KEY != TEST_KEY and (release.KEY == "" or len(release.public()) == 32)
    assert release.public("") == release.public("abc") == release.public("not a key") == release.public(base64.b64encode(b"short").decode()) == b""


def test_the_download_arrives_with_its_signed_list(github):
    seen = []
    at = get(step=lambda *a: seen.append(a))
    assert at.read_bytes() == DATA and seen[-1] == (len(DATA), len(DATA)) and [s[0] for s in seen] == sorted(s[0] for s in seen)
    assert (at.parent / "SHA256SUMS.txt").read_bytes() == github.files["SHA256SUMS.txt"]
    assert os.name == "nt" or at.parent.stat().st_mode & 0o777 == 0o700
    for _, path, headers in github.asked:
        assert "?" not in path or path.endswith("?token=1")  # which is GitHub's
        assert headers["User-Agent"] == "LibreWispr" and {k.lower() for k in headers} <= {"host", "accept", "accept-encoding", "connection", "user-agent"}


def test_a_changed_file_is_thrown_away(github):
    github.files[NAME] = DATA[:-1] + bytes([DATA[-1] ^ 1])
    assert fails() == DAMAGED and not list(replace.FOLDER.glob("*.part"))  # and the next try begins from nothing
    github.files[NAME] = DATA
    assert get().read_bytes() == DATA


def test_a_list_that_somebody_else_wrote(github):
    """Somebody gets into the account at GitHub. They can publish files and a list that fits, but not sign it."""
    evil = {NAME: b"evil" * 1000}
    for seed in (None, b"\1" * 32):
        github.releases["v99.0"] = {**evil, "SHA256SUMS.txt": listing(evil), "SHA256SUMS.txt.sig": github.files["SHA256SUMS.txt.sig"] if seed is None else signed(listing(evil), seed)}
        assert fails() == UNSIGNED
    assert not any(NAME in path for _, path, _ in github.asked)  # it isn't even fetched


@pytest.mark.parametrize("signature", [None, b"", b"\n", b"AAAA", b"x" * 88, b"\xff\xfe", base64.b64encode(bytes(64)), b"A" * 100_000])
def test_no_signature_or_nonsense(github, signature):
    if signature is None:
        del github.files["SHA256SUMS.txt.sig"]
    else:
        github.files["SHA256SUMS.txt.sig"] = signature
    assert fails() == UNSIGNED


def test_without_a_key_in_the_program_nothing_is_signed(github, monkeypatch):
    monkeypatch.setattr(release, "KEY", "")
    assert fails() == UNSIGNED


def test_the_list_of_an_older_release_cant_pass_for_a_newer_one(github):
    old = {"LibreWispr-0.9.3-x86_64.AppImage": b"old" * 1000}
    github.releases["v99.0"] = {NAME: b"old" * 1000, "SHA256SUMS.txt": listing(old), "SHA256SUMS.txt.sig": signed(listing(old))}  # signed for real, once
    assert fails() == "The new version has no file for this computer"


def test_a_name_that_is_listed_twice(github):
    twice = github.files["SHA256SUMS.txt"] + listing({NAME: b"another one"})
    github.files |= {"SHA256SUMS.txt": twice, "SHA256SUMS.txt.sig": signed(twice)}
    assert "no file for this computer" in fails()


def test_half_a_download_goes_on_where_it_was(github):
    github.cut = 100_000
    assert fails() == updates.CUT_OFF
    half = (replace.FOLDER / f"{NAME}.part").stat().st_size
    assert 0 < half <= 100_000
    assert get().read_bytes() == DATA
    assert github.asked[-1][2]["Range"] == f"bytes={half}-"


def test_half_a_download_of_another_file(github):
    """What is left from the last time doesn't belong to this one: it's noticed at the end, and the next try is clean."""
    replace.private(replace.FOLDER)
    (replace.FOLDER / f"{NAME}.part").write_bytes(b"z" * 5000)
    assert fails() == DAMAGED
    assert get().read_bytes() == DATA


def test_no_internet(github, monkeypatch):
    monkeypatch.setattr(updates, "FILES", "http://127.0.0.1:1/download/")
    monkeypatch.setattr(updates, "GITHUB", {"http://127.0.0.1:1"})
    assert fails() == updates.OFFLINE


def test_no_room(github, monkeypatch):
    monkeypatch.setattr(updates.shutil, "disk_usage", lambda at: type("Disk", (), {"free": 1000})())
    assert fails().startswith(replace.FULL) and not list(replace.FOLDER.glob("*.part"))


def test_the_disk_fills_up_on_the_way(github):
    def full(*a):
        raise OSError(28, "No space left on device")
    assert fails(step=full) == replace.FULL


def test_only_githubs_own_addresses(github, monkeypatch):
    for to in ("http://example.com/x", "https://github.com.example.com/x", "file:///etc/passwd", "https://github.com@example.com/x", "//example.com/x", "http://[::"):
        github.moved = to
        assert fails() == ("GitHub sent LibreWispr on to an address that isn't GitHub's" if to != "http://[::" else updates.CUT_OFF), to
    github.moved = f"{github.site}/download/v99.0/again"  # round and round
    assert fails() == updates.OFFLINE
    monkeypatch.undo()
    assert all(origin.startswith("https://") and origin.endswith(("github.com", ".githubusercontent.com")) for origin in updates.GITHUB)
    assert updates.URL.startswith("https://api.github.com/repos/librewispr-org/") and updates.FILES.startswith("https://github.com/librewispr-org/")


def test_sizes_have_a_limit(github, monkeypatch):
    monkeypatch.setattr(release, "MOST", 200_000)
    assert fails() == DAMAGED
    github.files["SHA256SUMS.txt"] = b"x" * 100_000
    assert fails() == UNSIGNED


def test_stopping_the_download(github):
    get(stopped=lambda: True)
    assert not (replace.FOLDER / NAME).exists()


@pytest.mark.skipif(os.name == "nt", reason="The user's profile is closed to others there")
def test_a_folder_that_others_can_write_to(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / "link").symlink_to(elsewhere)
    with pytest.raises(Trouble):
        replace.private(tmp_path / "link")
    elsewhere.chmod(0o777)
    assert replace.private(elsewhere).stat().st_mode & 0o777 == 0o700


@pytest.mark.skipif(os.name == "nt", reason="Made with links and pipes")
def test_a_link_or_a_pipe_is_no_file(tmp_path):
    (tmp_path / "file").write_bytes(DATA)
    (tmp_path / "link").symlink_to(tmp_path / "file")
    os.mkfifo(tmp_path / "pipe")
    for name in ("link", "pipe"):
        with pytest.raises((Trouble, OSError)):
            release.hold(tmp_path / name)


def test_a_copy_is_checked_as_it_is_written(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(DATA)
    release.take(a, b, release.digest(a))
    assert b.read_bytes() == DATA
    with pytest.raises(FileExistsError):  # nothing that's already there is written into
        release.take(a, b, release.digest(a))
    with pytest.raises(Trouble):
        release.take(a, tmp_path / "c", "0" * 64)
    assert not (tmp_path / "c").exists()


def test_the_number_of_a_folder_changes_with_everything_in_it(tmp_path):
    at = tmp_path / "App"
    (at / "in/side").mkdir(parents=True)
    (at / "in/a").write_text("one")
    seen = {release.digest(at)}
    (at / "in/a").write_text("two")
    seen.add(release.digest(at))
    (at / "in/side/b").write_text("")
    seen.add(release.digest(at))
    (at / "in/side/b").rename(at / "in/side/c")
    seen.add(release.digest(at))
    if os.name != "nt":
        (at / "in/a").chmod(0o755)
        seen.add(release.digest(at))
        (at / "in/link").symlink_to("a")
        seen.add(release.digest(at))
        (at / "in/folder").symlink_to("side")
        seen.add(release.digest(at))
        assert len(seen) == 7
    assert len(seen) >= 4 and release.digest(at) in seen


# --- packaging/sign.py ------------------------------------------------------------------------------------

@pytest.fixture
def signer():
    spec = importlib.util.spec_from_file_location("sign", Path(__file__).parents[1] / "packaging/sign.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_making_the_key_and_signing_a_release(signer, tmp_path, monkeypatch, capsys):
    file, folder, words = tmp_path / "update.key", tmp_path / "release", "correct horse battery"
    said = [words, words]
    monkeypatch.setattr(signer.getpass, "getpass", lambda _: said.pop(0))
    assert signer.main(["key", str(file)]) == 0
    public = capsys.readouterr().out.split('KEY = "')[1].split('"')[0]
    kept = json.loads(file.read_text())
    seed = signer.unlock(file, words)
    assert kept["public"] == public and base64.b64encode(seed).decode() not in file.read_text() and (os.name == "nt" or file.stat().st_mode & 0o777 == 0o600)
    with pytest.raises(FileExistsError):  # the key that is there isn't written over
        signer.make(file, words)

    folder.mkdir()
    files = {NAME: DATA, "librewispr_99.0_amd64.deb": b"deb"}
    for name, data in {**files, "SHA256SUMS.txt": listing(files)}.items():
        (folder / name).write_bytes(data)
    with pytest.raises(SystemExit, match="another key, or empty"):
        signer.main(["sign", str(file), str(folder)])
    monkeypatch.setattr(release, "KEY", public)
    said[:] = ["wrong"]
    with pytest.raises(SystemExit, match="isn't the passphrase"):
        signer.main(["sign", str(file), str(folder)])
    said[:] = [words]
    assert signer.main(["sign", str(file), str(folder)]) == 0 and "LibreWispr 99.0" in capsys.readouterr().out
    assert release.checksum((folder / "SHA256SUMS.txt").read_bytes(), (folder / "SHA256SUMS.txt.sig").read_bytes(), NAME) == release.digest(folder / NAME)


def test_it_signs_only_what_it_has_seen(signer, tmp_path, monkeypatch):
    monkeypatch.setattr(release, "KEY", TEST_KEY)
    (tmp_path / NAME).write_bytes(DATA)
    for listed, why in ((listing({NAME: b"something else"}), "Not what the list says"), (listing({NAME: DATA, "LibreWispr-99.0-setup.exe": b""}), "the same files"), (b"", "the same files")):
        (tmp_path / "SHA256SUMS.txt").write_bytes(listed)
        with pytest.raises(SystemExit, match=why):
            signer.sign(tmp_path, SEED)
    (tmp_path / "LibreWispr-98.0-setup.exe").write_bytes(b"")
    (tmp_path / "SHA256SUMS.txt").write_bytes(listing({NAME: DATA, "LibreWispr-98.0-setup.exe": b""}))
    with pytest.raises(SystemExit, match="one version"):
        signer.sign(tmp_path, SEED)
    assert not (tmp_path / "SHA256SUMS.txt.sig").exists()


def test_the_private_key_never_goes_into_a_repository(signer, tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path / "project")], check=True)
    (tmp_path / "project/deep").mkdir()
    with pytest.raises(SystemExit, match="never be in one"):
        signer.make(tmp_path / "project/deep/update.key", "correct horse battery")
    with pytest.raises(SystemExit, match="12 characters"):
        signer.make(tmp_path / "update.key", "short")
    assert not list(tmp_path.rglob("*.key"))
