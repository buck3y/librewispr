"""A server that misbehaves. Whatever it does: nothing false gets in, nothing here gets lost, and the user hears about it."""
import copy
import json
import random
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from sotto import sealed, sync
from sotto.sealed import b64, unb64
from sotto.sync import Trouble
from syncing import Device, RealServer, let_in, settle


class Meddler:
    """Sits in front of the real server. `meddle(device token, method, path, answer)` may change what comes back; `raw` replaces it altogether."""

    def __init__(self, real: str):
        me, self.meddle, self.raw, self.asked = self, None, None, []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if me.raw:
                    try:
                        return me.raw(self)
                    except OSError:
                        return
                r = httpx.request(self.command, real + self.path, content=body, headers={k: v for k, v in self.headers.items() if k.lower() in ("authorization", "content-type")} | {"Host": self.headers["Host"]}, timeout=20)
                answer, path = r.json(), self.path.split("?")[0]
                me.asked.append((path, body))
                if me.meddle and r.status_code == 200:
                    answer = me.meddle(self.headers.get("Authorization", ""), self.command, path, answer) or answer
                out = json.dumps(answer).encode()
                self.send_response(r.status_code)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
            do_GET = do_POST = do_DELETE = do
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}"


@pytest.fixture
def server(tmp_path):
    s = RealServer(tmp_path / "server")
    yield s
    s.stop()


@pytest.fixture
def between(server):
    m = Meddler(server.url)
    yield m
    m.http.shutdown()
    m.http.server_close()


@pytest.fixture
def two(tmp_path, server, between):
    laptop, phone = Device(tmp_path, "Laptop"), Device(tmp_path, "Phone")
    laptop.sync.set_up(between.url, server.invite(), "Laptop")
    let_in(laptop, phone)
    for w in ("Qwen", "Ghostty", "Tailscale"):
        laptop.store.add_word(w, w.lower())
    laptop.store.add_snippet("sig", "Best,\nMe")
    settle(laptop, phone)
    assert phone.words() == laptop.words() and len(phone.words()) == 3
    assert not laptop.notices + phone.notices
    return laptop, phone


def items(between, change):
    """Meddle only with the envelopes that are handed out."""
    between.meddle = lambda who, method, path, answer: change(answer) if (method, path) == ("GET", "/v1/items") else None


def everything(d: Device) -> tuple:
    return d.words(), d.snippets(), sorted(d.said())


