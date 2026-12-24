# SPDX-License-Identifier: AGPL-3.0-or-later
"""sotto-server [serve | invite | accounts | remove | backup | check | restore | health]"""
from __future__ import annotations

import json
import logging
import os
import shutil
import signal
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote

from . import __version__, store
from .api import PAGE, Server

USAGE = """usage: sotto-server [command]

  serve                run the server (default)
  invite [--days N]    print an invitation for one new account. It works once, for 7 days unless you say otherwise
  accounts             list the accounts: their number, devices, items and size. That's all the server knows
  remove NUMBER        delete an account and everything in it
  backup FILE          write a complete copy, also while the server runs. "-" writes it to standard output
  check FILE           is this backup complete, and what's in it? Changes nothing. "-" reads it from standard input
  restore FILE         replace everything with a backup, while the server is stopped. "-" reads it from standard input
  health               does the running server answer?

Settings are environment variables:
  SOTTO_URL            the address that people use, such as https://sync.example.com. Makes invitations into links
  SOTTO_DATA           where to keep the database (/data)
  SOTTO_PORT           8000
  SOTTO_HOST           which addresses to listen on (0.0.0.0)
  SOTTO_BEHIND_PROXY   1 when a reverse proxy is in front, so that limits count per person and not for the proxy
  SOTTO_ACCOUNT_MB     the most that one account may store (500)
  SOTTO_LOG_REQUESTS   1 prints what is asked and the outcome, for finding faults. Never who asked
"""


def serve(folder: Path) -> int:
    import waitress
    lock = store.only_one(folder)
    if not lock:
        print("Another server is already using this folder", file=sys.stderr)
        return 1
    logging.getLogger("waitress").setLevel(logging.ERROR)  # its warnings can hold addresses
    env = os.environ
    app = Server(store.Store(folder), int(env.get("SOTTO_ACCOUNT_MB") or 500), env.get("SOTTO_LOG_REQUESTS") == "1")
    proxy = {"trusted_proxy": "*", "trusted_proxy_count": 1, "trusted_proxy_headers": {"x-forwarded-for"}} if env.get("SOTTO_BEHIND_PROXY") == "1" else {}
    host, port = env.get("SOTTO_HOST") or "0.0.0.0", int(env.get("SOTTO_PORT") or 8000)
    server = waitress.create_server(app, host=host, port=port, threads=8, connection_limit=300, channel_timeout=60, max_request_body_size=PAGE,
                                    ident=None, clear_untrusted_proxy_headers=True, **proxy)
    print(f"LibreWispr sync server {__version__}, on port {getattr(server, 'effective_port', port)}. It keeps its data in {folder}", flush=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # as the first process in a container it wouldn't stop by itself
    try:
        server.run()
    finally:
        lock.close()
    return 0


def invite(folder: Path, days: float) -> int:
    code, address = store.Store(folder).invite(days), os.environ.get("SOTTO_URL", "").rstrip("/")
    print(f"An invitation for one account. It works once, until {time.strftime('%A %d %B', time.localtime(time.time() + days * 86400))}.\n")
    if address:
        print(f"In LibreWispr, open Settings, find Devices, choose \"Set up\", and paste this link:\n\n  sotto:setup?server={quote(address, safe='')}&invite={code}\n")
        print(f"Or type it in: {address} and {code}")
    else:
        print(f"  {code}\n\nIn LibreWispr, open Settings, find Devices, choose \"Set up\", and enter this server's address and the invitation.")
    return 0


def backup(folder: Path, to: str) -> int:
    part = folder / "backup.part" if to == "-" else Path(to + ".part")
    part.unlink(missing_ok=True)
    try:
        store.Store(folder).backup(part)
        if to == "-":
            with open(part, "rb") as f:
                shutil.copyfileobj(f, sys.stdout.buffer)
            sys.stdout.buffer.flush()
        else:
            part.replace(to)
    finally:
        part.unlink(missing_ok=True)
    print("Backup written", file=sys.stderr)
    return 0


def restore(folder: Path, source: str, only_check: bool = False) -> int:
    lock, new = None if only_check else store.only_one(folder), folder / ("check.part" if only_check else "restore.part")
    if not lock and not only_check:
        print("Stop the server first", file=sys.stderr)
        return 1
    try:
        with (sys.stdin.buffer if source == "-" else open(source, "rb")) as f, open(new, "wb") as out:
            shutil.copyfileobj(f, out)
        if fault := store.check_backup(new):
            print(f"{fault}. Nothing was changed", file=sys.stderr)
            return 1
        accounts, items = store.count(new)
        if not only_check:
            store.restore(folder, new)
    finally:
        new.unlink(missing_ok=True)
        if lock:
            lock.close()
    print(f"{'The backup is complete' if only_check else 'Restored'}: {accounts} account{'s' * (accounts != 1)}, {items} items" + ("" if only_check else ". What was here before is in sync.db.old"), file=sys.stderr)
    return 0


def main(args: list[str]) -> int:
    folder, cmd = Path(os.environ.get("SOTTO_DATA") or "/data"), args[0] if args else "serve"
    if cmd == "serve":
        return serve(folder)
    if cmd == "invite" and len(args) in (1, 3) and args[1:2] in ([], ["--days"]):
        return invite(folder, float(args[2]) if len(args) == 3 else 7)
    if cmd == "accounts":
        rows = store.Store(folder).accounts()
        for r in rows:
            print(f"{r['id']}  {r['devices']} device{'s' * (r['devices'] != 1)}, {r['items']} items, {r['size'] / 1e6:.1f} MB")
        print(f"{len(rows)} account{'s' * (len(rows) != 1)}")
        return 0
    if cmd == "remove" and len(args) == 2:
        try:
            gone = store.Store(folder).remove(args[1])
        except ValueError:
            gone = False
        print("Removed, with everything in it" if gone else "There is no account with that number", file=sys.stderr)
        return int(not gone)
    if cmd == "backup" and len(args) == 2:
        return backup(folder, args[1])
    if cmd in ("restore", "check") and len(args) == 2:
        return restore(folder, args[1], only_check=cmd == "check")
    if cmd == "health":
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{os.environ.get('SOTTO_PORT') or 8000}/health", timeout=4) as r:
                return 0 if json.load(r).get("ok") else 1
        except (OSError, ValueError):
            return 1
    print(USAGE, file=sys.stderr if cmd not in ("help", "--help", "-h") else sys.stdout)
    return 0 if cmd in ("help", "--help", "-h") else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
