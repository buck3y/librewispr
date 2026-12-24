"""The server by itself: who may do what, and how much. What it can't check is what is inside an envelope, and that is on purpose."""
import secrets
import socket
import sqlite3
import sys
from pathlib import Path

import httpx
import pytest

from sotto import sealed, sync
from sotto.sealed import b64
from syncing import HERE, RealServer

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="it runs in a Linux container, and .github/workflows/server.yml tries it there")


class Client:
    """The bare protocol, with everything that an honest app would never do."""

    def __init__(self, server: RealServer):
        self.server, self.me, self.account, self.key, self.token = server, sealed.new_keys(), secrets.token_bytes(16), secrets.token_bytes(32), ""
        phrase = sealed.new_keys()
        self.page = sealed.write_page(self.me, None, self.account, {1: self.key}, {self.me.sign: self.me.box}, {phrase.sign: ("phrase", phrase.box)}, 0, b"", (phrase,))

    def ask(self, method, path, body=None, status=200, headers=None, **query) -> dict:
        r = httpx.request(method, self.server.url + path, json=body, params=query, headers={"Authorization": f"Bearer {self.token or 'none'}", **(headers or {})}, timeout=20)
        assert r.status_code == status, (path, r.status_code, r.text)
        return r.json()

    def join(self) -> "Client":
        self.ask("POST", "/v1/accounts", {"invitation": self.server.invite(), "page": self.page.wire()})
        self.log_in()
        return self

    def log_in(self, status=200, host="127.0.0.1", **change) -> dict:
        challenge = sealed.unb64(self.ask("POST", "/v1/challenge", {})["challenge"])
        got = self.ask("POST", "/v1/login", {"device": b64(self.me.sign), "challenge": b64(challenge), "sig": b64(sealed.login_proof(self.me, challenge, host)), **change}, status)
        self.token = got.get("token", self.token)
        return got

    def put(self, *rows, status=200) -> dict:
        return self.ask("POST", "/v1/items", {"items": [{"id": b64(i), "version": v, "over": o, "epoch": e, "envelope": b64(x)} for i, v, o, e, x in rows]}, status)


@pytest.fixture
def server(tmp_path):
    s = RealServer(tmp_path / "server", SOTTO_ACCOUNT_MB="3")
    yield s
    s.stop()


def test_what_it_says_about_itself(server):
    r = httpx.get(server.url)
    assert "AGPL-3.0-or-later" in r.text and "github.com/librewispr-org/librewispr-app" in r.text and "waitress" not in str(r.headers).lower()
    assert httpx.get(server.url + "/health").json() == {"ok": True} and server.run("health").returncode == 0
    assert httpx.get(server.url + "/v1/nothing").status_code == 404 and httpx.get(server.url + "/../etc/passwd").status_code == 404


def test_nobody_gets_in_without_an_invitation(server):
    c = Client(server)
    for code in ("", "x", "00000-00000-00000-00000", None, 5):
        c.ask("POST", "/v1/accounts", {"invitation": code, "page": c.page.wire()}, 403)
    server.run("invite", "--days", "-1")  # already too old
    for path in ("/v1/pages", "/v1/items", "/v1/inventory"):
        assert c.ask("GET", path, status=401)["error"] == "log in"
    assert c.log_in(403)["error"] == "unknown"
    c.put(status=401)


def test_logging_in_needs_the_private_key_and_only_works_here(server):
    c, other = Client(server).join(), Client(server)
    assert c.log_in(403, host="another.example.com")["error"] == "signature", "a signature for another server is worth nothing here"
    assert c.log_in(403, sig=b64(bytes(64)))["error"] == "signature"
    other.me = sealed.Keys(other.me.sign_seed, other.me.box_secret)
    assert c.log_in(403, device=b64(other.me.sign))["error"] == "signature"
    challenge = c.ask("POST", "/v1/challenge", {})["challenge"]
    body = {"device": b64(c.me.sign), "challenge": challenge, "sig": b64(sealed.login_proof(c.me, sealed.unb64(challenge), "127.0.0.1"))}
    c.ask("POST", "/v1/login", body)
    assert c.ask("POST", "/v1/login", body, 403)["error"] == "signature", "each challenge works once"


def test_accounts_are_apart(server):
    a, b = Client(server).join(), Client(server).join()
    id_ = secrets.token_bytes(16)
    a.put((id_, 1, 0, 1, b"a" * 300))
    b.put((id_, 1, 0, 1, b"b" * 300))  # the same id in another account is another item
    assert [sealed.unb64(i["envelope"])[:1] for i in a.ask("GET", "/v1/items")["items"]] == [b"a"]
    assert a.ask("GET", "/v1/pages")["pages"] == [a.page.wire()]
    b.ask("POST", "/v1/pages", {"page": sealed.write_page(b.me, a.page, a.account, {1: b.key}, {b.me.sign: b.me.box}, {}, 0, b"").wire(), "list": "", "seq": 1}, 400)
    b.ask("DELETE", "/v1/account")
    assert b.ask("GET", "/v1/items", status=403)["error"] == "unknown" and len(a.ask("GET", "/v1/items")["items"]) == 1


