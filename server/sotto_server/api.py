# SPDX-License-Identifier: AGPL-3.0-or-later
"""What the server answers. Requests and answers are JSON, with bytes as base64url. The format is described in docs/sync-protocol.md.

The server checks who is asking, that changes come in order, and that nobody takes more than their share. It can't check what is inside an
envelope, and doesn't try to: that's what the devices do."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import sys
import threading
import time
import traceback
from urllib.parse import parse_qs, urlsplit

from nacl.exceptions import CryptoError
from nacl.signing import VerifyKey

from . import __version__
from .store import Store, code_hash, new_code

SOURCE = "https://github.com/librewispr-org/librewispr-app/tree/main/server"
BODY = 9_000_000       # bytes in one request
PAGE = 40_000_000      # and in one with a page of the register: the list of everything comes along, and this is enough for 500,000 things
ENVELOPE = 2_100_000   # bytes in one envelope
AT_ONCE = 500          # envelopes in one request
ANSWER = 4_000_000     # about how many bytes of envelopes go into one answer
DEVICES = 100
DAY, ROOM_S, CHALLENGE_S = 86400, 600, 120
TOP = 1 << 52


class Refuse(Exception):
    """The answer is no. `why` is a word for the app, `more` goes along with it."""

    def __init__(self, status: int, why: str, **more):
        super().__init__(why)
        self.status, self.answer = status, {"error": why, **more}


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def unb64(s, size: int | None = None) -> bytes:
    raw = base64.b64decode(s + "=" * (-len(s) % 4), altchars=b"-_", validate=True)
    if b64(raw) != s or size is not None and len(raw) != size:
        raise ValueError
    return raw


def number(n) -> int:
    if type(n) is not int or not 0 <= n < TOP:
        raise ValueError
    return n


def signed(device: bytes, label: bytes, body: bytes, sig: bytes) -> bool:
    try:
        VerifyKey(device).verify(label + b"\0" + body, sig)
        return True
    except (CryptoError, ValueError):
        return False


class Share:
    """So many requests a minute for each caller, with some room for bursts. Callers are kept in memory only, and only for a few minutes."""

    def __init__(self, a_minute: int):
        self.rate, self.most, self.left, self.lock = a_minute / 60, a_minute, {}, threading.Lock()

    def take(self, who) -> None:
        now = time.monotonic()
        with self.lock:
            if len(self.left) > 10_000:
                self.left = {k: v for k, v in self.left.items() if (now - v[1]) * self.rate < self.most}
            left, at = self.left.get(who, (self.most, now))
            left = min(self.most, left + (now - at) * self.rate)
            self.left[who] = (max(0, left - 1), now)
            if left < 1:
                raise Refuse(429, "slow down")


class Short:
    """Things that are forgotten after a while: logins, challenges and rooms. A restart forgets them all, and the devices just log in again."""

    def __init__(self, seconds: int, most: int):
        self.seconds, self.most, self.things, self.lock = seconds, most, {}, threading.Lock()

    def put(self, key, value) -> None:
        now = time.monotonic()
        with self.lock:
            if len(self.things) >= self.most:
                self.things = {k: v for k, v in self.things.items() if v[1] > now}
                if len(self.things) >= self.most:
                    raise Refuse(503, "busy")
            self.things[key] = (value, now + self.seconds)

    def get(self, key):
        value, until = self.things.get(key, (None, 0))
        return value if until > time.monotonic() else None

    def pop(self, key):
        with self.lock:
            value = self.get(key)
            self.things.pop(key, None)
            return value


class Server:
    def __init__(self, store: Store, account_mb: int = 500, log: bool = False):
        self.store, self.account_bytes, self.log = store, account_mb * 1_000_000, log
        self.logins, self.challenges, self.rooms = Short(DAY, 100_000), Short(CHALLENGE_S, 10_000), Short(ROOM_S, 1000)
        self.strangers, self.signups, self.members = Share(120), Share(10), Share(600)
        self.routes = {("GET", "/health"): self.health, ("POST", "/v1/accounts"): self.sign_up, ("POST", "/v1/challenge"): self.challenge, ("POST", "/v1/login"): self.log_in,
                       ("GET", "/v1/pages"): self.pages, ("POST", "/v1/pages"): self.add_page, ("GET", "/v1/inventory"): self.inventory,
                       ("GET", "/v1/items"): self.items, ("POST", "/v1/items"): self.put_items, ("POST", "/v1/receipt"): self.receipt,
                       ("POST", "/v1/rooms"): self.open_room, ("GET", "/v1/room"): self.look, ("POST", "/v1/room"): self.say, ("DELETE", "/v1/account"): self.delete}

    # --- plumbing -------------------------------------------------------------------
    def __call__(self, env, start):
        method, path = env["REQUEST_METHOD"], env.get("PATH_INFO", "")
        status, answer = 200, {}
        if (method, path) == ("GET", "/"):
            text = f"LibreWispr sync server {__version__}. It stores sealed envelopes that it can't open.\nFree software, AGPL-3.0-or-later. The source: {SOURCE}\n"
            start("200 OK", [("Content-Type", "text/plain; charset=utf-8")])
            return [text.encode()]
        try:
            route = self.routes.get((method, path))
            if not route:
                raise Refuse(404, "no such thing")
            size = int(env.get("CONTENT_LENGTH") or 0)
            if size > (PAGE if path == "/v1/pages" else BODY):
                raise Refuse(413, "too big")
            body = json.loads(env["wsgi.input"].read(size)) if method == "POST" else {k: v[0] for k, v in parse_qs(env.get("QUERY_STRING", "")).items()}
            if not isinstance(body, dict):
                raise ValueError
            answer = route(body, env) or {}
        except Refuse as no:
            status, answer = no.status, no.answer
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):  # not what the protocol says
            status, answer = 400, {"error": "not understood"}
        except Exception:
            traceback.print_exc()
            status, answer = 500, {"error": "server trouble"}
        if self.log and path != "/health":
            print(method, path, status, file=sys.stderr, flush=True)  # never who, and never what
        raw = json.dumps(answer, separators=(",", ":")).encode()
        start(f"{status} {'OK' if status == 200 else 'No'}", [("Content-Type", "application/json"), ("Content-Length", str(len(raw))), ("Cache-Control", "no-store")])
        return [raw]

    def member(self, env) -> tuple[bytes, bytes]:
        """The account and device that are asking. Raises if they aren't logged in, or were removed since."""
        token = env.get("HTTP_AUTHORIZATION", "").removeprefix("Bearer ")
        who = self.logins.get(hashlib.sha256(token.encode()).digest())
        if not who:
            raise Refuse(401, "log in")
        self.members.take(who[0])
        with self.store.open() as db:
            row = db.execute("SELECT active FROM devices WHERE account=? AND device=?", who).fetchone()
        if not row or not row["active"]:
            raise Refuse(403, "removed" if row else "unknown")
        return who

    def health(self, body, env):
        with self.store.open() as db:
            db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone()
        return {"ok": True}

    # --- signing up and logging in ----------------------------------------------------
    @staticmethod
    def read_page(wire: dict) -> dict:
        """The few things on a page that the server needs: who may log in from now on. Checks that it's signed, not whether it makes sense."""
        raw, by = unb64(wire["body"]), unb64(wire["by"], 32)
        page = json.loads(raw)
        who = [unb64(d["sign"], 32) for d in [*page["devices"], *page["ways"]]]
        if not signed(by, b"sotto page 1", raw, unb64(wire["sig"], 64)) or not 0 < len(who) <= DEVICES or len(raw) > 100_000 or len(wire["proofs"]) > DEVICES:
            raise ValueError
        proofs = {unb64(k, 32): unb64(v, 64) for k, v in wire["proofs"].items()}
        if not all(signed(k, b"sotto way 1", raw, v) for k, v in proofs.items()):
            raise ValueError
        keep = json.dumps({"body": wire["body"], "by": wire["by"], "sig": wire["sig"], "proofs": wire["proofs"]})
        return {"by": by, "who": who, "account": unb64(page["account"], 16), "n": number(page["n"]), "epoch": number(page["epoch"]), "inventory": unb64(page["inventory"], 32), "proofs": proofs, "keep": keep}

    @staticmethod
    def keep_page(db, p: dict, listed: bytes | None) -> None:
        a = p["account"]
        db.execute("INSERT INTO pages VALUES(?,?,?)", (a, p["n"], p["keep"]))
        db.execute("UPDATE devices SET active=0 WHERE account=?", (a,))
        db.executemany("INSERT INTO devices VALUES(?,?,1) ON CONFLICT DO UPDATE SET active=1", [(d, a) for d in p["who"]])
        db.execute("DELETE FROM receipts WHERE account=? AND device NOT IN (SELECT device FROM devices WHERE account=? AND active)", (a, a))
        db.execute("DELETE FROM inventories WHERE account=?", (a,))
        if listed is not None:
            db.execute("INSERT INTO inventories VALUES(?,?,?)", (a, p["n"], listed))

    def sign_up(self, body, env):
        self.signups.take(env.get("REMOTE_ADDR"))
        p = self.read_page(body["page"])
        if p["n"] != 1 or p["epoch"] != 1 or p["by"] not in p["who"] or len(p["who"]) != 1 + len(p["proofs"]):
            raise ValueError
        with self.store.open(write=True) as db:
            if not db.execute("DELETE FROM invitations WHERE code=? AND until>?", (code_hash(str(body["invitation"])), time.time())).rowcount:
                raise Refuse(403, "invitation")
            if db.execute("SELECT 1 FROM accounts WHERE id=?", (p["account"],)).fetchone():
                raise ValueError
            db.execute("INSERT INTO accounts(id, n, epoch) VALUES(?,1,1)", (p["account"],))
            self.keep_page(db, p, b"")

    def challenge(self, body, env):
        self.strangers.take(env.get("REMOTE_ADDR"))
        c = secrets.token_bytes(32)
        self.challenges.put(c, True)
        return {"challenge": b64(c)}

    def log_in(self, body, env):
        self.strangers.take(env.get("REMOTE_ADDR"))
        device, challenge = unb64(body["device"], 32), unb64(body["challenge"], 32)
        host = urlsplit("//" + env.get("HTTP_HOST", "")).hostname or ""  # a proxy has to pass on the name that the device used
        if not self.challenges.pop(challenge) or not signed(device, b"sotto login 1", challenge + host.encode(), unb64(body["sig"], 64)):
            raise Refuse(403, "signature", host=host)
        with self.store.open() as db:
            row = db.execute("SELECT account, active FROM devices WHERE device=? ORDER BY active DESC", (device,)).fetchone()
        if not row or not row["active"]:
            raise Refuse(403, "removed" if row else "unknown")
        token = secrets.token_urlsafe(32)
        self.logins.put(hashlib.sha256(token.encode()).digest(), (row["account"], device))
        return {"token": token, "account": b64(row["account"])}

    # --- the register -------------------------------------------------------------------
    def pages(self, body, env):
        account, _ = self.member(env)
        with self.store.open() as db:
            rows = db.execute("SELECT page FROM pages WHERE account=? AND n>? ORDER BY n LIMIT 200", (account, int(body.get("after", 0)))).fetchall()
            n = db.execute("SELECT n FROM accounts WHERE id=?", (account,)).fetchone()["n"]
        return {"pages": [json.loads(r["page"]) for r in rows], "page": n}

    def inventory(self, body, env):
        account, _ = self.member(env)
        with self.store.open() as db:
            row = db.execute("SELECT n, list FROM inventories WHERE account=?", (account,)).fetchone()
        return {"page": row["n"], "list": b64(row["list"])} if row else {"page": 0, "list": ""}

    def add_page(self, body, env):
        """The next page, and nothing may have changed since the device looked. The devices on it, and only they, may log in from now on."""
        account, _ = self.member(env)
        p, listed = self.read_page(body["page"]), None if body.get("list") is None else unb64(body["list"])
        if p["account"] != account or listed is not None and hashlib.blake2b(listed, digest_size=32).digest() != p["inventory"]:
            raise ValueError
        with self.store.open(write=True) as db:
            now = db.execute("SELECT n, seq, epoch FROM accounts WHERE id=?", (account,)).fetchone()
            by = db.execute("SELECT active FROM devices WHERE account=? AND device=?", (account, p["by"])).fetchone()
            if p["n"] != now["n"] + 1 or number(body["seq"]) != now["seq"]:
                raise Refuse(409, "changed")
            if not by or not by["active"] or p["epoch"] not in (now["epoch"], now["epoch"] + 1):
                raise ValueError
            self.keep_page(db, p, listed)
            db.execute("UPDATE accounts SET n=?, epoch=? WHERE id=?", (p["n"], p["epoch"], account))

    # --- envelopes ------------------------------------------------------------------------
    def items(self, body, env):
        """Everything that changed after `after`, oldest change first, and what the other devices last signed for."""
        account, _ = self.member(env)
        after, out, size, more = int(body.get("after", 0)), [], 0, False
        with self.store.open() as db:
            now = db.execute("SELECT n, seq FROM accounts WHERE id=?", (account,)).fetchone()
            for r in db.execute("SELECT id, version, epoch, seq, envelope FROM items WHERE account=? AND seq>? ORDER BY seq LIMIT ?", (account, after, AT_ONCE + 1)):
                if len(out) == AT_ONCE or size > ANSWER:
                    more = True
                    break
                size += len(r["envelope"])
                out.append({"id": b64(r["id"]), "version": r["version"], "epoch": r["epoch"], "seq": r["seq"], "envelope": b64(r["envelope"])})
            receipts = [json.loads(r["receipt"]) for r in db.execute("SELECT receipt FROM receipts WHERE account=?", (account,))]
        return {"items": out, "more": more, "seq": now["seq"], "page": now["n"], "receipts": receipts}

    def put_items(self, body, env):
        """Stores each envelope whose `over` is the version that is here now. The others are named in `behind`, with the version that is here."""
        account, _ = self.member(env)
        new = [(unb64(i["id"], 16), number(i["version"]), number(i["over"]), number(i["epoch"]), unb64(i["envelope"])) for i in body["items"]]
        if len(new) > AT_ONCE or any(len(e) > ENVELOPE or v <= over for _, v, over, _, e in new):
            raise Refuse(413, "too big")
        done, behind = [], []
        with self.store.open(write=True) as db:
            a = db.execute("SELECT epoch, seq, size FROM accounts WHERE id=?", (account,)).fetchone()
            seq, size = a["seq"], a["size"]
            if any(epoch != a["epoch"] for _, _, _, epoch, _ in new):
                raise Refuse(409, "page")  # the content key was changed: look at the register first
            for id_, version, over, epoch, envelope in new:
                here = db.execute("SELECT version, LENGTH(envelope) AS size FROM items WHERE account=? AND id=?", (account, id_)).fetchone()
                if (here["version"] if here else 0) != over:
                    behind.append({"id": b64(id_), "version": here["version"] if here else 0})
                    continue
                seq, size = seq + 1, size + len(envelope) + 100 - (here["size"] + 100 if here else 0)
                db.execute("INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?)", (account, id_, version, epoch, seq, envelope))
                done.append({"id": b64(id_), "seq": seq})
            if size > self.account_bytes and size > a["size"]:
                raise Refuse(507, "full", mb=self.account_bytes // 1_000_000)
            db.execute("UPDATE accounts SET seq=?, size=? WHERE id=?", (seq, size, account))
        return {"done": done, "behind": behind, "seq": seq}

    def receipt(self, body, env):
        account, device = self.member(env)
        raw = unb64(body["body"])
        if len(raw) > 2000 or json.loads(raw)["device"] != b64(device) or not signed(device, b"sotto receipt 1", raw, unb64(body["sig"], 64)):
            raise ValueError
        with self.store.open(write=True) as db:
            db.execute("INSERT OR REPLACE INTO receipts VALUES(?,?,?)", (account, device, json.dumps({"body": body["body"], "sig": body["sig"]})))

    # --- rooms: where two devices meet to let one of them in ---------------------------------
    def open_room(self, body, env):
        account, _ = self.member(env)
        self.signups.take(account)
        code = new_code(8)
        self.rooms.put(code, {})
        return {"room": code}

    def room(self, body, env) -> dict:
        self.strangers.take(env.get("REMOTE_ADDR"))
        if (room := self.rooms.get(str(body["room"]))) is None:
            raise Refuse(404, "room")
        return room

    def say(self, body, env):
        """Leaves a note. Each has a name, can be left once, and stays until the room is gone."""
        room, name, note = self.room(body, env), str(body["name"]), str(body["note"])
        if name not in ("commit", "there", "new", "hello", "welcome", "no") or len(note) > 4000:
            raise ValueError
        if room.setdefault(name, note) != note:
            raise Refuse(409, "taken")

    def look(self, body, env):
        return {"notes": dict(self.room(body, env))}

    def delete(self, body, env):
        """The whole account, with everything in it."""
        account, _ = self.member(env)
        with self.store.open(write=True) as db:
            db.execute("DELETE FROM accounts WHERE id=?", (account,))
        self.store.tidy()
