"""All of the cryptography behind sync, in one place: keys, envelopes, the register of devices, receipts, and letting a device in.

It only puts together what libsodium offers. The formats, and what they do and don't protect, are in docs/sync-protocol.md; docs/sync-vectors.json
has fixed examples for apps in other languages. Nothing here talks to the network or the database, and nothing should be changed without
changing those two."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from nacl import bindings as sodium
from nacl.exceptions import CryptoError
from nacl.utils import random

SMALLEST = 256       # envelopes hold at least this much, so that short things all look the same
BIGGEST = 2_000_000  # and at most this
TOP = 1 << 52        # versions and numbers beyond this are nonsense


class Broken(Exception):
    """Something isn't what it claims to be: damaged, or made by someone who isn't allowed to."""


# --- small tools ------------------------------------------------------------------------------------------

def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64(s: object, size: int | None = None) -> bytes:
    """Accepts only what b64() would have written, so that there's one way to write everything."""
    try:
        raw = base64.b64decode(s + "=" * (-len(s) % 4), altchars=b"-_", validate=True)
    except (ValueError, TypeError):
        raise Broken("not base64url") from None
    if b64(raw) != s or size is not None and len(raw) != size:
        raise Broken("not the right size")
    return raw


def H(raw: bytes, key: bytes = b"") -> bytes:
    return hashlib.blake2b(raw, digest_size=32, key=key).digest()


def kdf(key: bytes, n: int, label: bytes) -> bytes:
    """crypto_kdf_derive_from_key, which PyNaCl doesn't have. It's BLAKE2b with the number as salt and the label as personalisation."""
    assert len(key) == 32 and len(label) == 8
    return hashlib.blake2b(b"", digest_size=32, key=key, salt=n.to_bytes(8, "little") + bytes(8), person=label + bytes(8)).digest()


def u64(n: int) -> bytes:
    if type(n) is not int or not 0 <= n < TOP:
        raise Broken("not a number that makes sense")
    return n.to_bytes(8, "big")


def dumps(o: object) -> bytes:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")


def loads(raw: bytes) -> dict:
    try:
        got = json.loads(raw)
    except (ValueError, RecursionError):
        raise Broken("not JSON") from None
    if not isinstance(got, dict):
        raise Broken("not an object")
    return got


def lock(key: bytes, plain: bytes, bound: bytes, nonce: bytes | None = None) -> bytes:
    nonce = nonce or random(24)
    return nonce + sodium.crypto_aead_xchacha20poly1305_ietf_encrypt(plain, bound, nonce, key)


def unlock(key: bytes, locked: bytes, bound: bytes) -> bytes:
    if len(locked) < 24 + 16:
        raise Broken("too short")
    try:
        return sodium.crypto_aead_xchacha20poly1305_ietf_decrypt(locked[24:], bound, locked[:24], key)
    except CryptoError:
        raise Broken("doesn't open") from None


def signed_by(public: bytes, label: bytes, body: bytes, sig: bytes) -> bool:
    try:
        return len(public) == 32 and len(sig) == 64 and sodium.crypto_sign_open(sig + label + b"\0" + body, public) is not None
    except (CryptoError, ValueError):
        return False


# --- keys -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Keys:
    """A device, or the recovery phrase: one pair of keys for signing, one for receiving. Known to others by `sign`."""
    sign_seed: bytes
    box_secret: bytes

    @property
    def sign(self) -> bytes:
        return sodium.crypto_sign_seed_keypair(self.sign_seed)[0]

    @property
    def box(self) -> bytes:
        return sodium.crypto_scalarmult_base(self.box_secret)

    def signature(self, label: bytes, body: bytes) -> bytes:
        return sodium.crypto_sign(label + b"\0" + body, sodium.crypto_sign_seed_keypair(self.sign_seed)[1])[:64]

    def receive(self, sealed: bytes) -> bytes:
        try:
            key = sodium.crypto_box_seal_open(sealed, self.box, self.box_secret)
        except (CryptoError, ValueError, TypeError):
            raise Broken("the key isn't for this device") from None
        if len(key) != 32:
            raise Broken("not a key")
        return key


def new_keys() -> Keys:
    return Keys(random(32), random(32))


