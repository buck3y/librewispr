"""Are the samples on the Style page still what the clean-up model writes?  python evals/style.py   (needs Text Edit 2B)"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SOTTO_MODELS", str(Path.home() / ".local/share/sotto/models"))
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = tempfile.mkdtemp(prefix="sotto-style-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sotto import app, locallm  # noqa: E402
from sotto.client import Client  # noqa: E402
from sotto.config import Config  # noqa: E402
from sotto.learn import Personal  # noqa: E402

client, wrong = Client(Config()), 0
client.config.data.update(cleanup=True, llm_source="builtin", llm_local="text-edit-2b")
if not locallm.installed("text-edit-2b") or not client.local_llm.ensure("text-edit-2b"):
    sys.exit("Text Edit 2B isn't there")
page = (app.UI / "StylePage.qml").read_text(encoding="utf-8")
for key, said, samples in re.findall(r'\{ key: "(\w+)".*?said: ("(?:[^"\\]|\\.)*"),\s*samples: (\[.*?\]) \}', page, re.S):
    for style, shown in zip(("formal", "casual", "very_casual"), json.loads(samples)):
        wrote, polished = client.clean(json.loads(said), key, style, Personal())
        good = polished and wrote == shown
        wrong += not good
        print(f"{'ok  ' if good else 'NOT '} {key:8} {style:12} {wrote!r}" + ("" if good else f"\n                           shown: {shown!r}"))
client.local_llm.stop()
print(f"{wrong} differ" if wrong else "all as shown")
sys.exit(bool(wrong))
