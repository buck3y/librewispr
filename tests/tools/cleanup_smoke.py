"""One-click clean-up on this operating system: download the engine and the small model the way the app does, and use them."""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sotto import locallm  # noqa: E402
from sotto.client import Client  # noqa: E402
from sotto.config import Config  # noqa: E402
from sotto.learn import Personal, Term  # noqa: E402

NAME = "text-edit-0.8b"
if not locallm.installed(NAME):
    locallm.download(NAME, lambda *a: None)
c = Client(Config(Path(tempfile.mkdtemp()) / "config.json"))
c.config.update({"llm_local": NAME})
begun = time.monotonic()
c.warm_up()
print(f"ready after {time.monotonic() - begun:.1f} s, {'processor' if c.local_llm.on_processor else 'graphics or processor'}", flush=True)
bad = 0
for said, want, never in (("um can you send me the the report by friday no wait thursday end of day", "Thursday", "Friday"),
                          ("so uh why is quen so slow today", "Qwen", "uh ")):
    begun = time.monotonic()
    got, polished = c.clean(said, "other", "formal", Personal([Term("Qwen", uses=3)]))
    ok = polished and want in got and never not in got
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {round((time.monotonic() - begun) * 1000)} ms  {got!r}", flush=True)
process = c.local_llm._proc
c.local_llm.stop()
print("ok   the engine is gone" if process and process.poll() is not None else "FAIL still running")
sys.exit(bool(bad))