@lru_cache(maxsize=1)
def _words() -> list[str]:
    return (Path(__file__).parent / "data/bip39-en.txt").read_text(encoding="ascii").split()


def phrase_of(entropy: bytes) -> str:
    """16 bytes as 12 words. The last word also holds a check, so that a slip of the pen is noticed."""
    bits = int.from_bytes(entropy, "big") << 4 | hashlib.sha256(entropy).digest()[0] >> 4
    return " ".join(_words()[bits >> 11 * i & 2047] for i in reversed(range(12)))


def entropy_of(phrase: str) -> bytes:
    known, words = _words(), phrase.lower().split()
    if len(words) != 12:
        raise Broken(f"The phrase has 12 words. This has {len(words)}")
    bits = 0
    for w in words:
        if w not in known:
            raise Broken(f"\"{w[:20]}\" isn't one of the words. Check the spelling")
        bits = bits << 11 | known.index(w)
    entropy = (bits >> 4).to_bytes(16, "big")
    if phrase_of(entropy).split() != words:
        raise Broken("These words don't belong together. Check their order, and that none was misread")
    return entropy


def phrase_keys(entropy: bytes) -> Keys:
    master = H(b"sotto recovery 1\0" + entropy)
    # crypto_box_seed_keypair: the secret is the first half of the seed's SHA-512.
    return Keys(kdf(master, 1, b"sottorec"), hashlib.sha512(kdf(master, 2, b"sottorec")).digest()[:32])


# --- items ------------------------------------------------------------------------------------------------

def padded_size(n: int) -> int:
    """How long something of n bytes is made. Above the smallest size this is Padmé: at most 12% more."""
    if n <= SMALLEST:
        return SMALLEST
    e = n.bit_length() - 1
    low = (1 << e - e.bit_length()) - 1
    return n + low & ~low


def _bound(account: bytes, id_: bytes, version: int, epoch: int) -> bytes:
    if len(account) != 16 or len(id_) != 16:
        raise Broken("not an id")
    return b"sotto item 1\0" + account + id_ + u64(version) + u64(epoch)


def seal(content_key: bytes, account: bytes, id_: bytes, version: int, epoch: int, item: dict, nonce: bytes | None = None) -> bytes:
    plain = dumps(item) + b"\x80"
    if len(plain) > BIGGEST:
        raise ValueError("too big to sync")
    return b"\x01" + lock(kdf(content_key, 1, b"sottosyn"), plain.ljust(padded_size(len(plain)), b"\0"), _bound(account, id_, version, epoch), nonce)


def unseal(content_key: bytes, account: bytes, id_: bytes, version: int, epoch: int, envelope: bytes) -> dict:
    if envelope[:1] != b"\x01":
        raise Broken("an envelope of a kind that this version doesn't know")
    plain = unlock(kdf(content_key, 1, b"sottosyn"), envelope[1:], _bound(account, id_, version, epoch)).rstrip(b"\0")
    if plain[-1:] != b"\x80":
        raise Broken("badly padded")
    return loads(plain[:-1])


def inventory(marks: dict[bytes, tuple[int, bytes]]) -> bytes:
    """{id: (version, mark)} as the list that pages and receipts are about."""
    return b"".join(id_ + u64(version) + mark for id_, (version, mark) in sorted(marks.items()))


def read_inventory(raw: bytes) -> dict[bytes, tuple[int, bytes]]:
    if len(raw) % 56:
        raise Broken("not an inventory")
    rows = [raw[i:i + 56] for i in range(0, len(raw), 56)]
    if any(a[:16] >= b[:16] for a, b in zip(rows, rows[1:])):
        raise Broken("not in order")
    return {r[:16]: (int.from_bytes(r[16:24], "big"), r[24:]) for r in rows}


# --- the register -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Page:
    """One page of the register, already checked for form. `follows` checks whether it may come after another."""
    body: bytes
    by: bytes
    sig: bytes
    proofs: dict[bytes, bytes]
    account: bytes
    n: int
    before: bytes
    epoch: int
    devices: dict[bytes, dict]  # public signing key -> {"box", "key"}
    ways: dict[bytes, dict]     # the same, with "kind"
    past: bytes
    seq: int
    inventory: bytes

    @property
    def hash(self) -> bytes:
        return H(self.body)

    def wire(self) -> dict:
        return {"body": b64(self.body), "by": b64(self.by), "sig": b64(self.sig), "proofs": {b64(k): b64(v) for k, v in self.proofs.items()}}


