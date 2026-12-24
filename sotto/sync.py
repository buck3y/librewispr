"""Sync between a person's own devices, through a server that can't read any of it. docs/sync-protocol.md explains how and why.

This is the part without an interface: devices.py runs it on a thread of its own. sealed.py has the cryptography, items.py says what syncs and
how two changes become one."""
from __future__ import annotations

import functools
import ipaddress
import json
import os
import queue
import secrets
import socket
import ssl
import threading
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import certifi
import httpx

from . import __version__, sealed
from .items import GROUPS, Items, Styles
from .sealed import BIGGEST, Broken, H, Keys, b64, unb64
from .system import HERE, LINUX, MAC

TOO_SLOW_S = 60          # for one request, however slowly the answer trickles in
ANSWER = 12_000_000      # bytes in one answer
LIST, LIST_S = 40_000_000, 300  # the same two for the list of everything that a page of the register is about. The server takes as much
RECEIPT_S = 3600         # say "still here" this often, for "last synced" on the other devices
AGAIN_S = 3600           # look at everything again at most this often when something doesn't add up


class Trouble(Exception):
    """Sync can't go on now. The message is for the user; `why` is for the program."""

    def __init__(self, message: str, why: str = ""):
        super().__init__(message)
        self.why = why


SAYS = {  # what the server's refusals mean
    "invitation": "The invitation isn't valid any more. Each one works once, and only for some days",
    "removed": "This device was removed from your synced devices. What's already on it stays",
    "unknown": "The server doesn't know this device. If it was restored from a backup, let your other devices sync first. If that doesn't help, stop sync here and join again",
    "signature": "The server didn't accept this device's signature. If there's a proxy in front of it, it has to pass on the host name",
    "room": "That code isn't valid any more. Start again on the other device",
    "busy": "The server is busy. LibreWispr will try again", "slow down": "The server asks to go slower. LibreWispr will try again",
    "too big": "The server refused something as too big", "server trouble": "The server has a problem of its own. Its log may say more",
}


def check_address(typed: str) -> str:
    """https://host[:port][/path], or http:// for a server on this computer, in this house or in a private network. A name with an umlaut becomes its xn-- form."""
    typed = typed.strip()
    try:
        u = urlsplit(typed if "://" in typed else f"https://{typed}")
        host, _, sent = _host(u.geturl()), u.port, httpx.URL(u.geturl()).netloc.decode()
    except (ValueError, httpx.InvalidURL):
        host = ""
    if not host or u.scheme not in ("http", "https") or u.username or u.query or " " in typed:
        raise Trouble("That doesn't look like the address of a server")
    if u.scheme == "http" and not _private(host):
        raise Trouble("Use an address that starts with https:// so that others on the network can't watch or interfere")
    return f"{u.scheme}://{sent}{u.path.rstrip('/')}"


def _host(address: str) -> str:
    """The name of the server as it goes into the Host header, without the port."""
    return httpx.URL(address).raw_host.decode().lower()


def _private(host: str) -> bool:
    if host == "localhost" or host.endswith((".localhost", ".local")):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip in ipaddress.ip_network("100.64.0.0/10")  # the last one is Tailscale's
    except (ValueError, TypeError):
        return False


def read_link(link: str) -> dict:
    """sotto:setup?server=…&invite=… or sotto:join?server=…&room=…&key=…"""
    u = urlsplit(link.strip())
    if u.scheme != "sotto" or u.path not in ("setup", "join"):
        raise Trouble("That isn't a link from LibreWispr")
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    if not q.get("server") or not q.get("invite" if u.path == "setup" else "room"):
        raise Trouble("Part of the link is missing. Copy all of it")
    return {"do": u.path, **q, "server": check_address(q["server"])}


def room_code(typed: str) -> str:
    """As the server made it, however somebody typed it."""
    return typed.upper().replace("-", "").replace(" ", "").replace("O", "0").replace("I", "1").replace("L", "1")