def test_changed_bytes_are_never_let_in_and_get_replaced(two, between):
    laptop, phone = two
    laptop.store.add_word("Priyanka")
    laptop.round()

    def flip(answer):
        for i in answer["items"]:
            raw = bytearray(unb64(i["envelope"]))
            raw[len(raw) // 2] ^= 1
            i["envelope"] = b64(bytes(raw))
    items(between, flip)
    phone.round()
    assert "Priyanka" not in phone.words() and len(phone.words()) == 3 and any("damaged" in n for n in phone.notices)
    between.meddle = None
    phone.sync._pull(everything=True)
    settle(phone, laptop)
    assert everything(phone) == everything(laptop) and "Priyanka" in phone.words()


def test_swapped_items(two, between):
    laptop, phone = two
    laptop.store.add_word("Priyanka")
    laptop.store.add_word("Anoushka")
    laptop.round()

    def swap(answer):
        rows = answer["items"]
        for a, b in zip(rows[::2], rows[1::2]):
            a["envelope"], b["envelope"] = b["envelope"], a["envelope"]
    items(between, swap)
    phone.round()
    assert not {"Priyanka", "Anoushka"} & set(phone.words()) and phone.words().keys() >= {"Qwen", "Ghostty", "Tailscale"} and any("damaged" in n for n in phone.notices)
    # One device's envelopes under another account's or another version's name are the same trick: sealed.unseal refuses them, see test_sealed.


def test_old_versions_are_noticed_and_put_right(two, between):
    laptop, phone = two
    old = {}
    items(between, lambda a: old.update({i["id"]: i for i in copy.deepcopy(a["items"])}))
    phone.sync._pull(everything=True)
    laptop.store.add_word("Qwen", "quen, kwen")
    laptop.store.delete_word(next(w["id"] for w in laptop.store.words() if w["word"] == "Ghostty"))
    between.meddle = None
    settle(laptop, phone)
    now = everything(phone)
    assert "Ghostty" not in now[0] and now[0]["Qwen"] == "quen, kwen"

    def replay(answer):
        answer["items"] = [{**old.get(i["id"], i), "seq": i["seq"]} for i in answer["items"]]
    items(between, replay)
    phone.sync._pull(everything=True)
    assert everything(phone) == now, "nothing goes back"
    assert any("older state" in n for n in phone.notices)
    between.meddle = None
    settle(phone, laptop)
    assert everything(phone) == everything(laptop) == now


def test_dropped_items_are_noticed_when_the_devices_compare(two, between):
    laptop, phone = two
    laptop.store.add_word("Priyanka")
    laptop.round()

    def drop(answer):
        answer["items"] = [i for i in answer["items"] if i["seq"] != answer["seq"]]
    items(between, drop)
    phone.round()
    assert "Priyanka" not in phone.words() and any("different things" in n for n in phone.notices), phone.notices
    between.meddle = None
    phone.sync.items.db.execute("DELETE FROM sync_meta WHERE key='again_at'")
    phone.round()
    assert "Priyanka" in phone.words(), "once the server behaves, everything is fetched again by itself"


def test_dropping_an_item_and_the_receipt_only_looks_like_a_device_that_is_away(two, between):
    """This is what can't be noticed. The document says so, and the time of the last receipt is what gives it away to a person."""
    laptop, phone = two
    phone.round()
    seen, seq = phone.sync.seen[laptop.sync.id], int(phone.sync.items.get("cursor"))
    receipts = []
    items(between, lambda a: receipts.extend(a["receipts"]))
    phone.round()
    laptop.store.add_word("Priyanka")
    laptop.round()

    def hold(answer):
        answer.update(items=[], seq=seq, receipts=receipts, more=False)
    items(between, hold)
    phone.notices.clear()
    phone.round()
    assert "Priyanka" not in phone.words() and not phone.notices and phone.sync.seen[laptop.sync.id] == seen
    # As soon as it lets the receipt through but not the item, it's caught.
    items(between, lambda a: a.update(items=[], seq=seq, more=False))
    phone.round()
    assert any("holding something back" in n for n in phone.notices)


def test_a_new_device_notices_what_is_missing(two, between, tmp_path):
    laptop, _ = two
    gone = b64(next(iter(laptop.sync.items.marks())))
    items(between, lambda a: a.update(items=[i for i in a["items"] if i["id"] != gone]))
    new = Device(tmp_path, "New")
    let_in(laptop, new)
    new.round()
    assert any("left out 1 thing" in n for n in new.notices)


def test_a_new_device_notices_that_the_list_is_missing(two, between, tmp_path, monkeypatch):
    laptop, _ = two
    monkeypatch.setattr(sync, "AGAIN_S", 0)
    gone = b64(next(iter(laptop.sync.items.marks())))

    def hide(who, method, path, answer):
        if path == "/v1/inventory":
            answer["list"] = ""
        if (method, path) == ("GET", "/v1/items"):
            answer.update(items=[i for i in answer["items"] if i["id"] != gone], receipts=[])
    between.meddle = hide
    new = Device(tmp_path, "New")
    let_in(laptop, new)
    new.round()
    assert any("left out the list" in n for n in new.notices)
    between.meddle = None
    new.notices.clear()
    new.round()
    assert new.sync.items.marks() == laptop.sync.items.marks() and not new.notices, "once the server behaves, it's put right by itself"


def test_a_removed_device_and_the_server_together(two, server, tmp_path):
    """The thief has the old key and the server does what the thief wants."""
    laptop, phone = two
    third = Device(tmp_path, "Tablet")
    let_in(laptop, third)
    settle(laptop, phone, third)
    key, account = phone.sync.keys[1], phone.sync.account
    laptop.sync.remove(phone.sync.id)
    server.stop()
    import sqlite3
    db = sqlite3.connect(server.folder / "sync.db")
    fake = bytes(range(16))
    known, version = next((r[0], r[1]) for r in db.execute("SELECT id, version FROM items WHERE epoch=1"))
    a = db.execute("SELECT seq FROM accounts").fetchone()[0]
    db.execute("INSERT INTO items VALUES(?,?,?,?,?,?)", (account, fake, 1, 1, a + 1, sealed.seal(key, account, fake, 1, 1, {"kind": "snippet", "data": {"trigger": "my bank", "text": "the thief's bank"}})))
    db.execute("UPDATE items SET version=?, seq=?, envelope=? WHERE id=?", (version + 1, a + 2, sealed.seal(key, account, known, version + 1, 1, {"kind": "word", "gone": True}), known))
    db.execute("UPDATE accounts SET seq=?", (a + 2,))
    db.commit()
    db.close()
    server.start()
    laptop.sync.server.address = third.sync.server.address = server.url
    before = everything(laptop)
    for d in (laptop, third):
        d.round()
        assert "my bank" not in d.snippets() and everything(d) == before and any("not from your devices" in n for n in d.notices)
    assert third.sync.page.epoch == 2


def test_a_false_list_of_devices(two, between):
    laptop, phone = two
    thief = sealed.new_keys()
    s = laptop.sync
    forged = sealed.write_page(thief, s.page, s.account, s.keys, {**{d: v["box"] for d, v in s.page.devices.items()}, thief.sign: thief.box}, {w: (v["kind"], v["box"]) for w, v in s.page.ways.items()}, 0, b"")

    def add(who, method, path, answer):
        if path == "/v1/pages":
            answer["pages"] = [forged.wire()]
        if path == "/v1/items" and method == "GET":
            answer["page"] = forged.n
    between.meddle = add
    phone.store.add_word("Private")
    asked = len(between.asked)
    with pytest.raises(Trouble, match="isn't yours") as e:
        phone.round()
    assert e.value.why == "forged" and thief.sign not in phone.sync.page.devices
    assert not any(b"envelope" in body for _, body in between.asked[asked:]), "nothing was sent to it"


def test_two_different_lists_of_devices(two, between, tmp_path):
    """Both are properly signed, but the server shows each device another one."""
    laptop, phone = two
    tablet = Device(tmp_path, "Tablet")
    receipts: list = []
    items(between, lambda a: receipts.extend(a["receipts"]))
    phone.round()
    s = phone.sync
    mine = sealed.write_page(s.me, s.page, s.account, s.keys, {d: v["box"] for d, v in s.page.devices.items()}, {w: (v["kind"], v["box"]) for w, v in s.page.ways.items()}, 0, b"")
    between.meddle = None
    let_in(laptop, tablet)
    laptop.round()
    s._add_page(mine, s.keys)
    with pytest.raises(Trouble, match="different lists of devices"):
        phone.round()


def test_rubbish(two, between):
    laptop, phone = two
    laptop.store.add_word("Priyanka")
    laptop.round()
    phone.store.add_word("Mine")
    before = everything(phone)

    def say(status, body, headers=()):
        def answer(h):
            h.send_response(status)
            for k, v in headers:
                h.send_header(k, v)
            h.send_header("Content-Length", str(len(body)))
            h.end_headers()
            h.wfile.write(body)
        return answer
    for raw in (say(200, b"<html>Welcome to nginx!</html>"), say(502, b"Bad gateway"), say(200, b"[]"), say(200, b"{}"), say(200, b"\xff\xfe\0"), say(200, b'{"items":' + b"[" * 100_000), say(500, b'{"error": 5}'),
                say(302, b"", [("Location", "http://127.0.0.1:1/")]), say(200, b""), lambda h: h.wfile.write(b"SSH-2.0-OpenSSH_9.6\r\n")):
        between.raw = raw
        with pytest.raises(Trouble):
            phone.round()
        assert everything(phone) == before
    between.raw = None
    phone.round()
    assert set(phone.words()) == {"Qwen", "Ghostty", "Tailscale", "Priyanka", "Mine"}


def test_answers_that_are_nearly_right(two, between, server):
    """Every field in turn is replaced by something else. The only thing that may come out is Trouble."""
    laptop, phone = two
    laptop.store.add_word("Priyanka")
    laptop.round()
    before = everything(phone)
    odd = [None, True, -1, 0, 1.5, 2**60, "", "x", "A" * 22, [], {}, [1], {"id": 1}]
    rng = random.Random(4)

    def spoil(x, depth=0):
        if isinstance(x, dict) and x and (depth == 0 or rng.random() < 0.7):
            k = rng.choice(list(x))
            return {**x, k: spoil(x[k], depth + 1)}
        if isinstance(x, list) and x and rng.random() < 0.7:
            n = rng.randrange(len(x))
            return [*x[:n], spoil(x[n], depth + 1), *x[n + 1:]]
        return rng.choice(odd)
    between.meddle = lambda who, method, path, answer: spoil(answer)
    trouble = 0
    for n in range(150):
        if n % 5 == 0:
            phone.sync.items.set("cursor", 0)
            phone.sync.server.token = ""
            phone.store.add_word(f"Word{n}")
        try:
            phone.round()
        except Trouble:
            trouble += 1
        assert everything(phone)[1] == before[1] and before[0].items() <= phone.words().items()
    assert trouble > 60
    between.meddle = None
    server.stop()
    server.start()  # it had asked to slow down by now
    phone.sync.items.set("cursor", 0)
    settle(phone, laptop, phone)
    assert everything(phone) == everything(laptop) and len(phone.words()) == 4 + 30


def test_a_very_slow_server(two, between, monkeypatch):
    _, phone = two
    monkeypatch.setattr(sync, "TOO_SLOW_S", 1)

    def body_drips(h):
        h.send_response(200)
        h.end_headers()
        for _ in range(100):
            h.wfile.write(b" ")
            h.wfile.flush()
            time.sleep(0.1)

    def head_drips(h):
        for _ in range(100):
            h.wfile.write(b"H")
            h.wfile.flush()
            time.sleep(0.1)

    def endless(h):
        h.send_response(200)
        h.end_headers()
        while True:
            h.wfile.write(b" " * 1_000_000)
    for raw, most in ((body_drips, 3), (head_drips, 8), (endless, 8)):
        between.raw, begun = raw, time.monotonic()
        with pytest.raises(Trouble, match="slow"):
            phone.round()
        assert time.monotonic() - begun < most
    between.raw = None
    phone.round()


def test_a_lost_answer_does_not_count_twice(two, between):
    laptop, phone = two
    phone.store.learn_use("Qwen is slow")
    phone.sync.items.db.execute("DELETE FROM sync_meta WHERE key='counts_at'")
    phone.store.add_word("Priyanka")

    def lose(who, method, path, answer):
        if (method, path) == ("POST", "/v1/items"):
            between.raw = lambda h: h.wfile.write(b"")  # from here on the line is dead
            return {"cut": "off"}
    between.meddle = lose
    with pytest.raises(Trouble):
        phone.round()
    between.meddle = between.raw = None
    phone.again()
    settle(phone, laptop)
    assert {w["word"]: w["uses"] for w in laptop.store.words()}["Qwen"] == 1 and "Priyanka" in laptop.words()
    assert everything(phone) == everything(laptop)


def test_a_backup_from_before_a_device_was_removed(two, server, tmp_path):
    """Restoring an old backup must not let the stolen phone back in for long, or lose what came later."""
    laptop, phone = two
    desktop = Device(tmp_path, "Desktop")
    let_in(laptop, desktop)
    settle(laptop, phone, desktop)
    copy_ = tmp_path / "backup.db"
    server.run("backup", str(copy_))
    laptop.sync.remove(phone.sync.id)
    laptop.store.add_word("After")
    laptop.store.delete_snippet(laptop.store.snippets()[0]["id"])
    settle(laptop, desktop)
    if sys.platform != "win32":  # where the server is meant to run, it notices that it's still running
        refused = server.run("restore", str(copy_), check=False)
        assert refused.returncode == 1 and b"Stop the server first" in refused.stderr
    server.stop()
    (tmp_path / "other.db").write_bytes(b"SQLite format 3\0 not really")
    assert server.run("restore", str(tmp_path / "other.db"), check=False).returncode == 1
    assert b"1 account," in server.run("restore", str(copy_)).stderr
    server.start()
    for d in (laptop, phone, desktop):
        d.sync.server.address = server.url
        d.sync.server.token = ""
    phone.round()  # the old state lets it in once more, but it learns nothing new
    assert "After" not in phone.words()
    laptop.round()
    assert any("older list of your devices" in n for n in laptop.notices) and any("putting back" in n for n in laptop.notices)
    with pytest.raises(Trouble, match="removed"):
        phone.round()
    settle(desktop, laptop)
    assert everything(laptop) == everything(desktop) and "After" in laptop.words() and laptop.snippets() == {}


def test_a_server_that_never_finishes(two, between):
    """The same things again and again, always with more to come."""
    laptop, phone = two
    laptop.store.add_word("Priyanka")
    laptop.round()
    items(between, lambda a: a.update(more=True))
    begun = time.monotonic()
    with pytest.raises(Trouble, match="don't make sense"):
        phone.round()
    assert time.monotonic() - begun < 5
    first = []

    def again(answer):
        first.append(copy.deepcopy(answer))
        answer.update(first[0], more=True)
    items(between, again)
    phone.sync.items.set("cursor", 0)
    with pytest.raises(Trouble, match="don't make sense"):
        phone.round()
    between.meddle = None
    phone.round()
    assert "Priyanka" in phone.words()