def read_page(wire: object) -> Page:
    """Only the form. Whether to trust it is up to `follows`, `first` or `proven`."""
    try:
        body = unb64(wire["body"])
        b = loads(body)
        if b["v"] != 1:
            raise Broken("This account was changed by a newer LibreWispr. Update this one")

        def members(rows: list, more: tuple = ()) -> dict:
            got = {unb64(r["sign"], 32): {"box": unb64(r["box"], 32), "key": unb64(r["key"], 80), **{k: str(r[k]) for k in more}} for r in rows}
            if len(got) != len(rows) or len(rows) > 100:
                raise Broken("the same device twice")
            return got
        page = Page(body, unb64(wire["by"], 32), unb64(wire["sig"], 64), {unb64(k, 32): unb64(v, 64) for k, v in dict(wire["proofs"]).items()},
                    unb64(b["account"], 16), b["n"], unb64(b["before"]), b["epoch"], members(b["devices"]), members(b["ways"], ("kind",)),
                    unb64(b["past"]), b["seq"], unb64(b["inventory"], 32))
        for n in (page.n, page.epoch, page.seq):
            u64(n)
        return page
    except (KeyError, TypeError, AttributeError, IndexError):
        raise Broken("not a page") from None


def _signed(page: Page, before: Page) -> bool:
    return page.by in {**before.devices, **before.ways} and signed_by(page.by, b"sotto page 1", page.body, page.sig)


def proven(page: Page, way: bytes) -> bool:
    """Did the holder of this phrase take part in making this page?"""
    return way in page.ways and signed_by(way, b"sotto way 1", page.body, page.proofs.get(way, b""))


def first(page: Page) -> None:
    if page.n != 1 or page.epoch != 1 or page.before or not _signed(page, page) or not all(proven(page, w) for w in page.ways):
        raise Broken("not a first page")


def follows(page: Page, before: Page) -> None:
    """Raises unless `page` may come right after `before`."""
    if page.account != before.account or page.n != before.n + 1 or page.before != before.hash:
        raise Broken("doesn't belong after the page before it")
    if not _signed(page, before):
        raise Broken("not signed by one of your devices")
    gone = before.devices.keys() - page.devices.keys() or before.ways.keys() - page.ways.keys()
    if page.epoch not in ((before.epoch + 1,) if gone else (before.epoch, before.epoch + 1)):
        raise Broken("a device was removed without a new key")
    if any(page.devices[d]["box"] != before.devices[d]["box"] for d in page.devices.keys() & before.devices.keys()):
        raise Broken("a device's key was swapped")
    if not all(proven(page, w) for w in page.ways.keys() - before.ways.keys()):
        raise Broken("a way in was added without its proof")


def write_page(by: Keys, before: Page | None, account: bytes, contents: dict[int, bytes], devices: dict[bytes, bytes], ways: dict[bytes, tuple[str, bytes]],
               seq: int, inventory_: bytes, new_ways: tuple[Keys, ...] = ()) -> Page:
    """A new page. contents: every content key so far, by epoch; the highest one is handed to all `devices` and `ways` ({sign: box}, {sign: (kind, box)})."""
    epoch = max(contents)
    old = [b64(contents[e]) for e in range(1, epoch)]
    past = lock(kdf(contents[epoch], 2, b"sottosyn"), json.dumps(old).encode(), b"sotto past 1\0" + account + u64(epoch)) if old else b""

    def entry(sign: bytes, box: bytes) -> dict:
        return {"sign": b64(sign), "box": b64(box), "key": b64(sodium.crypto_box_seal(contents[epoch], box))}
    body = dumps({"v": 1, "account": b64(account), "n": before.n + 1 if before else 1, "before": b64(before.hash) if before else "", "epoch": epoch,
                  "devices": [entry(s, b) for s, b in devices.items()], "ways": [{"kind": k, **entry(s, b)} for s, (k, b) in ways.items()],
                  "past": b64(past), "seq": seq, "inventory": b64(H(inventory_))})
    return read_page({"body": b64(body), "by": b64(by.sign), "sig": b64(by.signature(b"sotto page 1", body)),
                      "proofs": {b64(w.sign): b64(w.signature(b"sotto way 1", body)) for w in new_ways}})