class Server:
    """The network side. Whatever comes back is checked: nothing here trusts the server to behave."""

    def __init__(self, address: str):
        self.address, self.token = address, ""
        self._fresh()

    def _fresh(self) -> None:
        trust = ssl.create_default_context(cafile=certifi.where())
        trust.load_default_certs()  # also the system's, for people who run their own certificate authority
        self.http = httpx.Client(mounts=HERE, verify=trust, timeout=httpx.Timeout(20, connect=8), headers={"User-Agent": f"LibreWispr/{__version__}"})

    def call(self, method: str, path: str, body: dict | None = None, **query) -> dict:
        got: queue.Queue = queue.Queue()
        client, (most, slow) = self.http, (LIST, LIST_S) if path == "/v1/inventory" or (method, path) == ("POST", "/v1/pages") else (ANSWER, TOO_SLOW_S)

        def work():  # on a thread, because a server that sends one byte now and then never runs into an ordinary time limit
            try:
                end, raw = time.monotonic() + slow, bytearray()
                with client.stream(method, self.address + path, json=body, params=query or None, headers={"Authorization": f"Bearer {self.token}"} if self.token else {}) as r:
                    for chunk in r.iter_bytes():
                        raw += chunk
                        if len(raw) > most or time.monotonic() > end:
                            raise Trouble("The server's answer was far too long or slow", "offline")
                got.put((r.status_code, bytes(raw)))
            except Trouble as e:
                got.put(e)
            except ssl.SSLError:
                got.put(Trouble("The connection to the server isn't secure", "offline"))
            except httpx.HTTPError as e:
                got.put(Trouble("The server's certificate isn't valid" if "CERTIFICATE_VERIFY" in str(e) else "Can't reach the server", "offline"))
            except Exception as e:
                got.put(Trouble(f"Can't talk to the server: {type(e).__name__}", "offline"))
        threading.Thread(target=work, name="sotto-sync-request", daemon=True).start()
        try:
            answer = got.get(timeout=slow + 5)
        except queue.Empty:
            client.close()
            self._fresh()
            raise Trouble("The server is too slow", "offline") from None
        if isinstance(answer, Trouble):
            raise answer
        status, raw = answer
        try:
            data = sealed.loads(raw)
        except Broken:
            raise Trouble("There's something at that address, but it isn't a LibreWispr sync server" if status in (200, 404, 405) else "The server isn't answering properly", "offline") from None
        if status == 200:
            return data
        why = str(data.get("error", ""))
        if why == "full":
            raise Trouble(f"There's no room left for you on the server. Its limit is {data.get('mb', '?')} MB for each account", why)
        raise Trouble(SAYS.get(why, "The server didn't understand. One of the two may need an update"), why)

    def log_in(self, me: Keys) -> bytes:
        self.token = ""
        challenge = unb64(self.call("POST", "/v1/challenge", {}).get("challenge"), 32)
        got = self.call("POST", "/v1/login", {"device": b64(me.sign), "challenge": b64(challenge), "sig": b64(sealed.login_proof(me, challenge, _host(self.address)))})
        self.token = str(got.get("token"))
        return unb64(got.get("account"), 16)


def _sensible(fn):
    """What the server says is checked everywhere. If it fails a check, that's trouble with the server."""
    @functools.wraps(fn)
    def checked(*a, **k):
        try:
            return fn(*a, **k)
        except Broken as e:
            raise Trouble(f"The server's answers don't make sense ({e})", "offline") from None
    return checked


