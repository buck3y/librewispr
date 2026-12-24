"""Writes docs/sync-vectors.json: fixed examples of everything in sotto/sealed.py, for apps in other languages. Run it only when the format changes."""
import json
from pathlib import Path

from sotto import sealed
from sotto.sealed import H, Joining, Keys, b64, sodium

OUT = Path(__file__).parents[2] / "docs/sync-vectors.json"


def fixed(name: str, size: int = 32) -> bytes:
    """Bytes that look random and are the same every time. Real keys come from sealed.random."""
    return H(b"sotto test vectors: " + name.encode())[:size]


def seal_box(message: bytes, public: bytes) -> bytes:
    """crypto_box_seal with a one-time key that isn't random, so that the file doesn't change by itself."""
    once = H(b"one-time" + message + public)
    mine = sodium.crypto_scalarmult_base(once)
    nonce = __import__("hashlib").blake2b(mine + public, digest_size=24).digest()
    return mine + sodium.crypto_box(message, nonce, public, once)


def make() -> dict:
    count = iter(range(10**6))
    real = sealed.random, sodium.crypto_box_seal
    sealed.random, sodium.crypto_box_seal = lambda n: fixed(f"nonce {next(count)}", n), seal_box
    try:
        return _make()
    finally:
        sealed.random, sodium.crypto_box_seal = real


