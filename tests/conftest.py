import os
import tempfile

# Never touch the real settings or history, whatever a test does.
_tmp = tempfile.mkdtemp(prefix="sotto-tests-")
for _v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{_v}_HOME"] = _tmp
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Nor the running app, or the terminals and agents that are open.
os.environ.update(HOME=_tmp, TMPDIR=_tmp, TMUX_TMPDIR=_tmp)
for _v in [v for v in os.environ if v.startswith(("TMUX_PANE", "HERDR_", "CLAUDE")) or v == "TMUX"]:
    del os.environ[_v]
tempfile.tempdir = None