class Sync:
    """One device. Everything here may take a while, so it's called from one background thread."""

    def __init__(self, folder: Path, styles: Styles, notice=lambda text: None):
        """notice: called with things that the user should know."""
        self.file, self.items, self.notice = folder / "sync.json", Items(folder / "sotto.db", styles), notice
        self.data: dict = {}
        self.server: Server | None = None
        self.over: dict[bytes, int] = {}  # what the server has, where that's older than what we have
        try:
            self._open(json.loads(self.file.read_text(encoding="utf-8")))
        except FileNotFoundError:
            self.items.stop()

    # --- what this device knows, in sync.json -----------------------------------------------------------------
    @property
    def on(self) -> bool:
        return bool(self.data)

    def _open(self, data: dict) -> None:
        self.me = Keys(unb64(data["sign"], 32), unb64(data["box"], 32))
        self.id = b64(self.me.sign)
        self.pages = [sealed.read_page(p) for p in data["pages"]]
        self.keys = {int(e): unb64(k, 32) for e, k in data["keys"].items()}
        self.account, self.server, self.data = unb64(data["account"], 16), Server(data["server"]), data
        self.seen: dict[str, int] = {}  # when each device last signed a receipt
        self.items.start(self.id, data["name"], ["words", *(g for g in ("history", "recordings") if data["on"].get(g))])

    def _save(self) -> None:
        self.data.update(pages=[p.wire() for p in self.pages], keys={str(e): b64(k) for e, k in self.keys.items()})
        tmp = self.file.with_suffix(".tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(self.data, f)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(self.file)

    def _begin(self, server: str, name: str, me: Keys, account: bytes, pages: list, keys: dict[int, bytes], **more) -> None:
        """This device now belongs to an account."""
        self.items.stop()  # whatever an earlier attempt left
        self._open({"v": 1, "server": server, "name": name, "sign": b64(me.sign_seed), "box": b64(me.box_secret), "account": b64(account),
                    "on": {"history": False, "recordings": False}, "pages": [p.wire() for p in pages], "keys": {str(e): b64(k) for e, k in keys.items()}, **more})
        self._save()

    @property
    def page(self) -> sealed.Page:
        return self.pages[-1]

    def devices(self) -> list[dict]:
        names = {r["id"]: r["name"] for r in self.items.db.execute("SELECT * FROM devices")}
        return [{"id": d, "name": names.get(d) or (self.data["name"] if d == self.id else "New device"), "here": d == self.id, "seen": self.seen.get(d, 0)} for d in map(b64, self.page.devices)]

    def switch(self, group: str, on: bool) -> None:
        assert group in GROUPS and group != "words"
        self.data["on"][group] = on
        self._save()
        self.items.start(self.id, self.data["name"], ["words", *(g for g in ("history", "recordings") if self.data["on"].get(g))])

    def move(self, address: str) -> None:
        """The server has a new address."""
        there = Server(check_address(address))
        if there.log_in(self.me) != self.account:
            raise Trouble("That server has another account for this device")
        self.data["server"], self.server = there.address, there
        self._save()

    # --- starting ------------------------------------------------------------------------------------------------
    @_sensible
    def set_up(self, address: str, invitation: str, name: str) -> str:
        """Makes a new account, with this as its first device. Returns the recovery phrase, which isn't kept anywhere."""
        server, me, account, key, entropy = Server(check_address(address)), sealed.new_keys(), secrets.token_bytes(16), secrets.token_bytes(32), secrets.token_bytes(16)
        phrase = sealed.phrase_keys(entropy)
        page = sealed.write_page(me, None, account, {1: key}, {me.sign: me.box}, {phrase.sign: ("phrase", phrase.box)}, 0, b"", (phrase,))
        server.call("POST", "/v1/accounts", {"invitation": invitation.strip(), "page": page.wire()})
        self._begin(server.address, name, me, account, [page], {1: key}, unwritten=True)
        self._name(self.id, name)
        return sealed.phrase_of(entropy)

    @property
    def unwritten(self) -> bool:
        """Does the account still depend on the words from its set-up, and nobody has said that they are on paper?"""
        return bool(self.data.get("unwritten") and self.pages[0].ways.keys() & self.page.ways.keys())

    def written(self) -> None:
        if self.data.pop("unwritten", None):
            self._save()

    @_sensible
    def recover(self, address: str, words: str, name: str) -> None:
        """Back in with only the phrase, on a new device."""
        try:
            phrase = sealed.phrase_keys(sealed.entropy_of(words))
        except Broken as e:
            raise Trouble(str(e)) from None
        server = Server(check_address(address))
        try:
            account = server.log_in(phrase)
        except Trouble as e:
            raise Trouble("No account on that server belongs to this phrase. A newer phrase may have replaced it", e.why) if e.why in ("unknown", "removed") else e from None
        me = sealed.new_keys()
        for _ in range(5):
            pages = self._all_pages(server)
            start = next((i for i in reversed(range(len(pages))) if sealed.proven(pages[i], phrase.sign)), None)
            if start is None or pages[start].account != account:
                raise Trouble("The server showed an account that wasn't made with this phrase. Nothing was changed")
            for before, page in zip(pages[start:], pages[start + 1:]):
                self._check(page, before)
            last = pages[-1]
            keys = sealed.content_keys(last, phrase)
            marks, seq = self._survey(server, last, keys)
            page = sealed.write_page(phrase, last, account, keys, {**{d: v["box"] for d, v in last.devices.items()}, me.sign: me.box}, {w: (v["kind"], v["box"]) for w, v in last.ways.items()}, seq, sealed.inventory(marks))
            if self._post_page(server, page, marks, seq):
                server.token = ""
                self._begin(server.address, name, me, account, [*pages, page], keys)
                self._name(self.id, name)
                return
        raise Trouble("Your devices are changing too much right now. Try again in a minute")

    def _survey(self, server: Server, page: sealed.Page, keys: dict[int, bytes]) -> tuple[dict, int]:
        """The marks of everything on the server that is really ours, without keeping any of it yet."""
        listed, marks, after = self._get_list(server, page), {}, 0
        if listed is None:
            raise Trouble("The server left out the list of what should be there. Nothing was changed")
        while True:
            got = server.call("GET", "/v1/items", after=after)
            for id_, version, epoch, seq, envelope in self._read(got, after):
                with suppress(Broken):
                    self._unseal(id_, version, epoch, envelope, page, keys, listed)
                    marks[id_] = (version, H(envelope))
                after = max(after, seq)
            if not got.get("more"):
                return marks, got["seq"]

    def stop(self, delete: bool = False) -> None:
        """This device leaves, and the others get a new key. With delete, the whole account goes from the server."""
        if delete:
            self._in(lambda: self.server.call("DELETE", "/v1/account"))
            return self.forget()
        try:  # leaving has to work without the server too. Then the others still list this device, and can remove it
            self.remove(self.id)
        finally:
            self.forget()

    def forget(self) -> None:
        self.file.unlink(missing_ok=True)
        self.items.stop()
        self.data, self.server = {}, None

    # --- the register ----------------------------------------------------------------------------------------------
    def _in(self, ask, with_keys: bool = False):
        """Runs `ask`, logging in first if that's needed. with_keys: what it sends was made with the keys and pages from before."""
        for attempt in (0, 1):
            if not self.server.token:
                if self.server.log_in(self.me) != self.account:
                    raise Trouble("The server mixed up two accounts")
                try:  # a server that was restored from a backup has forgotten who was logged in
                    changed = self._same_register()
                except Exception:
                    self.server.token = ""
                    raise
                if changed and with_keys:
                    raise Trouble(SAYS["busy"], "busy")
            try:
                return ask()
            except Trouble as e:
                if e.why != "log in" or attempt:
                    raise
                self.server.token = ""

    def _name(self, device: str, name: str) -> None:
        with self.items as i:
            i.db.execute("INSERT OR REPLACE INTO devices(id, name) VALUES(?,?)", (device, name.strip()[:60] or "Device"))

    @staticmethod
    def _check(page: sealed.Page, before: sealed.Page) -> None:
        try:
            sealed.follows(page, before)
        except Broken as e:
            raise Trouble(f"The server showed a list of devices that isn't yours ({e}). Sync has stopped, and nothing was sent", "forged") from None

    @staticmethod
    def _all_pages(server: Server) -> list[sealed.Page]:
        pages: list[sealed.Page] = []
        while got := server.call("GET", "/v1/pages", after=len(pages)).get("pages"):
            pages += [sealed.read_page(p) for p in got]
            if len(pages) > 10_000 or [p.n for p in pages] != list(range(1, len(pages) + 1)):
                raise Broken("pages out of order")
        if not pages:
            raise Broken("no pages")
        return pages

    @staticmethod
    def _get_list(server: Server, page: sealed.Page) -> dict[bytes, tuple[int, bytes]] | None:
        """What was on the server when this page was written. None if the server shows something else instead."""
        got = server.call("GET", "/v1/inventory")
        raw, n = unb64(got.get("list")), got.get("page")
        if H(raw) == page.inventory:
            return sealed.read_inventory(raw)
        if type(n) is int and n > page.n:  # somebody wrote another page just now
            raise Trouble(SAYS["busy"], "busy")
        return None

    def _turn_pages(self) -> None:
        """Reads the pages that others have added."""
        got = self._in(lambda: self.server.call("GET", "/v1/pages", after=self.page.n)).get("pages")
        for wire in got if isinstance(got, list) else []:
            page = sealed.read_page(wire)
            self._check(page, self.page)
            if self.me.sign not in page.devices:
                raise Trouble(SAYS["removed"], "removed")
            before = self.page
            self._add_page(page, sealed.content_keys(page, self.me))
            self._tell_changes(before)
        self._fetch_list()

    def _same_register(self) -> bool:
        """After a backup was restored, somebody may have written in the server's older register before this device was back, so that it goes on differently from ours.
        As with everything else, what reached the server first keeps its place. What was changed in ours is done once more on top of it, before anything else is sent.
        True if this device now has other pages than before."""
        for _ in range(5):
            newest = self.server.call("GET", "/v1/pages", after=self.page.n - 1).get("pages")
            if isinstance(newest, list) and newest and sealed.read_page(newest[0]).hash == self.page.hash:
                return False
            theirs = self._all_pages(self.server)
            shared = next((n for n, (a, b) in enumerate(zip(theirs, self.pages)) if a.hash != b.hash), len(theirs))
            if shared == len(theirs):  # only shorter: _put_pages_back does that
                return False
            if done := self._go_on_from(theirs, shared):
                return done
        raise Trouble("Your devices are changing too much right now. Try again in a minute")

    def _go_on_from(self, theirs: list[sealed.Page], shared: int) -> bool:
        """theirs: the server's register, whose first `shared` pages are ours too. False if somebody wrote another page meanwhile."""
        if not shared:
            self._check(theirs[0], self.pages[0])  # somebody else's
        old, now, trusted = self.page, theirs[-1], {**self.page.devices, **self.page.ways}.keys()
        for before, page in zip(theirs[shared - 1:], theirs[shared:]):
            self._check(page, before)
            if page.by not in trusted:  # a device that was removed here, or a phrase that was replaced: that may be a thief
                raise Trouble("The server was restored from a backup, and then a device or a phrase that you had taken away changed your list of devices. Sync has stopped. "
                              "Stop it on all your devices and set it up again", "forged")
            trusted |= {**page.devices, **page.ways}.keys() - {**before.devices, **before.ways}.keys()
        if self.me.sign not in now.devices:
            raise Trouble(SAYS["removed"], "removed")
        root, here = self.pages[shared - 1], self.pages[shared:]
        gone = {**root.devices, **root.ways}.keys() - {**old.devices, **old.ways}.keys()
        devices = {d: v["box"] for d, v in now.devices.items() if d not in gone}
        ways = {w: (v["kind"], v["box"]) for w, v in now.ways.items() if w not in gone}
        for before, page in zip([root, *here], here):
            if page.by in {**devices, **ways}:
                devices |= {d: old.devices[d]["box"] for d in page.devices.keys() - before.devices.keys() if d in old.devices and not any(d in p.devices for p in theirs)}
        keys = sealed.content_keys(now, self.me)
        if devices.keys() != now.devices.keys() or ways.keys() != now.ways.keys():
            marks, seq = self._survey(self.server, now, keys)
            if gone & {**now.devices, **now.ways}.keys():
                keys = {**keys, max(keys) + 1: secrets.token_bytes(32)}
            page = sealed.write_page(self.me, now, self.account, keys, devices, ways, seq, sealed.inventory(marks))
            if not self._post_page(self.server, page, marks, seq):
                return False
            theirs = [*theirs, page]
        with self.items as i:
            i.set("listed_page", 0)
            i.set("cursor", 0)
        self.pages, self.keys, self.over = theirs, keys, {}
        self._save()
        self._tell_changes(old)
        if not self.page.ways:
            self.notice("The server was restored from a backup, and there's no recovery phrase any more. Make a new one")
        return True

    def _tell_changes(self, before: sealed.Page) -> None:
        if self.page.devices.keys() - before.devices.keys():
            self.notice("Another device was let in. If that wasn't you, remove it here, and make a new recovery phrase")
        if self.page.ways.keys() != before.ways.keys() and self.page.ways and self.data.get("phrase") not in map(b64, self.page.ways):
            self.notice("The recovery phrase was changed on another device. The old one doesn't work any more")

    def _add_page(self, page: sealed.Page, keys: dict[int, bytes]) -> None:
        self.pages.append(page)
        self.keys.update(keys)
        self._save()

    def _fetch_list(self) -> None:
        listed = self._get_list(self.server, self.page)
        with self.items as i:
            i.set("listed", sealed.inventory(listed or {}))
            i.set("listed_page", 0 if listed is None else self.page.n)  # 0: _compare says so, and the next round asks again
            i.set("check_list", 1)
            # What this device sent before it knew this page, and whoever wrote the page hadn't seen, may be sealed with a key that the others don't trust any more.
            for id_, (version, mark) in i.marks().items() if listed is not None else ():
                if version >= listed.get(id_, (0,))[0] and listed.get(id_) != (version, mark):
                    i.again(id_)

    def _post_page(self, server: Server, page: sealed.Page, marks: dict | None, seq: int) -> bool:
        try:
            server.call("POST", "/v1/pages", {"page": page.wire(), "list": None if marks is None else b64(sealed.inventory(marks)), "seq": seq})
            return True
        except Trouble as e:
            if e.why != "changed":
                raise
            return False

    def _write_page(self, change, rotate: bool, new_ways: tuple[Keys, ...] = ()) -> None:
        """change(devices, ways) edits who belongs. Needs to have seen everything first, because the page says what there is."""
        for _ in range(5):
            self._pull()
            self._push()
            devices, ways = {d: v["box"] for d, v in self.page.devices.items()}, {w: (v["kind"], v["box"]) for w, v in self.page.ways.items()}
            change(devices, ways)
            keys = {**self.keys, max(self.keys) + 1: secrets.token_bytes(32)} if rotate else self.keys
            marks, seq = self.items.marks(), int(self.items.get("cursor", 0))
            page = sealed.write_page(self.me, self.page, self.account, keys, devices, ways, seq, sealed.inventory(marks), new_ways)
            if self._in(lambda: self._post_page(self.server, page, marks, seq), with_keys=True):
                self._add_page(page, keys)
                with self.items as i:
                    i.set("listed", sealed.inventory(marks))
                    i.set("listed_page", page.n)
                    i.set("unlisted", 0)
                return
        raise Trouble("Your devices are changing too much right now. Try again in a minute")

    @_sensible
    def remove(self, device: str) -> None:
        """Takes a device away, and changes the key for everything after it."""
        self._write_page(lambda devices, ways: devices.pop(unb64(device, 32), None), rotate=True)

    @_sensible
    def new_phrase(self, words: str) -> None:
        """Makes this the recovery phrase. The old one stops working, so the key changes too. Only for words that the user has on paper already: if the server's answer gets lost,
        nobody knows which of the two works, and a phrase that nobody has seen would leave them without any."""
        phrase = sealed.phrase_keys(sealed.entropy_of(words))
        if phrase.sign in self.page.ways:
            return

        def change(devices, ways):
            self.data["phrase"] = b64(phrase.sign)  # on its way, see _settle_phrase
            self._save()
            for w in [w for w, (kind, _) in ways.items() if kind == "phrase"]:
                del ways[w]
            ways[phrase.sign] = ("phrase", phrase.box)
        try:
            self._write_page(change, rotate=True, new_ways=(phrase,))
        except Trouble as e:
            if e.why != "offline" or "phrase" not in self.data:
                raise
            raise Trouble("The server didn't answer. Keep both recovery phrases, the old one and the new one, until LibreWispr tells you which of them works", e.why) from None
        del self.data["phrase"]
        self._save()

    def _settle_phrase(self) -> None:
        """A new recovery phrase was on its way when the connection broke, or LibreWispr was closed. Did it arrive?"""
        if sign := self.data.pop("phrase", ""):
            self._save()
            self.notice("Your new recovery phrase works now, and the old one doesn't any more" if unb64(sign) in self.page.ways else "Your new recovery phrase didn't reach the server and doesn't work. Keep the old one")

    # --- one round ------------------------------------------------------------------------------------------------
    @_sensible
    def round(self) -> None:
        """Fetch what others changed, send what changed here, and leave a receipt."""
        self._pull()
        self._push()
        self._settle_phrase()
        if self.items.get("unlisted"):  # see _put_pages_back
            self._write_page(lambda devices, ways: None, rotate=False)
        self._sign_receipt()

    @staticmethod
    def _read(got: dict, after: int) -> list[tuple[bytes, int, int, int, bytes]]:
        """The rows of an answer, checked: complete, and in order, so that a server can't keep us going round in circles."""
        try:
            sealed.u64(got["seq"])
            sealed.u64(got["page"])
            rows = [(unb64(i["id"], 16), i["version"], i["epoch"], i["seq"], unb64(i["envelope"])) for i in got["items"]]
            for _, version, epoch, seq, _ in rows:
                for n in (version, epoch, seq):
                    sealed.u64(n)
                if not version or not after < seq <= got["seq"]:
                    raise Broken("numbers that don't fit")
                after = seq
            if got["more"] and not rows:
                raise Broken("more, but nothing")
            return rows
        except (KeyError, TypeError):
            raise Broken("not what was asked for") from None

    def _unseal(self, id_: bytes, version: int, epoch: int, envelope: bytes, page: sealed.Page, keys: dict[int, bytes], listed: dict) -> dict:
        if epoch not in keys or epoch < page.epoch and listed.get(id_) != (version, H(envelope)):
            raise Broken("sealed with a key that isn't in use")
        return sealed.unseal(keys[epoch], page.account, id_, version, epoch, envelope)

    def _pull(self, everything: bool = False) -> None:
        i = self.items
        if everything:
            with i:
                i.set("cursor", 0)
                i.set("receipt", "")
        cursor = start = int(i.get("cursor", 0))
        found: set[bytes] = set()
        older = damaged = 0
        while True:
            got = self._in(lambda: self.server.call("GET", "/v1/items", after=cursor))
            if int(i.get("cursor", 0)) != cursor or start and self._forgotten(got):  # logging in has changed more than that, or a backup was restored: then the numbers don't say what is new
                return self._pull(everything=True)
            rows = self._read(got, cursor)
            if got["page"] > self.page.n:
                self._turn_pages()
            elif got["page"] < self.page.n:
                self._put_pages_back(got["page"], got["seq"])
            if int(i.get("listed_page", 0)) != self.page.n:
                self._fetch_list()
            if got["seq"] < cursor:  # it knows less than it did: a restored backup, or worse
                return self._pull(everything=True)
            listed = sealed.read_inventory(i.get("listed", b""))
            for at in range(0, len(rows), 100):  # in small steps, so that the app never waits long for the database
                opened, styles = [], []
                for id_, version, epoch, seq, envelope in rows[at:at + 100]:
                    try:
                        item = self._unseal(id_, version, epoch, envelope, self.page, self.keys, listed)
                    except Broken:
                        item = None
                    # Styles are in the settings, which belong to the interface's thread. Never hold on to the database while waiting for it.
                    (styles if item and item.get("kind") == "style" else opened).append((id_, version, H(envelope), item))
                    found.add(id_)
                with i:
                    for row in opened:
                        was_older, was_damaged = self._take(*row)
                        older, damaged = older + was_older, damaged + was_damaged
                for row in styles:
                    was_older, was_damaged = self._take(*row)
                    older, damaged = older + was_older, damaged + was_damaged
                cursor = rows[at:at + 100][-1][3]
                with i:
                    i.set("cursor", cursor)
            if not got["more"]:
                break
        with i:
            i.set("cursor", got["seq"])
            if not start:
                lost = [id_ for id_ in i.marks() if id_ not in found]
                older += sum(self._send_again(id_, 0) for id_ in lost)
        if older:
            self.notice(f"The server went back to an older state, as it does when a backup is restored. This device is putting back {older} thing{'s' * (older != 1)}. If you didn't restore a backup, find out why")
        if damaged:
            self.notice(f"{damaged} thing{'s' * (damaged != 1)} on the server {'were' if damaged != 1 else 'was'} damaged, or not from your devices, and {'were' if damaged != 1 else 'was'} ignored")
        self._compare(got, whole=not start)

    def _take(self, id_: bytes, version: int, mark: bytes, item: dict | None) -> tuple[int, int]:
        """One envelope from the server. item: what was in it, None if it didn't open. Returns whether it was older than ours, and whether it was damaged."""
        i, known = self.items, self.items.known(id_)
        have = known["version"] if known else 0
        if known and known["sent"] == mark:  # our own: it did arrive, only the answer got lost
            i.arrived(id_, version, mark)
        elif version < have:
            return self._send_again(id_, version), 0
        elif version > have or mark != known["mark"] or known["state"] == "skipped" and known["kind"] in i.kinds:
            try:
                if item is None:
                    raise Broken("doesn't open")
                i.take(id_, version, mark, item)
            except Broken:
                self._send_again(id_, version)
                return 0, 1
        return 0, 0

    def _send_again(self, id_: bytes, there: int) -> int:
        """The server has an older or a damaged version of something. there: which one, 0 for none."""
        if there < sealed.TOP - 1 and self.items.again(id_):
            self.over[id_] = there
            return 1
        return 0

    def _put_pages_back(self, n: int, seq: int) -> None:
        """The server has forgotten pages that this device has, for example that another one was removed."""
        listed = sealed.read_inventory(self.items.get("listed", b"")) if int(self.items.get("listed_page", 0)) == self.page.n else None
        with self.items as i:
            i.set("unlisted", int(listed is None))  # this device never got what belongs to the newest page. So it has to write one more, or the server has none
        done = False
        try:
            for page in self.pages[n:]:
                if not self._post_page(self.server, page, listed if page is self.page else None, seq):
                    return
            done = True
        finally:
            if not done:  # somebody may write other ones instead: log in and compare again
                self.server.token = ""
        self.notice("The server went back to an older list of your devices, as it does when a backup is restored. This device put the newer one back")

    def _compare(self, got: dict, whole: bool) -> None:
        """Do the others see what this device sees?"""
        i, mine, wrong = self.items, None, ""
        if i.get("check_list") and not int(i.get("listed_page", 0)):
            wrong = "The server left out the list of what should be there"
        elif i.get("check_list"):
            marks = i.marks()
            missing = sum(1 for id_, listed in sealed.read_inventory(i.get("listed", b"")).items() if marks.get(id_, (0,))[0] < listed[0])
            if missing:
                wrong = f"The server left out {missing} thing{'s' * (missing != 1)} that should be there"
            else:
                with i:
                    i.set("check_list", 0)
        for wire in got["receipts"] if isinstance(got.get("receipts"), list) else []:
            r = sealed.read_receipt(wire, self.account)
            if r["device"] not in self.page.devices or r["device"] == self.me.sign or not r["page"]:  # what this device saw before doesn't matter
                continue
            self.seen[b64(r["device"])] = max(r["at"], self.seen.get(b64(r["device"]), 0))
            if r["page"] <= self.page.n and self.pages[r["page"] - 1].hash != r["page_hash"]:
                raise Trouble("The server is showing your devices different lists of devices. Sync has stopped. Don't trust this server until you know why", "forged")
            if r["page"] > max(got["page"], self.page.n) or r["seq"] > got["seq"]:
                wrong = "The server is holding something back that another of your devices has seen"
            elif r["seq"] == got["seq"] and r["page"] == self.page.n:
                mine = mine or H(sealed.inventory(i.marks()))
                if r["inventory"] != mine and not self.over:
                    wrong = "The server is showing your devices different things"
        if wrong and not whole and time.time() - float(i.get("again_at", 0)) > AGAIN_S:
            with i:
                i.set("again_at", time.time())
            return self._pull(everything=True)
        if wrong:
            self.notice(wrong)

    def _push(self) -> None:
        i = self.items
        for n in range(8):
            behind = False
            for batch in i.outgoing(self.over):
                envelopes = []
                for id_, version, over, item in batch:
                    try:
                        envelopes.append((id_, version, over, item, sealed.seal(self.keys[self.page.epoch], self.account, id_, version, self.page.epoch, item)))
                    except ValueError:
                        self.notice(f"Something is too long to sync. The limit is {BIGGEST // 1_000_000} MB of text")
                        with i:
                            i.leaving(id_, None, item)
                with i:
                    for id_, _, _, item, envelope in envelopes:
                        i.leaving(id_, H(envelope), item)
                try:
                    got = self._in(lambda: self.server.call("POST", "/v1/items", {"items": [
                        {"id": b64(id_), "version": version, "over": over, "epoch": self.page.epoch, "envelope": b64(e)} for id_, version, over, _, e in envelopes]}), with_keys=True)
                    done, late = {unb64(d["id"], 16) for d in got["done"]}, {unb64(b["id"], 16): b["version"] for b in got["behind"]}
                    sealed.u64(got["seq"])
                except (Trouble, Broken, KeyError, TypeError) as e:
                    with i:
                        i.returned([x[0] for x in envelopes], surely=getattr(e, "why", "offline") != "offline")
                    if getattr(e, "why", "") == "page":  # someone changed the devices just now
                        self._turn_pages()
                        behind = True
                        break
                    if isinstance(e, (Trouble, Broken)):
                        raise
                    raise Broken("not what was asked for") from None
                with i:
                    for id_, version, _, _, envelope in envelopes:
                        if id_ in done:
                            i.arrived(id_, version, H(envelope))
                            self.over.pop(id_, None)
                    i.returned([x[0] for x in envelopes if x[0] not in done])
                    for id_, there in late.items():
                        known = i.known(id_)
                        if known and sealed.u64(there) and there < known["version"]:
                            self._send_again(id_, there)
                        else:
                            self.over.pop(id_, None)
                    if got["seq"] == int(i.get("cursor", 0)) + len(done):  # nobody else wrote meanwhile, so there's nothing to fetch
                        i.set("cursor", got["seq"])
                behind = behind or bool(late) or len(done) + len(late) < len(envelopes)
            if not behind:
                self.over = {}
                return
            self._pull(everything=n > 0)  # what is in the way may have been there for long, and couldn't be read
        raise Trouble("The server keeps refusing what this device sends", "offline")

    @staticmethod
    def _short(page_hash: bytes, seq: int, inventory: bytes) -> str:
        return b64(H(page_hash + seq.to_bytes(8, "big") + inventory))

    def _forgotten(self, got: dict) -> bool:
        """Doesn't the server have the receipt any more that this device left there last?"""
        receipts = [sealed.read_receipt(r, self.account) for r in got["receipts"]] if isinstance(got.get("receipts"), list) else []
        mine = next((self._short(r["page_hash"], r["seq"], r["inventory"]) for r in receipts if r["device"] == self.me.sign), None)
        return bool(self.items.get("receipt")) and mine != self.items.get("receipt")

    def _sign_receipt(self) -> None:
        i = self.items
        raw, seq = sealed.inventory(i.marks()), int(i.get("cursor", 0))
        now = self._short(self.page.hash, seq, H(raw))
        if i.get("receipt") != now or time.time() - float(i.get("receipt_at", 0)) > RECEIPT_S:
            self._in(lambda: self.server.call("POST", "/v1/receipt", sealed.write_receipt(self.me, self.page, seq, raw, int(time.time()))), with_keys=True)
            with i:
                i.set("receipt", now)
                i.set("receipt_at", time.time())
        self.seen[self.id] = int(time.time())


# --- letting a device in ----------------------------------------------------------------------------------------

class Meeting:
    """Both sides of adding a device. Call `look` every second or so until `stage` is "check", compare `number` on both screens, call `yes`, and go
    on looking until it's "done"."""

    def __init__(self, server: Server, room: str, link_key: bytes):
        self.server, self.room, self.link_key = server, room, link_key
        self.secret = sealed.new_keys().box_secret
        self.public = sealed.sodium.crypto_scalarmult_base(self.secret)
        self.stage, self.agreed, self.between = "waiting", False, None

    @property
    def number(self) -> str:
        return self.between.number if self.between else ""

    def _say(self, name: str, note: bytes) -> None:
        self.server.call("POST", "/v1/room", {"room": self.room, "name": name, "note": b64(note)})

    def _notes(self) -> dict[str, bytes]:
        got = self.server.call("GET", "/v1/room", room=self.room).get("notes")
        if not isinstance(got, dict):
            raise Trouble("The server's answers don't make sense")
        if "no" in got:
            raise Trouble("Stopped on the other device", "stopped")
        return {str(k): unb64(v) for k, v in got.items()}

    def yes(self) -> None:
        self.agreed = True

    def no(self) -> None:
        with suppress(Trouble):
            self._say("no", b"")

    def look(self) -> None:
        try:
            self._look(self._notes())
        except Broken:
            self.no()
            raise Trouble("The two devices didn't get the same message. Someone may be in between, or the link was for another device. Start again") from None


class LetIn(Meeting):
    """The side of the device that already syncs."""

    def __init__(self, sync: Sync, by_link: bool = True):
        self.sync = sync
        room = str(sync._in(lambda: sync.server.call("POST", "/v1/rooms", {})).get("room"))
        super().__init__(sync.server, room, secrets.token_bytes(32) if by_link else b"")
        self.code = f"{room[:4]}-{room[4:]}"
        self.link = f"sotto:join?server={quote(sync.server.address, safe='')}&room={room}&key={b64(self.link_key)}" if by_link else ""
        self.name = ""

    def _look(self, notes: dict[str, bytes]) -> None:
        if self.stage == "waiting" and "commit" in notes:
            self.commit = notes["commit"]
            self._say("there", self.public)
            self.stage = "meeting"
        elif self.stage == "meeting" and "new" in notes:
            if not sealed.same(sealed.commitment(notes["new"]), self.commit):
                raise Broken("not the key that was promised")
            self.between = sealed.joining(self.secret, self.room, self.public, notes["new"], self.link_key)
            self.stage = "check"
        elif self.stage == "check" and "hello" in notes and self.agreed:
            hello = self.between.unlock(True, notes["hello"])
            sign, box, self.name = unb64(hello.get("sign"), 32), unb64(hello.get("box"), 32), str(hello.get("name"))[:60]
            s = self.sync
            s._write_page(lambda devices, ways: devices.update({sign: box}), rotate=False)
            s._name(b64(sign), self.name)
            self.welcome = self.between.lock(False, {"account": b64(s.account), "page": s.page.n, "page_hash": b64(s.page.hash)})
            self.stage = "finishing"
        if self.stage == "finishing":
            self._say("welcome", self.welcome)
            self.stage = "done"


class ComeIn(Meeting):
    """The side of the new device."""

    def __init__(self, sync: Sync, address: str, room: str, name: str, key: str = ""):
        super().__init__(Server(check_address(address)), room_code(room), unb64(key, 32) if key else b"")
        self.sync, self.name, self.me = sync, name, sealed.new_keys()
        self._say("commit", sealed.commitment(self.public))

    def _look(self, notes: dict[str, bytes]) -> None:
        if self.stage == "waiting" and "there" in notes:
            self.between = sealed.joining(self.secret, self.room, notes["there"], self.public, self.link_key)
            self._say("new", self.public)
            self.stage = "check"
        elif self.stage == "check" and self.agreed:
            self._say("hello", self.between.lock(True, {"name": self.name, "system": "macos" if MAC else "linux" if LINUX else "windows", "sign": b64(self.me.sign), "box": b64(self.me.box)}))
            self.stage = "finishing"
        elif self.stage == "finishing" and "welcome" in notes:
            told = self.between.unlock(False, notes["welcome"])
            account, n, hash_ = unb64(told.get("account"), 16), told.get("page"), unb64(told.get("page_hash"), 32)
            if self.server.log_in(self.me) != account:
                raise Broken("another account")
            pages = Sync._all_pages(self.server)
            if type(n) is not int or not 0 < n <= len(pages) or pages[n - 1].hash != hash_ or any(b.before != a.hash for a, b in zip(pages[:n], pages[1:n])):
                raise Broken("another list of devices")
            for before, page in zip(pages[n - 1:], pages[n:]):
                Sync._check(page, before)
            self.sync._begin(self.server.address, self.name, self.me, account, pages, sealed.content_keys(pages[-1], self.me))
            self.stage = "done"


def device_name() -> str:
    return socket.gethostname().split(".")[0][:60] or "Computer"
