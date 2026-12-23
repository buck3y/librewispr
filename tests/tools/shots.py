"""Renders every page to PNGs with sample data. Run on a throwaway display: python shots.py OUTDIR"""
import os
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp(prefix="sotto-shots-")
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = f"{tmp}/{v.lower()}"
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)

from PySide6.QtCore import QTimer  # noqa: E402

from sotto import app  # noqa: E402

app.Client.check = lambda self: {"ok": True, "llm": True, "message": ""}
a = app.App(sys.argv[:1])
s = a.store
for raw, t, cls in [
    ("um can you uh send me the draft by friday no wait thursday", "Can you send me the draft by Thursday?", "Slack"),
    ("three things first the login bug second docs third ship two point one", "Three things:\n1. Fix the login bug\n2. Update the docs\n3. Ship 2.1", "ghostty"),
    ("so i looked at the table saw", "So I looked at the table saw and the blade was completely dull. I ordered a new one, it should be here Friday.", "firefox"),
]:
    s.add(raw, t, cls, 5.2, 640, True, True)
s.db.execute("UPDATE history SET ts=ts-86400 WHERE id=1")
for w, m in [("Cloudflare", "cloud flare, cloud flair"), ("llama-swap", "lama swap"), ("Qwen", "quen"), ("SilverBullet", "")]:
    s.add_word(w, m)
s.add_snippet("my calendar link", "https://cal.example.com/sam/30min")
s.add_snippet("review prompt", "Review this diff for correctness bugs only. For each one, give the file, the line, and an input that triggers it.")
a.hub._set_status({"ok": True, "llm": True, "message": ""})
a.hub.poll.stop()
a.config.data.update(name="Sam", llm_model="qwen")
a.client.check = lambda: {"ok": True, "llm": True, "message": ""}
a.hub.dataChanged.emit()

steps = []
for theme in ("light", "dark"):
    steps.append(lambda th=theme: a.hub.set("appearance", th))
    for i, name in enumerate(("home", "dictionary", "snippets", "style", "settings")):
        steps.append(lambda i=i: a.window.setProperty("page", i))
        steps.append(lambda n=f"{theme}-{name}": a.window.grabWindow().save(str(out / f"{n}.png")))


def pill(state, free=False, notice="", action="", bands=(0.95, 0.7, 0.85, 0.5, 0.6, 0.3, 0.2)):
    def go():
        a.engine._free = free
        a.engine._set(state, notice, action)
        a.engine._on_level(list(bands))
    return go


for name, st in {"idle": pill("idle"), "hold": pill("recording"), "free": pill("recording", True), "processing": pill("processing"),
                 "cancelled": pill("notice", notice="Cancelled", action="Undo"), "error": pill("notice", notice="Didn't catch that")}.items():
    steps += [st, lambda: None, lambda n=name: a.pill.grabWindow().save(str(out / f"pill-{n}.png"))]


def tick():
    if not steps:
        return a.qt.quit()
    steps.pop(0)()


t = QTimer(interval=260)
t.timeout.connect(tick)
QTimer.singleShot(900, t.start)
sys.exit(a.run())
