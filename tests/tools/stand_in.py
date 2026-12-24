"""A stand-in for a language model, so that a test needs no real one: an OpenAI-compatible server that recognises the made-up slides of
tests/screens.py by comparing pictures, and writes notes by rearranging the transcript it is given. It never adds a word of its own."""
import base64
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import screens  # noqa: E402
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402

from sotto import slides  # noqa: E402

known = {}
for n, (title, lines) in enumerate(screens.SLIDES):
    im = QImage(1280, 720, QImage.Format.Format_RGB32)
    p = QPainter(im)
    screens.slide(p, QRect(0, 0, 1280, 720), n)
    p.end()
    known[n] = slides.small(im)
pictures = []  # what was asked about: (width, height, which slide or None)


def which(jpeg: bytes) -> int | None:
    seen = QImage.fromData(jpeg)
    small = slides.small(seen)
    like = {n: float(np.corrcoef(small[:40].ravel(), k[:40].ravel())[0, 1]) for n, k in known.items()}  # without the camera in the corner
    best = max(like, key=like.get)
    pictures.append((seen.width(), seen.height(), best if like[best] > 0.75 else None))
    return pictures[-1][2]


def answer(messages: list) -> str:
    asked = messages[-1]["content"]
    if isinstance(asked, list):  # a picture
        n = which(base64.b64decode(asked[0]["image_url"]["url"].split(",", 1)[1]))
        return "NOTHING" if n is None else f"# {screens.SLIDES[n][0]}\n\n" + "\n".join(f"- {x}" for x in screens.SLIDES[n][1])
    if "<notes>" in asked:
        first = next((x[2:] for x in asked.splitlines() if x.startswith("- ")), "")
        return f"TITLE: {re.sub(r'[^A-Za-z ]', '', first)[:40].strip()}\nSUMMARY: It was about this: {first}"
    said = re.findall(r"^\[([\d:]+)\] (.+)$", asked, re.M)
    if "write the notes for this stretch" in asked:
        return "\n\n".join(f"### {' '.join(t.split()[:4]).strip('.,?')} ({at})\n\n" + "\n".join(f"- {s}" for s in re.split(r"(?<=[.?!]) ", t)) for at, t in said[::2])
    if "TODO:" in asked:
        lines = [f"TODO: {t}" for _, t in said if "report" in t][:1]
        shown = re.findall(r"<screen>\n# (.+)\n\n- (.+)", asked)
        return "\n".join(lines + ([f"TERM: {a}: {b}" for a, b in shown] if "TERM:" in asked else [])) or "NOTHING"
    return messages[-1]["content"]


class Server(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(json.dumps({"data": [{"id": "stand-in"}], "pictures": pictures}).encode(), "application/json")

    def do_POST(self):
        said = answer(json.loads(self.rfile.read(int(self.headers["content-length"])))["messages"])
        self._send(b"data: " + json.dumps({"choices": [{"delta": {"content": said}}]}).encode() + b"\n\ndata: [DONE]\n\n", "text/event-stream")


def start(port: int = 0) -> int:
    server = ThreadingHTTPServer(("127.0.0.1", port), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_port


if __name__ == "__main__":
    print(start(int(sys.argv[1]) if len(sys.argv) > 1 else 0), flush=True)
    threading.Event().wait()
