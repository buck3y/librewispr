"""How long each model takes on this computer for the sample that LibreWispr measures itself with, for the table in docs/models.md. No windows, no sound.
python times.py MODELS_FOLDER [MODEL ...]      without a name, all that are in the folder"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.update({f"XDG_{v}_HOME": tempfile.mkdtemp(prefix="sotto-times-") for v in ("CONFIG", "DATA", "CACHE")}, SOTTO_MODELS=os.path.abspath(sys.argv[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sotto import computer, locallm, localstt  # noqa: E402
from sotto.client import Client  # noqa: E402
from sotto.config import Config  # noqa: E402

chip = computer.ask()
print(f"{os.cpu_count()} threads, {computer.memory_gb():.0f} GB, {chip or 'no graphics chip that can be used'}", flush=True)
watch = computer.Stopwatch(Client(Config()), lambda: False)
for name in sys.argv[2:] or [m for m in (*localstt.MODELS, *locallm.MODELS) if (localstt if m in localstt.MODELS else locallm).installed(m)]:
    for processor in (False, True) if name in locallm._ALL and chip else (True,):
        ms, right, on = watch._run(name, processor)
        print(f"{name:16}{'processor' if on or name not in locallm._ALL else 'graphics':11}{ms:6} ms{'' if right else ', and the words were wrong'}", flush=True)
