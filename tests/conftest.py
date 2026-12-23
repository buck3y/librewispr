import os
import tempfile

# Never touch the real settings or history, whatever a test does.
_tmp = tempfile.mkdtemp(prefix="sotto-tests-")
for _v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{_v}_HOME"] = _tmp
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
