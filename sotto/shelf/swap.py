"""Writing a file so that nothing can be lost: not in a power cut, not when somebody saves the same file at the same moment."""
from __future__ import annotations

import contextlib
import ctypes
import errno
import hashlib
import os
import secrets
import sys
import time
from pathlib import Path

from sotto_cli.places import MAC, WINDOWS

OURS = ".sotto-"  # how unfinished files begin


def read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except (FileNotFoundError, NotADirectoryError):
        return None


def mark(data: bytes | None) -> str:
    return hashlib.blake2b(data, digest_size=16).hexdigest() if data is not None else ""


def look(path: Path) -> str:
    """Changes when the file does, without reading it."""
    try:
        s = path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return ""
    return f"{s.st_mtime_ns} {s.st_size} {s.st_ino}"


def _settle(folder: Path) -> None:
    """After a rename: make sure that it's on the disk as well."""
    if WINDOWS:
        return
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    except OSError:  # some network drives can't
        pass
    finally:
        os.close(fd)


def _exchange(a: Path, b: Path) -> bool:
    """Two files trade places in one step, so that what was there can still be looked at. False where the system or the drive can't."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        if sys.platform.startswith("linux"):
            done = libc.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2) == 0  # AT_FDCWD, RENAME_EXCHANGE
        elif MAC:
            done = libc.renamex_np(os.fsencode(a), os.fsencode(b), 2) == 0  # RENAME_SWAP
        else:
            return False
    except (AttributeError, OSError):
        return False
    if not done and ctypes.get_errno() == errno.ENOENT:
        raise FileNotFoundError(str(b))
    return done


def write(path: Path, data: bytes, was: bytes | None) -> bytes | None:
    """Put `data` there in one step. `was` is what we think is there. If somebody has saved something else in the meantime, that stays where it is, and is returned."""
    if path.is_symlink():  # to a folder with dotfiles, for example. It stays a link
        path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    new = path.parent / f"{OURS}{secrets.token_hex(6)}"
    try:
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if was is None:
            try:  # nothing may be there. A link fails if something is; a rename would write over it
                os.link(new, path)
            except FileExistsError:
                return read(path)
            except OSError:  # a drive without links
                if path.exists():
                    return read(path)
                _replace(new, path)
        else:
            there = read(path)
            if there != was:
                return there if there is not None else b""
            if _exchange(new, path):
                found = read(new)
                if found != was:  # saved between the look and the exchange: back with it
                    _exchange(new, path)
                    return found
            else:
                _replace(new, path)
        _settle(path.parent)
        return None
    finally:
        with contextlib.suppress(OSError):
            new.unlink()


def _replace(new: Path, path: Path) -> None:
    for wait in (0.05, 0.2, 0.5, 0):  # on Windows, an editor or a virus scanner can have the file open for a moment
        try:
            return os.replace(new, path)
        except PermissionError:
            if not WINDOWS or not wait:
                raise
            time.sleep(wait)


def remove(path: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        path.unlink()
        _settle(path.parent)


def tidy(folder: Path) -> None:
    """Unfinished files that a crash left behind."""
    with contextlib.suppress(OSError):
        for f in folder.iterdir():
            if f.name.startswith(OURS) and f.is_file() and time.time() - f.stat().st_mtime > 60:
                f.unlink()


@contextlib.contextmanager
def alone(folder: Path, seconds: float = 5):
    """One program at a time writes here. Whoever has it doesn't have it for long; a drive that can't lock goes without."""
    try:
        file = open(os.open(folder / "lock", os.O_RDWR | os.O_CREAT, 0o600), "r+b")
    except OSError:  # it can only be read, or it's full. Then nobody else can write there either
        yield
        return
    held, end = False, time.monotonic() + seconds
    try:
        while not held:
            try:
                if WINDOWS:
                    import msvcrt
                    msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
            except OSError as e:
                if e.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    break  # no locks on this drive
                if time.monotonic() > end:
                    raise TimeoutError("another program is writing there") from None
                time.sleep(0.02)
        yield
    finally:
        if held and WINDOWS:
            with contextlib.suppress(OSError):
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
        file.close()
