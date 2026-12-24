"""The formats of sync against docs/sync-vectors.json, and what must never be accepted."""
import importlib.util
import json
from pathlib import Path

import pytest

from sotto import sealed, sync
from sotto.config import Config
from sotto.items import Items, Styles, agreed, lacks, merge
from sotto.sealed import Broken, H, Keys, b64, unb64
from sotto.store import Store

V = json.loads((Path(__file__).parents[1] / "docs/sync-vectors.json").read_text(encoding="utf-8"))
ACCOUNT, KEYS = unb64(V["account"]), {int(e): unb64(k) for e, k in V["content_keys"].items()}
WHO = {k["sign"]: Keys(unb64(k["sign_seed"]), unb64(k["box_secret"])) for k in [*V["devices"].values(), *V["phrase"]]}


def test_hashes_keys_and_phrases():
    for h in V["hash"]:
        assert b64(H(unb64(h["in"]), unb64(h.get("key", "")))) == h["out"]
    for k in V["kdf"]:
        assert b64(sealed.kdf(unb64(k["key"]), k["n"], k["label"].encode())) == k["out"]
    for p in V["phrase"]:
        assert sealed.phrase_of(unb64(p["entropy"])) == p["words"] and b64(sealed.entropy_of("  " + p["words"].upper() + "\n")) == p["entropy"]
        keys = sealed.phrase_keys(unb64(p["entropy"]))
        assert (b64(keys.sign_seed), b64(keys.sign), b64(keys.box)) == (p["sign_seed"], p["sign"], p["box"])
    for wrong in V["phrase_refused"]:
        with pytest.raises(Broken):
            sealed.entropy_of(wrong)
    assert sealed.phrase_of(bytes([0x80] * 16)) == "letter advice cage absurd amount doctor acoustic avoid letter advice cage above", "as BIP 39 has it"


def test_libsodium_agrees_about_the_key_derivation():
    import ctypes
    import ctypes.util
    if not (name := ctypes.util.find_library("sodium")):
        pytest.skip("no libsodium on this computer")
    lib, out = ctypes.CDLL(name), ctypes.create_string_buffer(32)
    lib.crypto_kdf_derive_from_key(out, 32, ctypes.c_uint64(7), b"sottosyn", KEYS[1])
    assert out.raw == sealed.kdf(KEYS[1], 7, b"sottosyn")


def test_envelopes():
    assert [[n, sealed.padded_size(n)] for n, _ in V["padding"]] == V["padding"]
    for e in V["envelopes"]:
        where = (KEYS[e["epoch"]], ACCOUNT, unb64(e["id"]), e["version"], e["epoch"])
        assert sealed.unseal(*where, unb64(e["envelope"])) == e["item"]
        assert b64(sealed.seal(*where, e["item"], unb64(e["nonce"]))) == e["envelope"] and b64(H(unb64(e["envelope"]))) == e["mark"]
    for e in V["envelopes_refused"]:
        with pytest.raises(Broken):
            sealed.unseal(KEYS[e["epoch"]], ACCOUNT, unb64(e["id"]), e["version"], e["epoch"], unb64(e["envelope"]))
    with pytest.raises(Broken):
        sealed.unseal(KEYS[1], bytes(16), unb64(V["envelopes"][0]["id"]), 3, 1, unb64(V["envelopes"][0]["envelope"]))


def test_whose_changes_are_in_it():
    for s in V["seen"]:
        assert {(False, False): "the same", (True, False): "newer", (False, True): "older", (True, True): "both"}[lacks(s["here"], s["there"]), lacks(s["there"], s["here"])] == s["is"]


@pytest.fixture
def items(tmp_path):
    Store(tmp_path / "sotto.db")
    i = Items(tmp_path / "sotto.db", Styles(Config(tmp_path / "config.json")))
    i.start(V["devices"]["laptop"]["sign"], "Laptop", ["words"])
    yield i
    i.db.close()


def test_items_that_open_and_are_damaged_all_the_same(items):
    for n, x in enumerate(V["items_refused"]):
        with pytest.raises(Broken), items:
            items.take(bytes([n] * 16), 1, bytes(32), x["item"])
    with items:
        items.take(bytes(16), 1, bytes(32), {**x["item"], "data": {"trigger": "a", "text": "b"}})


def test_the_next_version(items):
    items.kept.write("snippet", None, {"trigger": "a", "text": "b"})
    (id_, *_), = [x for batch in items.outgoing({}) for x in batch]
    for x in V["next_version"]:
        items.db.execute("UPDATE sync_items SET version=?, dirty=2 WHERE id=?", (x["newest_seen"], id_))
        there = {id_: x["on_the_server"]} if x["on_the_server"] != x["newest_seen"] else {}
        assert [(got, version, over) for batch in items.outgoing(there) for got, version, over, _ in batch] == [(id_, x["version"], x["over"])]


def test_two_devices_changed_the_same_thing():
    for m in V["merges"]:
        assert merge(m["kind"], agreed(m["base"] or {}), m["here"], m["there"]) == (m["becomes"], m["beside"]), m["what"]


def test_short_things_all_have_the_same_size_and_never_the_same_bytes():
    made = [sealed.seal(KEYS[1], ACCOUNT, bytes(16), 1, 1, {"kind": "word", "data": {"word": w}}) for w in ("I", "I", "Kubernetes")]
    assert len({len(m) for m in made}) == 1 and len(set(made)) == 3


