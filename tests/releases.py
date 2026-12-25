"""A stand-in for GitHub, for the project's update key, and for the installed app, so that an update can be tried without any of them.

The key is made from a sentence that everybody can read here. It must never be the one in sotto/release.py: test_release.py makes sure of that."""
import base64
import hashlib
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from nacl import bindings as sodium

ROOT = Path(__file__).parents[1]
SEED = hashlib.sha256(b"TEST KEY of LibreWispr. Everybody knows it, so it must never sign or check a release").digest()
TEST_KEY = base64.b64encode(sodium.crypto_sign_seed_keypair(SEED)[0]).decode()


def signed(listed: bytes, seed: bytes = SEED) -> bytes:
    return base64.b64encode(sodium.crypto_sign(listed, sodium.crypto_sign_seed_keypair(seed)[1])[:64]) + b"\n"


def listing(files: dict[str, bytes]) -> bytes:
    return "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode()


class GitHub:
    """api.github.com, github.com and the host that keeps the files, which the second one sends everybody on to. Each has its own address, as the real ones do."""

    def __init__(self, port: int = 0):
        self.asked, self.releases, self.newest = [], {}, ""
        self.notes = "- **Undo after deleting.** For six seconds.\n- **A search field** in the dictionary."
        self.cut = None     # the connection breaks off after so many bytes, once
        self.moved = None   # sends on to this address instead
        self.slow = 0.0     # seconds between two pieces
        self.go = threading.Event()  # with `halt`, the rest of a file comes only after this
        self.halt = False
        there = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                there.asked.append((self.command, self.path, dict(self.headers.items())))
                parts = self.path.strip("/").split("/")
                if parts[-1] == "latest":
                    files = there.releases.get(there.newest, {})
                    return self.say(200, json.dumps({"tag_name": there.newest, "body": there.notes, "draft": False, "prerelease": False,
                                                     "assets": [{"name": n, "size": len(d)} for n, d in files.items()]}).encode())
                if parts[0] == "download":
                    self.send_response(302)
                    self.send_header("Location", there.moved or f"{there.store}/files/{parts[1]}/{parts[2]}?token=1")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return None
                data = there.releases.get(parts[1], {}).get(parts[2].split("?")[0])
                return self.say(200, data) if data is not None else self.say(404, b"Not Found")

            def say(self, status, data):
                size, begin = len(data), 0
                if (wanted := self.headers.get("Range")) and status == 200:
                    begin, status = int(wanted[6:-1]), 206
                    if begin >= size:
                        status, data, begin = 416, b"", 0
                self.send_response(status)
                self.send_header("Content-Length", str(len(data) - begin))
                self.end_headers()
                data = data[begin:]
                if there.cut is not None and size > 1000:
                    data, there.cut = data[:there.cut], None
                    self.close_connection = True
                for i in range(0, len(data), 1 << 16):
                    if there.halt and i and size > 1000:
                        there.go.wait(20)
                    self.wfile.write(data[i:i + (1 << 16)])

            def handle(self):
                try:
                    super().handle()
                except OSError:  # whoever asked has gone
                    pass

            def log_message(self, *a):
                pass
        self.servers = [ThreadingHTTPServer(("127.0.0.1", p), Handler) for p in ((port, port + 1) if port else (0, 0))]
        for s in self.servers:
            s.daemon_threads = True
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.site, self.store = (f"http://127.0.0.1:{s.server_port}" for s in self.servers)

    def publish(self, version: str, files: dict[str, bytes], seed: bytes | None = SEED) -> dict[str, bytes]:
        """Returns the files of the release, for a test to spoil."""
        listed = listing(files)
        self.newest = f"v{version}"
        self.releases[self.newest] = {**files, "SHA256SUMS.txt": listed, **({"SHA256SUMS.txt.sig": signed(listed, seed)} if seed else {})}
        return self.releases[self.newest]

    def stand_in(self, monkeypatch) -> None:
        from sotto import release, updates
        monkeypatch.setattr(release, "KEY", TEST_KEY)
        monkeypatch.setattr(updates, "URL", f"{self.site}/repos/x/releases/latest")
        monkeypatch.setattr(updates, "FILES", f"{self.site}/download/")
        monkeypatch.setattr(updates, "GITHUB", {self.site, self.store})

    def close(self) -> None:
        for s in self.servers:
            s.shutdown()
            s.server_close()


def app(version: str, folder: Path, works: bool = True, says: str | None = None) -> str:
    """The installed program, as a script: it knows its version, writes down that it was started, and says that it has arrived as the real one does."""
    return f"""#!/bin/sh
# {version}
case $1 in
  --version) echo "{says or version}" ;;
  run) echo "{version} $*" >> "{folder.parents[2]}/started"
       {f'cat "{folder}/result.json" >> "{folder.parents[2]}/started"; echo >> "{folder.parents[2]}/started"; printf %s "{version}" > "{folder}/arrived"; exec sleep 1' if works else 'exit 1'} ;;
esac
{'# padding, so that it comes in more than one piece' * 5000}
"""


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def helper(at: Path, **patches: str) -> list[str]:
    """The helper as a process of its own, as in real life, and with the stand-in key."""
    write(at, f"""#!{sys.executable}
import sys
sys.path.insert(0, {str(ROOT)!r})
from pathlib import Path
from sotto import release, replace
release.KEY, replace.PATIENCE = {TEST_KEY!r}, 5
{chr(10).join(f'replace.{name} = {value}' for name, value in patches.items())}
from sotto.__main__ import main
sys.exit(main())
""")
    return [str(at)]


def alone(env: dict = os.environ) -> dict[str, str]:
    return {k: v for k, v in env.items() if k not in ("APPIMAGE", "APPDIR")}
