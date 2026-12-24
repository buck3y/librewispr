"""evals/cleanup.py, the 30 tricky dictations every clean-up model is judged by, with an adapter: did it forget anything?

  CLEANER=text-edit-0.8b ADAPTER=adapter.gguf SCALE=1.0 standard.py [-v]"""
import os
import runpy
import sys
import tempfile
from pathlib import Path

os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()  # never the settings of whoever runs this
os.environ["WORKERS"] = "1"
root = Path(__file__).parents[2]
sys.path.insert(0, str(root))
from sotto import config, locallm  # noqa: E402

config.DEFAULTS["llm_local"] = os.environ.get("CLEANER", "text-edit-2b")
start = locallm.LocalServer.__init__


def with_adapter(self, *a, **kw):
    start(self, *a, **kw)
    if os.environ.get("ADAPTER"):
        self.extra = ["--lora-scaled", f"{os.environ['ADAPTER']}:{os.environ.get('SCALE', '1.0')}"]


locallm.LocalServer.__init__ = with_adapter
sys.argv = ["cleanup.py", *sys.argv[1:]]
runpy.run_path(str(root / "evals/cleanup.py"), run_name="__main__")