def test_the_inventory():
    items = {unb64(i["id"]): (i["version"], unb64(i["mark"])) for i in V["inventory"]["items"]}
    raw = sealed.inventory(items)
    assert b64(raw) == V["inventory"]["list"] and b64(H(raw)) == V["inventory"]["hash"] and sealed.read_inventory(raw) == items
    for wrong in (raw[:-1], raw[56:] + raw[:56], raw[:56] * 2):
        with pytest.raises(Broken):
            sealed.read_inventory(wrong)


def test_the_register():
    pages = [sealed.read_page(p) for p in V["register"]["pages"]]
    assert [b64(p.hash) for p in pages] == V["register"]["hashes"] and [p.wire() for p in pages] == V["register"]["pages"]
    sealed.first(pages[0])
    for before, page in zip(pages, pages[1:]):
        sealed.follows(page, before)
    for o in V["register"]["opens"]:
        assert sealed.content_keys(pages[o["page"] - 1], WHO[o["who"]]) == {e: KEYS[e] for e in range(1, o["epochs"] + 1)}
    for o in V["register"]["stays_closed"]:
        with pytest.raises(Broken):
            sealed.content_keys(pages[o["page"] - 1], WHO[o["who"]])
    for r in V["register"]["refused"]:
        with pytest.raises(Broken):
            sealed.follows(sealed.read_page(r["page"]), pages[r["after"] - 1])
    phrase, second = (unb64(p["sign"]) for p in V["phrase"])
    assert [sealed.proven(p, phrase) for p in pages] == [True, False, False, False] and sealed.proven(pages[3], second)


def test_a_way_in_that_this_version_does_not_know_is_kept_and_gets_new_keys():
    one = sealed.read_page(V["register"]["pages"][0])
    laptop, later = WHO[V["devices"]["laptop"]["sign"]], sealed.new_keys()
    ways = {s: (w["kind"], w["box"]) for s, w in one.ways.items()} | {later.sign: ("password", later.box)}
    two = sealed.write_page(laptop, one, ACCOUNT, {1: KEYS[1]}, {laptop.sign: laptop.box}, ways, 0, b"", (later,))
    sealed.follows(two, one)
    assert two.ways[later.sign]["kind"] == "password" and sealed.content_keys(two, later) == {1: KEYS[1]}


def test_receipts_and_logging_in():
    r = sealed.read_receipt(V["receipt"], ACCOUNT)
    assert b64(r["device"]) == V["receipt"]["device"] and r["page"] == 3 and b64(r["inventory"]) == V["inventory"]["hash"]
    for wrong, account in [(w, ACCOUNT) for w in V["receipt"]["refused"]] + [(V["receipt"], bytes(16))]:
        with pytest.raises(Broken):
            sealed.read_receipt(wrong, account)
    got = V["login"]
    assert b64(sealed.login_proof(WHO[got["device"]], unb64(got["challenge"]), got["host"])) == got["sig"]


def test_addresses():
    for typed, address in V["addresses"]["good"].items():
        assert sync.check_address(typed) == sync.check_address(address) == address
    for wrong in V["addresses"]["wrong"]:
        with pytest.raises(sync.Trouble):
            sync.check_address(wrong)
    for x in V["login_hosts"]:
        assert sync._host(x["address"]) == sync._host(sync.check_address(x["address"])) == x["host"]


def test_joining():
    j = V["joining"]
    there, new = unb64(j["there"]), unb64(j["new"])
    assert b64(sealed.commitment(new)) == j["commit"]
    for way in ("link", "typed"):
        w = j[way]
        for mine in ("there_secret", "new_secret"):
            got = sealed.joining(unb64(j[mine]), j["room"], there, new, unb64(w["link_key"]))
            assert (b64(got.secret), got.number) == (w["secret"], w["number"]) and got.unlock(True, unb64(w["from_new"])) == j["hello"] and got.unlock(False, unb64(w["from_there"])) == j["welcome"]
        with pytest.raises(Broken):
            got.unlock(False, unb64(w["from_new"]))  # a message sent back to where it came from
    with pytest.raises(Broken):
        sealed.joining(unb64(j["there_secret"]), j["room"], there, bytes(32))  # a public key that would make the secret zero


def test_codes_and_numbers():
    assert [sync.room_code(r["typed"]) for r in V["rooms"]] == [r["room"] for r in V["rooms"]]
    assert [sealed.Joining(unb64(n["secret"])).number for n in V["numbers"]] == [n["number"] for n in V["numbers"]]


def test_the_file_is_what_this_version_makes():
    spec = importlib.util.spec_from_file_location("vectors", Path(__file__).parent / "tools/vectors.py")
    spec.loader.exec_module(tool := importlib.util.module_from_spec(spec))
    assert tool.make() == V, "the format changed: is that meant? Then run tests/tools/vectors.py, and change the document too"


def test_only_one_way_to_write_bytes():
    assert unb64("AAE") == b"\0\1"
    for wrong in ("AAE=", "AAF", "AA E", "A", "AA+/", None, 5, "é"):
        with pytest.raises(Broken):
            unb64(wrong)
