"""more_vectors.py DESKTOP   writes core/src/sharedTest/resources/sotto/sync-more-vectors.json: examples for what docs/sync-protocol.md left open when the
phone's sync was written from it, with the answers of the desktop app. They belong next to docs/sync-vectors.json, and use its keys."""
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

DESKTOP, HERE = Path(sys.argv[1]).resolve(), Path(__file__).parents[1]
sys.path.insert(0, str(DESKTOP))
from sotto import sealed  # noqa: E402
from sotto.items import agreed, merge  # noqa: E402
from sotto.sealed import H, b64, unb64  # noqa: E402
from sotto.sync import Trouble, check_address  # noqa: E402

V = json.loads((DESKTOP / "docs/sync-vectors.json").read_text(encoding="utf-8"))
key, account, id_, nonce = unb64(V["content_keys"]["1"]), unb64(V["account"]), unb64(V["envelopes"][0]["id"]), bytes(range(24))
out = {"about": "More examples for docs/sync-protocol.md, for what an app in another language can easily get wrong. Written by android/tools/more_vectors.py"}

# The byte 0x80 counts: JSON of 255 bytes fits into the smallest size, and one more doesn't.
out["envelopes"] = []
for size in (254, 255, 256, 271, 272):
    item = {"kind": "ignored", "data": {"word": ""}, "seen": {"cC1Z2SgN": 1}}
    item["data"]["word"] = "x" * (size - len(sealed.dumps(item)))
    e = sealed.seal(key, account, id_, 7, 1, item, nonce)
    out["envelopes"].append({"id": b64(id_), "version": 7, "epoch": 1, "nonce": b64(nonce), "json": size, "padded": len(e) - 1 - 24 - 16, "item": item, "envelope": b64(e), "mark": b64(H(e))})

# What is signed when logging in: the host as it is in the Host header, in lower case, without the port and without the brackets of IPv6.
out["login_hosts"] = [{"address": a, "host": h} for a, h in (("https://sync.example.com", "sync.example.com"), ("https://Sync.Example.COM:8443/sotto", "sync.example.com"), ("http://192.168.1.5:8000", "192.168.1.5"),
                                                              ("http://[fd00::1]:8000", "fd00::1"), ("https://m\u00fcller.example", "xn--mller-kva.example"))]
for x in out["login_hosts"][:4]:
    assert urlsplit(check_address(x["address"])).hostname == x["host"]

# Which addresses an app may use, and how it writes them.
good = {" sync.example.com/ ": "https://sync.example.com", "https://home.example.com:8443/sotto/": "https://home.example.com:8443/sotto", "http://192.168.1.5:8000": "http://192.168.1.5:8000", "http://10.0.0.7": "http://10.0.0.7",
        "http://172.16.3.4": "http://172.16.3.4", "http://100.90.1.2:8000": "http://100.90.1.2:8000", "http://localhost:8000": "http://localhost:8000", "http://box.local": "http://box.local", "http://[fd00::1]:8000": "http://[fd00::1]:8000"}
wrong = ["http://sync.example.com", "http://8.8.8.8", "http://172.32.0.1", "http://100.128.0.1", "http://box.local.example.com", "ftp://x", "", "https://", "http://a b", "https://me:pw@x.com", "https://x:99999999", "https://x.com/?a=b"]
for a, b in good.items():
    assert check_address(a) == b
for a in wrong:
    try:
        check_address(a)
        raise SystemExit(f"{a} is fine?")
    except Trouble:
        pass
out["addresses"] = {"good": good, "wrong": wrong}

# A room is 8 letters and digits. People type it: small letters, a dash, and O for 0 or I and L for 1, which never occur. This is what goes to the server and into `s`.
out["rooms"] = [{"typed": t, "room": t.upper().replace("-", "").replace(" ", "").replace("O", "0").replace("I", "1").replace("L", "1")} for t in ("K7QM2XPD", "k7qm-2xpd", " k7qm 2xpd ", "kOqm-lxpi")]

# Numbers have six digits, also when they are small.
n = 0
while not sealed.Joining(H(n.to_bytes(4, "big"))).number.startswith("00"):
    n += 1
out["numbers"] = [{"secret": b64(H(i.to_bytes(4, "big"))), "number": sealed.Joining(H(i.to_bytes(4, "big"))).number} for i in (0, 1, n)]