def test_changes_come_in_order(server):
    c = Client(server).join()
    id_ = secrets.token_bytes(16)
    assert c.put((id_, 1, 0, 1, b"x" * 300))["seq"] == 1
    assert c.put((id_, 2, 0, 1, b"y" * 300)) == {"done": [], "behind": [{"id": b64(id_), "version": 1}], "seq": 1}
    c.put((id_, 1, 1, 1, b"y"), status=413)  # not newer
    assert c.put((id_, 2, 1, 2, b"y"), status=409)["error"] == "page"  # a key that isn't in use
    assert c.put((id_, 5, 1, 1, b"z" * 300))["done"] == [{"id": b64(id_), "seq": 2}]
    got = c.ask("GET", "/v1/items", after=1)
    assert [(i["version"], i["seq"]) for i in got["items"]] == [(5, 2)] and got["seq"] == 2 and not got["more"]
    for i in range(3):
        c.put(*((secrets.token_bytes(16), 1, 0, 1, b"x") for _ in range(400)))
    first = c.ask("GET", "/v1/items")
    assert len(first["items"]) == 500 and first["more"] and [i["seq"] for i in first["items"]] == sorted(i["seq"] for i in first["items"])


def test_a_removed_device_is_out_at_once(server):
    c = Client(server).join()
    second = Client(server)
    page = sealed.write_page(c.me, c.page, c.account, {1: c.key}, {c.me.sign: c.me.box, second.me.sign: second.me.box}, {w: (v["kind"], v["box"]) for w, v in c.page.ways.items()}, 0, b"")
    c.ask("POST", "/v1/pages", {"page": page.wire(), "list": "", "seq": 0})
    second.log_in()
    second.ask("GET", "/v1/items")
    out = sealed.write_page(c.me, page, c.account, {1: c.key, 2: secrets.token_bytes(32)}, {c.me.sign: c.me.box}, {w: (v["kind"], v["box"]) for w, v in c.page.ways.items()}, 0, b"")
    assert c.ask("POST", "/v1/pages", {"page": out.wire(), "list": "", "seq": 7}, 409)["error"] == "changed"
    c.ask("POST", "/v1/pages", {"page": out.wire(), "list": "", "seq": 0})
    assert second.ask("GET", "/v1/items", status=403)["error"] == "removed" and second.log_in(403)["error"] == "removed"
    back = sealed.write_page(second.me, out, c.account, {1: c.key, 2: c.key}, {second.me.sign: second.me.box}, {}, 0, b"")
    c.ask("POST", "/v1/pages", {"page": back.wire(), "list": "", "seq": 0}, 400)  # signed by the one who was removed, whoever hands it in


def test_nobody_takes_more_than_their_share(server):
    c = Client(server).join()
    big = secrets.token_bytes(16)
    c.put((big, 1, 0, 1, b"x" * 2_100_001), status=413)
    c.put((big, 1, 0, 1, b"x" * 2_000_000))
    full = c.put((secrets.token_bytes(16), 1, 0, 1, b"x" * 1_500_000), status=507)
    assert full == {"error": "full", "mb": 3} and len(c.ask("GET", "/v1/items")["items"]) == 1, "nothing of it is kept"
    c.put((big, 2, 1, 1, b"x"))  # getting smaller always works
    c.put((secrets.token_bytes(16), 1, 0, 1, b"x" * 1_500_000))
    r = httpx.post(server.url + "/v1/items", content=b"x" * 9_100_000, headers={"Authorization": f"Bearer {c.token}"})
    assert r.status_code == 413
    codes = [httpx.post(server.url + "/v1/accounts", json={"invitation": "x", "page": c.page.wire()}).status_code for _ in range(15)]
    assert 429 in codes


def test_the_list_of_everything_may_be_long(server):
    """Otherwise a device that was stolen couldn't be removed any more after some years of dictating."""
    c = Client(server).join()
    marks = {i.to_bytes(16, "big"): (1, bytes(32)) for i in range(200_000)}
    raw = sealed.inventory(marks)
    page = sealed.write_page(c.me, c.page, c.account, {1: c.key}, {c.me.sign: c.me.box}, {w: (v["kind"], v["box"]) for w, v in c.page.ways.items()}, 0, raw)
    c.ask("POST", "/v1/pages", {"page": page.wire(), "list": b64(raw), "seq": 0})
    app = sync.Server(server.url)
    app.token = c.token
    assert app.call("GET", "/v1/inventory")["list"] == b64(raw), "and the app takes it"
    head = {"Authorization": f"Bearer {c.token}"}
    assert httpx.post(server.url + "/v1/pages", content=b"x" * 40_000_001, headers=head).status_code == 413
    assert httpx.post(server.url + "/v1/items", content=b"x" * 9_000_001, headers=head).status_code == 413