def content_keys(page: Page, me: Keys) -> dict[int, bytes]:
    """All content keys, for a device or a phrase that is on the page."""
    mine = page.devices.get(me.sign) or page.ways.get(me.sign)
    if not mine:
        raise Broken("this device isn't on the page")
    key = me.receive(mine["key"])
    if page.epoch == 1:
        return {1: key}
    try:
        old = json.loads(unlock(kdf(key, 2, b"sottosyn"), page.past, b"sotto past 1\0" + page.account + u64(page.epoch)))
        if len(old) != page.epoch - 1:
            raise Broken("earlier keys are missing")
        return {**{e: unb64(k, 32) for e, k in enumerate(old, 1)}, page.epoch: key}
    except (ValueError, TypeError):
        raise Broken("the earlier keys can't be read") from None


# --- receipts and logging in --------------------------------------------------------------------------------

def write_receipt(me: Keys, page: Page, seq: int, inventory_: bytes, at: int) -> dict:
    body = dumps({"v": 1, "account": b64(page.account), "device": b64(me.sign), "page": page.n, "page_hash": b64(page.hash), "seq": seq,
                  "inventory": b64(H(inventory_)), "at": at})
    return {"body": b64(body), "sig": b64(me.signature(b"sotto receipt 1", body))}


def read_receipt(wire: object, account: bytes) -> dict:
    """{"device", "page", "page_hash", "seq", "inventory", "at"}. Whether that device still belongs is for the caller to check."""
    try:
        body = unb64(wire["body"])
        r = loads(body)
        got = {"device": unb64(r["device"], 32), "page": r["page"], "page_hash": unb64(r["page_hash"], 32), "seq": r["seq"], "inventory": unb64(r["inventory"], 32), "at": r["at"]}
        for n in (got["page"], got["seq"], got["at"]):
            u64(n)
        if r["v"] != 1 or unb64(r["account"]) != account or not signed_by(got["device"], b"sotto receipt 1", body, unb64(wire["sig"], 64)):
            raise Broken("a receipt that nobody signed")
        return got
    except (KeyError, TypeError):
        raise Broken("not a receipt") from None


def login_proof(me: Keys, challenge: bytes, host: str) -> bytes:
    if len(challenge) != 32:
        raise Broken("not a challenge")
    return me.signature(b"sotto login 1", challenge + host.lower().encode())


# --- letting a device in ------------------------------------------------------------------------------------

def commitment(public: bytes) -> bytes:
    return H(b"sotto join commit 1\0" + public)


@dataclass(frozen=True)
class Joining:
    """What two devices share once they have swapped keys. If someone sits in between, their numbers differ."""
    secret: bytes

    @property
    def number(self) -> str:
        return f"{int.from_bytes(kdf(self.secret, 1, b'sottojoi')[:8], 'big') % 1_000_000:06}"

    def lock(self, from_new: bool, message: dict, nonce: bytes | None = None) -> bytes:
        return lock(kdf(self.secret, 2 if from_new else 3, b"sottojoi"), dumps(message), b"sotto join message 1\0", nonce)

    def unlock(self, from_new: bool, locked: bytes) -> dict:
        return loads(unlock(kdf(self.secret, 2 if from_new else 3, b"sottojoi"), locked, b"sotto join message 1\0"))


def joining(mine: bytes, room: str, there: bytes, new: bytes, link_key: bytes = b"") -> Joining:
    """mine: this side's secret. there, new: the public keys of the device that is already in, and of the new one."""
    other = new if sodium.crypto_scalarmult_base(mine) == there else there
    try:
        shared = sodium.crypto_scalarmult(mine, other)
    except (CryptoError, ValueError):
        raise Broken("not a key") from None
    return Joining(H(b"sotto join 1\0" + room.encode() + there + new + shared, link_key))


def same(a: bytes, b: bytes) -> bool:
    return hmac.compare_digest(a, b)