# Two devices changed the same thing. base: what both last had, or null if they never agreed on anything, as when both added the same word. there: from the server. here: on this device.
word = {"word": "Qwen", "sounds": "quen", "source": "used", "uses": 5, "near": {"model": 3}}
note = {"started": 1766570000.25, "title": "Call", "seconds": 60.0, "kind": "meeting", "written": "", "private": 0, "parts": [[0, 0.0, "", "Hello", 0.0]], "slides": [], "device": "A"}
said = {"ts": 1766570000.25, "raw": "hello", "text": "Hello", "app": "", "words": 1, "speech_s": 1.0, "latency_ms": 5, "polished": 1, "folder": "", "device": "A"}
people = {"started": 1.5, "voices": [[0, "s1"], [1, "s2"]], "names": {}, "device": "A"}
cases = [
    ("only one side changed it", "snippet", {"trigger": "sig", "text": "Best"}, {}, {"text": "Cheers"}),
    ("both changed a snippet", "snippet", {"trigger": "sig", "text": "Best"}, {"text": "Regards"}, {"text": "Cheers"}),
    ("both changed how it's misheard, and used it", "word", word, {"sounds": "quen, kwen", "uses": 7, "near": {"model": 4, "slow": 1}}, {"sounds": "queen, quen", "uses": 6, "near": {"model": 3, "fast": 2}}),
    ("both added the same word", "word", None, {"uses": 2, "source": "used"}, {"uses": 9, "source": "you", "sounds": ""}),
    ("a correction that was undone here", "heard", {"heard": "clothe", "typed": "Claude", "n": 1}, {"n": -1}, {"n": 2}),
    ("both learned the same correction before they met", "heard", None, {"heard": "clothe", "typed": "Claude", "n": -2}, {"heard": "clothe", "typed": "Claude", "n": 1}),
    ("wishes for a style", "style", {"category": "chat", "style": "casual", "note": ""}, {"style": "formal", "note": "Lower case"}, {"style": "very_casual", "note": "No emoji"}),
    ("one wish has the other in it", "style", {"category": "chat", "style": "casual", "note": ""}, {"note": "No emoji"}, {"note": "No emoji, and short"}),
    ("a dictation that was corrected on both", "history", said, {"text": "Hallo"}, {"text": "Hello there"}),
    ("title, notes and private", "note", note, {"title": "Salaries", "private": 1, "written": "A"}, {"title": "Budget", "written": "B"}),
    ("private switched on and off again there", "note", {**note, "private": 1}, {"private": 1}, {"private": 0}),
    ("names of the same speaker", "speakers", people, {"names": {"s1": "Dana", "s2": "Priya"}}, {"names": {"s1": "Dan"}}),
    ("parts of a recording", "note", note, {"parts": [[0, 0.0, "", "Hello", 0.0], [2, 9.0, "", "Here", 0.0]]}, {"parts": [[0, 0.0, "", "Hello!", 0.0], [1, 5.0, "", "There", 0.0]]}),
]
out["merges"] = []
for what, kind, base, here, there in cases:
    mine, theirs = {**(base or word if kind == "word" else base or {}), **here}, {**(base or word if kind == "word" else base or {}), **there}
    becomes, beside = merge(kind, agreed(base) if base else {}, mine, theirs)
    out["merges"].append({"what": what, "kind": kind, "base": base, "here": mine, "there": theirs, "becomes": becomes, "beside": beside})

# Items that open, and still have to be refused as damaged.
whole = {"kind": "snippet", "data": {"trigger": "a", "text": "b"}, "seen": {"cC1Z2SgN": 1}}
out["items_refused"] = [{"why": w, "item": i} for w, i in (
    ("no seen", {"kind": "snippet", "data": whole["data"]}), ("seen isn't numbers", {**whole, "seen": {"cC1Z2SgN": "1"}}), ("no kind", {"data": whole["data"], "seen": whole["seen"]}),
    ("a field is missing", {**whole, "data": {"trigger": "a"}}), ("no data, and not deleted either", {"kind": "snippet", "seen": whole["seen"]}))]

# The version of a change is higher than every version that this device has seen of the item, also when the server went back to an older one.
out["next_version"] = [{"newest_seen": a, "on_the_server": b, "over": b, "version": max(a, b) + 1} for a, b in ((0, 0), (3, 3), (7, 2), (5, 0))]

to = HERE / "core/src/sharedTest/resources/sotto/sync-more-vectors.json"
to.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print(f"{len(out['merges'])} merges and the rest written to {to.name}")