def test_rooms(server):
    c, stranger = Client(server).join(), Client(server)
    stranger.ask("POST", "/v1/rooms", {}, 401)
    room = c.ask("POST", "/v1/rooms", {})["room"]
    stranger.ask("GET", "/v1/room", status=404, room="00000000")
    stranger.ask("POST", "/v1/room", {"room": room, "name": "commit", "note": "a"})
    stranger.ask("POST", "/v1/room", {"room": room, "name": "commit", "note": "a"})
    assert stranger.ask("POST", "/v1/room", {"room": room, "name": "commit", "note": "b"}, 409)["error"] == "taken"
    stranger.ask("POST", "/v1/room", {"room": room, "name": "anything", "note": "b"}, 400)
    stranger.ask("POST", "/v1/room", {"room": room, "name": "new", "note": "b" * 5000}, 400)
    assert c.ask("GET", "/v1/room", room=room)["notes"] == {"commit": "a"}


def test_nonsense_never_breaks_it(server):
    c = Client(server).join()
    for path in ("/v1/accounts", "/v1/challenge", "/v1/login", "/v1/pages", "/v1/items", "/v1/receipt", "/v1/room"):
        for body in (b"", b"[]", b"null", b"{", b"\xff", b'{"items": 5, "page": [], "device": {}, "body": 1, "room": []}', b"[" * 50_000, b'{"page": {"body": "AA", "by": "", "sig": "", "proofs": {}}}'):
            r = httpx.post(server.url + path, content=body, headers={"Authorization": f"Bearer {c.token}"})
            assert r.status_code in (200, 400, 403, 404, 429), (path, body[:30], r.status_code, r.text)
    assert httpx.get(server.url + "/v1/items?after=x", headers={"Authorization": f"Bearer {c.token}"}).status_code == 400
    s = socket.create_connection(("127.0.0.1", server.port))
    s.sendall(b"POST /v1/items HTTP/1.1\r\nHost: x\r\nContent-Length: 100\r\n\r\nhalf")  # and then silence
    assert httpx.get(server.url + "/health", timeout=5).status_code == 200
    s.close()
    assert b"Traceback" not in server.folder.with_suffix(".log").read_bytes()


def test_deleting_an_account_really_deletes(server):
    c = Client(server).join()
    marks = [secrets.token_bytes(300) for _ in range(50)]
    c.put(*((secrets.token_bytes(16), 1, 0, 1, m) for m in marks))
    held = lambda: b"".join(f.read_bytes() for f in server.folder.iterdir())  # noqa: E731
    assert marks[25][:100] in held()
    c.ask("DELETE", "/v1/account")
    assert not any(m[:100] in held() for m in marks), "also not as a remainder in the file"
    d = Client(server).join()
    d.put((secrets.token_bytes(16), 1, 0, 1, marks[0]))
    number = d.account.hex()
    assert number.encode() in server.run("accounts").stdout and server.run("remove", number).returncode == 0
    assert marks[0][:100] not in held() and server.run("remove", number, check=False).returncode == 1


def test_backup_while_it_runs_and_restore(server, tmp_path):
    c = Client(server).join()
    c.put((secrets.token_bytes(16), 1, 0, 1, b"kept" * 100))
    raw = server.run("backup", "-").stdout
    assert raw[:15] == b"SQLite format 3"
    assert server.run("restore", "-", input=raw, check=False).returncode == 1, "not while it runs"
    new = RealServer(tmp_path / "elsewhere")  # another server
    new.stop()
    assert b"isn't a backup" in new.run("restore", "-", input=b"rubbish", check=False).stderr
    assert b"Nothing was changed" in new.run("restore", "-", input=raw[:len(raw) // 2], check=False).stderr, "half a backup"
    assert b"complete: 1 account, 1 items" in new.run("check", "-", input=raw).stderr and new.run("accounts").stdout.strip() == b"0 accounts", "looking changes nothing"
    assert new.run("restore", "-", input=raw).returncode == 0
    new.start()
    c.server = new
    c.log_in()
    assert len(c.ask("GET", "/v1/items")["items"]) == 1
    new.stop()


def test_no_addresses_and_no_times_are_kept(server):
    c = Client(server).join()
    c.ask("GET", "/v1/items")
    schema = [r[0] for r in sqlite3.connect(server.folder / "sync.db").execute("SELECT sql FROM sqlite_master WHERE type='table'")]
    assert len(schema) == 7 and not any(w in s.lower() for s in schema for w in ("address", "ip ", "name", "time", "agent"))
    log = server.folder.with_suffix(".log").read_text()
    assert "127.0.0.1" not in log and "GET" not in log


def test_the_folder_is_marked_with_its_own_licence():
    here = Path(HERE / "server")
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in (here / "LICENSE").read_text(encoding="utf-8")
    for f in here.rglob("*.py"):
        assert f.read_text(encoding="utf-8").startswith("# SPDX-License-Identifier: AGPL-3.0-or-later"), f
    for f in Path(HERE / "sotto").rglob("*.py"):
        assert "sotto_server" not in f.read_text(encoding="utf-8"), "the app has nothing of the server in it"
