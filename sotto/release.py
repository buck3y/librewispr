"""Is this file really a new version from the project? Asked before anything installs it, and asked again right before that.

A file counts only if its checksum is in the release's SHA256SUMS.txt, and that list carries a signature by the project's update key. The files come from GitHub, but GitHub
isn't what is trusted: whoever gets into the account there can publish a file, and still can't sign it. packaging/sign.py makes the key and the signature, see CONTRIBUTING.md.

There is no window, no setting and no network in here, because the part that an administrator has to do on Debian and Ubuntu runs this too."""
from __future__ import annotations

import base64
import hashlib
import os
import re
import stat
from pathlib import Path

from nacl import bindings as sodium
from nacl.exceptions import CryptoError

from . import __version__
from .system import WINDOWS

KEY = ""  # the public half of the update key, from packaging/sign.py. While it's empty, LibreWispr says that there is a new version and installs nothing
LIST, SIGNATURE = "SHA256SUMS.txt", "SHA256SUMS.txt.sig"
SMALL, MOST = 64_000, 2_000_000_000  # bytes: the list, and any file. More than that is nonsense, whoever sends it

UNSIGNED = "The new version isn't signed by the project, so LibreWispr didn't install it"
DAMAGED = "The file isn't the one that the project published, so LibreWispr threw it away"


class Trouble(Exception):
    """Why an update can't go on, as a sentence for the user."""


def number(version: str) -> tuple[int, ...]:
    """For comparing: 0.10 is newer than 0.9.4, and the same as 0.10.0. Empty for anything that isn't a plain version."""
    m = re.fullmatch(r"v?([0-9]{1,5}(?:\.[0-9]{1,5}){0,3})", version)
    parts = [int(n) for n in m[1].split(".")] if m else []
    while parts and not parts[-1]:
        parts.pop()
    return tuple(parts)


def newer(version: str, mine: str = __version__) -> bool:
    return bool(number(mine)) and number(version) > number(mine)


def public(key: str | None = None) -> bytes:
    """The project's public key, or nothing where there is none."""
    try:
        raw = base64.b64decode(KEY if key is None else key, validate=True)
    except ValueError:
        return b""
    return raw if len(raw) == 32 else b""


def checksum(listed: bytes, signature: bytes, name: str) -> str:
    """What the project's own list says about a file. Its name has the version in it, so the list of an older release can't pass for a newer one."""
    key = public()
    try:
        raw = base64.b64decode(signature.strip(), validate=True)
        if not key or len(raw) != 64:
            raise Trouble(UNSIGNED)
        sodium.crypto_sign_open(raw + listed, key)
    except (CryptoError, ValueError):
        raise Trouble(UNSIGNED) from None
    found = set(re.findall(rf"^([0-9a-f]{{64}}) [ *]{re.escape(name)}\r?$", listed.decode("ascii", "replace"), re.M))
    if len(found) != 1:
        raise Trouble("The new version has no file for this computer")
    return found.pop()


def hold(path: Path):
    """A file, open for reading. Windows keeps everybody from changing or replacing it for as long as it's open. Elsewhere it has to be a file, and no link to one."""
    if WINDOWS:
        import _winapi
        import msvcrt
        handle = _winapi.CreateFile(str(path), _winapi.GENERIC_READ, 1, 0, _winapi.OPEN_EXISTING, 0, 0)  # 1: others may read it too, and nothing else
        return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise Trouble(DAMAGED)
    return os.fdopen(fd, "rb")


def read(path: Path) -> bytes:
    """The list or its signature."""
    with hold(path) as f:
        return f.read(SMALL)


def check(f, sha: str, to=None) -> None:
    """Is this open file the one from the list? With `to`, it's written there on the way, so that what was checked is what was written."""
    seen, size = hashlib.sha256(), 0
    while (chunk := f.read(1 << 20)) and size <= MOST:
        seen.update(chunk)
        size += len(chunk)
        if to:
            to.write(chunk)
    if seen.hexdigest() != sha:
        raise Trouble(DAMAGED)


def take(path: Path, to: Path, sha: str, mode: int = 0o600) -> None:
    """A copy of a checked file, checked as it is written. Nothing may be there before."""
    out = os.open(to, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), mode)
    try:
        with os.fdopen(out, "wb") as new, hold(path) as f:
            check(f, sha, new)
            new.flush()
            os.fsync(new.fileno())
    except BaseException:
        to.unlink(missing_ok=True)
        raise


def digest(path: Path) -> str:
    """One number for a file, or for a folder with everything in it: names, contents, links, and what may be run."""
    if not path.is_dir() or path.is_symlink():
        with hold(path) as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    whole = hashlib.sha256()
    for at, folders, files in os.walk(path):
        folders.sort()
        for name in sorted([*files, *(f for f in folders if os.path.islink(os.path.join(at, f)))]):
            one = Path(at, name)
            what = "link " + os.readlink(one) if one.is_symlink() else f"{one.stat().st_mode & 0o111:o} {digest(one)}"
            whole.update(f"{one.relative_to(path)}\0{what}\0".encode("utf-8", "surrogateescape"))
    return whole.hexdigest()
