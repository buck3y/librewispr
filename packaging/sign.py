"""The project's update key: LibreWispr installs a new version by itself only if its SHA256SUMS.txt is signed with it.

    uv run python packaging/sign.py key FILE              once: makes the key pair. FILE is the private half, locked with a passphrase
    uv run python packaging/sign.py sign FILE FOLDER      for each release: checks the files in FOLDER against its SHA256SUMS.txt, and writes SHA256SUMS.txt.sig

Whoever has the private half and its passphrase can put a program on every computer that runs LibreWispr. It belongs on a USB stick or in a password manager, and never in a
repository, on GitHub, in one of its secrets, or in a chat. See CONTRIBUTING.md."""
from __future__ import annotations

import base64
import getpass
import json
import os
import re
import sys
from pathlib import Path

from nacl import bindings as sodium
from nacl import pwhash
from nacl.exceptions import CryptoError
from nacl.secret import SecretBox
from nacl.utils import random

sys.path.insert(0, str(Path(__file__).parents[1]))
from sotto import release  # noqa: E402


def _box(passphrase: str, salt: bytes) -> SecretBox:
    return SecretBox(pwhash.argon2id.kdf(32, passphrase.encode(), salt, pwhash.argon2id.OPSLIMIT_MODERATE, pwhash.argon2id.MEMLIMIT_MODERATE))


def make(to: Path, passphrase: str) -> str:
    """Writes the private half, and returns the public one."""
    to = to.absolute()
    if any((folder / ".git").exists() for folder in to.resolve().parents):
        raise SystemExit(f"{to.parent} is part of a repository. The private key must never be in one")
    if len(passphrase) < 12:
        raise SystemExit("The passphrase needs at least 12 characters")
    public, secret = sodium.crypto_sign_keypair()
    salt = random(pwhash.argon2id.SALTBYTES)
    locked = {"what": "The private update key of LibreWispr. Keep it secret", "public": base64.b64encode(public).decode(), "salt": base64.b64encode(salt).decode(),
              "key": base64.b64encode(_box(passphrase, salt).encrypt(secret[:32])).decode()}
    with os.fdopen(os.open(to, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(locked, f, indent=1)
    return locked["public"]


def unlock(file: Path, passphrase: str) -> bytes:
    locked = json.loads(file.read_text())
    try:
        return _box(passphrase, base64.b64decode(locked["salt"])).decrypt(base64.b64decode(locked["key"]))
    except CryptoError:
        raise SystemExit("That isn't the passphrase") from None


def look(folder: Path) -> list[str]:
    """Everything that's about to be signed for: each file that is listed is there and is the one that is meant, nothing else is, and all are of one version."""
    listed = dict(reversed(m) for m in re.findall(r"^([0-9a-f]{64}) [ *](\S+)$", (folder / release.LIST).read_text(), re.M))
    there = {f.name for f in folder.iterdir()} - {release.LIST, release.SIGNATURE}
    if not listed or there != set(listed):
        raise SystemExit(f"The list and the folder don't have the same files: {', '.join(sorted(there ^ set(listed))) or 'there are none'}")
    if wrong := [name for name, sha in listed.items() if release.digest(folder / name) != sha]:
        raise SystemExit(f"Not what the list says: {', '.join(wrong)}. Don't publish this")
    versions = {m[1] if (m := re.match(r"librewispr[-_]([0-9.]*[0-9])[-_]", name, re.I)) else "" for name in listed}
    if len(versions) != 1 or not release.number(*versions):
        raise SystemExit("These files aren't all of one version")
    return [*versions, *sorted(listed)]


def sign(folder: Path, seed: bytes) -> None:
    listed = (folder / release.LIST).read_bytes()
    signature = base64.b64encode(sodium.crypto_sign(listed, sodium.crypto_sign_seed_keypair(seed)[1])[:64]) + b"\n"
    for name in look(folder)[1:]:
        release.checksum(listed, signature, name)  # exactly what LibreWispr will do with it
    (folder / release.SIGNATURE).write_bytes(signature)


def main(args: list[str]) -> int:
    if len(args) == 2 and args[0] == "key":
        passphrase = getpass.getpass("A passphrase for the key, at least 12 characters: ")
        if getpass.getpass("The same again: ") != passphrase:
            raise SystemExit("Those were two different ones")
        public = make(Path(args[1]).expanduser(), passphrase)
        print(f'\nThe private key is in {args[1]}. Keep a second copy somewhere else: without it, no version can be signed any more.\n\nThis line goes into sotto/release.py:\n\nKEY = "{public}"')
        return 0
    if len(args) == 3 and args[0] == "sign":
        file, folder = Path(args[1]).expanduser(), Path(args[2])
        public = json.loads(file.read_text())["public"]
        if release.public() != release.public(public):
            raise SystemExit("KEY in sotto/release.py is another key, or empty. No copy of LibreWispr built from this would accept the signature")
        version, *names = look(folder)
        print(f"LibreWispr {version}:", *names, sep="\n  ")
        sign(folder, unlock(file, getpass.getpass("\nEverything matches the list. The passphrase signs it: ")))
        print(f"Signed. Now put it next to the other files: gh release upload v{version} {folder / release.SIGNATURE}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