def _make() -> dict:
    laptop, phone, thief = (Keys(fixed(f"{n} sign"), fixed(f"{n} box")) for n in ("laptop", "phone", "thief"))
    entropy, entropy2 = fixed("phrase", 16), fixed("second phrase", 16)
    phrase, phrase2 = sealed.phrase_keys(entropy), sealed.phrase_keys(entropy2)
    account, id_, other = fixed("account", 16), fixed("item", 16), fixed("other item", 16)
    keys = {1: fixed("content key 1"), 2: fixed("content key 2"), 3: fixed("content key 3")}
    item = {"kind": "snippet", "data": {"trigger": "my café", "text": "Zoë’s, 12 Quay St\nask for “Sam” ☕"}}
    env = sealed.seal(keys[1], account, id_, 3, 1, item)
    env2 = sealed.seal(keys[2], account, other, 1, 2, {"kind": "word", "gone": True})
    long = sealed.seal(keys[2], account, other, 2, 2, {"kind": "snippet", "data": {"trigger": "long", "text": "word " * 100}})
    listed = {id_: (3, H(env)), other: (1, H(env2))}

    def names(*ks: Keys) -> dict:
        return {k.sign: k.box for k in ks}
    ways, ways2 = {phrase.sign: ("phrase", phrase.box)}, {phrase2.sign: ("phrase", phrase2.box)}
    one = sealed.write_page(laptop, None, account, {1: keys[1]}, names(laptop), ways, 0, b"", (phrase,))
    two = sealed.write_page(laptop, one, account, {1: keys[1]}, names(laptop, phone), ways, 1, sealed.inventory({id_: listed[id_]}))
    three = sealed.write_page(phone, two, account, {1: keys[1], 2: keys[2]}, names(phone), ways, 2, sealed.inventory(listed))
    four = sealed.write_page(phone, three, account, keys, names(phone), ways2, 2, sealed.inventory(listed), (phrase2,))

    def bent(page: dict, **change) -> dict:
        return {**page, **change}

    def flipped(raw: bytes, at: int) -> str:
        return b64(raw[:at] + bytes([raw[at] ^ 1]) + raw[at + 1:])
    refused = [
        ("signed by someone who isn't on the page before", 1, sealed.write_page(thief, one, account, {1: keys[1]}, names(laptop, thief), ways, 0, b"").wire()),
        ("one letter of the body changed", 1, bent(two.wire(), body=flipped(two.body, 60))),
        ("signature changed", 1, bent(two.wire(), sig=flipped(two.sig, 5))),
        ("a page left out", 1, three.wire()),
        ("a device removed without a new content key", 2, sealed.write_page(phone, two, account, {1: keys[1]}, names(phone), ways, 2, b"").wire()),
        ("a new phrase that didn't sign", 3, bent(four.wire(), proofs={})),
        ("signed by the device that was removed", 3, sealed.write_page(laptop, three, account, {1: keys[1], 2: keys[2]}, names(laptop, phone), ways, 2, b"").wire()),
        ("for another account", 1, sealed.write_page(laptop, one, fixed("another account", 16), {1: keys[1]}, names(laptop, phone), ways, 0, b"").wire()),
    ]
    a, b, link = fixed("joining: the device that is in"), fixed("joining: the new device"), fixed("link key")
    pa, pb = sodium.crypto_scalarmult_base(a), sodium.crypto_scalarmult_base(b)
    hello = {"name": "Pixel", "system": "android", "sign": b64(phone.sign), "box": b64(phone.box)}
    welcome = {"account": b64(account), "page": 2, "page_hash": b64(two.hash)}

    def joined(key: bytes) -> dict:
        j: Joining = sealed.joining(a, "K7QM2XPD", pa, pb, key)
        return {"link_key": b64(key), "secret": b64(j.secret), "number": j.number, "from_new": b64(j.lock(True, hello)), "from_there": b64(j.lock(False, welcome))}
    challenge = fixed("challenge")
    receipt = sealed.write_receipt(phone, three, 2, sealed.inventory(listed), 1766500000)
    return {
        "about": "Examples for docs/sync-protocol.md. Bytes are base64url without padding. These keys are public: never use them for anything real.",
        "hash": [{"in": b64(b"sotto"), "out": b64(H(b"sotto"))}, {"in": b64(b"sotto"), "key": b64(link), "out": b64(H(b"sotto", link))}],
        "kdf": [{"key": b64(keys[1]), "n": n, "label": label, "out": b64(sealed.kdf(keys[1], n, label.encode()))} for n, label in ((1, "sottosyn"), (2, "sottosyn"), (1, "sottorec"), (3, "sottojoi"))],
        "phrase": [{"entropy": b64(e), "words": sealed.phrase_of(e), "sign_seed": b64(k.sign_seed), "sign": b64(k.sign), "box_secret": b64(k.box_secret), "box": b64(k.box)} for e, k in ((entropy, phrase), (entropy2, phrase2))],
        "phrase_refused": ["abandon " * 12, "abandon " * 11 + "abuot", "abandon " * 11],
        "padding": [[n, sealed.padded_size(n)] for n in (0, 1, 255, 256, 257, 300, 1000, 1025, 5000, 65537, 1234567)],
        "devices": {n: {"sign_seed": b64(k.sign_seed), "sign": b64(k.sign), "box_secret": b64(k.box_secret), "box": b64(k.box)} for n, k in (("laptop", laptop), ("phone", phone))},
        "account": b64(account), "content_keys": {str(e): b64(k) for e, k in keys.items()},
        "envelopes": [{"id": b64(i), "version": v, "epoch": e, "nonce": b64(x[1:25]), "item": sealed.unseal(keys[e], account, i, v, e, x), "envelope": b64(x), "mark": b64(H(x))}
                      for i, v, e, x in ((id_, 3, 1, env), (other, 1, 2, env2), (other, 2, 2, long))],
        "envelopes_refused": [{"why": why, "id": b64(i), "version": v, "epoch": e, "envelope": s} for why, i, v, e, s in (
            ("one bit changed", id_, 3, 1, flipped(env, 40)), ("under another id", other, 3, 1, b64(env)), ("called a newer version", id_, 4, 1, b64(env)),
            ("called an older version", id_, 2, 1, b64(env)), ("another epoch", id_, 3, 2, b64(env)), ("cut short", id_, 3, 1, b64(env[:-1])), ("another format", id_, 3, 1, flipped(env, 0)))],
        "seen": [{"here": h, "there": t, "is": x} for h, t, x in (
            ({}, {"rJfFDzvT": 1}, "newer"), ({"rJfFDzvT": 1}, {"rJfFDzvT": 1}, "the same"), ({"rJfFDzvT": 1}, {"rJfFDzvT": 1, "qAjb-1Fo": 2}, "newer"),
            ({"rJfFDzvT": 2, "qAjb-1Fo": 1}, {"rJfFDzvT": 1, "qAjb-1Fo": 1}, "older"), ({"qAjb-1Fo": 1}, {}, "older"), ({"rJfFDzvT": 2}, {"rJfFDzvT": 1, "qAjb-1Fo": 1}, "both"))],
        "inventory": {"items": [{"id": b64(i), "version": v, "mark": b64(m)} for i, (v, m) in listed.items()], "list": b64(sealed.inventory(listed)), "hash": b64(H(sealed.inventory(listed)))},
        "register": {"pages": [p.wire() for p in (one, two, three, four)], "hashes": [b64(p.hash) for p in (one, two, three, four)],
                     "opens": [{"who": b64(k.sign), "page": n, "epochs": e} for k, n, e in ((laptop, 1, 1), (laptop, 2, 1), (phone, 2, 1), (phrase, 2, 1), (phone, 3, 2), (phrase, 3, 2), (phone, 4, 3), (phrase2, 4, 3))],
                     "stays_closed": [{"who": b64(k.sign), "page": n} for k, n in ((laptop, 3), (phrase, 4))],
                     "refused": [{"why": why, "after": n, "page": w} for why, n, w in refused]},
        "receipt": {**receipt, "device": b64(phone.sign), "refused": [bent(receipt, sig=flipped(sealed.unb64(receipt["sig"]), 9))]},
        "login": {"device": b64(phone.sign), "challenge": b64(challenge), "host": "sync.example.com", "sig": b64(sealed.login_proof(phone, challenge, "sync.example.com"))},
        "joining": {"room": "K7QM2XPD", "there_secret": b64(a), "there": b64(pa), "new_secret": b64(b), "new": b64(pb), "commit": b64(sealed.commitment(pb)),
                    "hello": hello, "welcome": welcome, "link": joined(link), "typed": joined(b"")},
    }


if __name__ == "__main__":
    OUT.write_text(json.dumps(make(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(OUT, OUT.stat().st_size)
