"""`librewispr selftest [speech.wav]`: does this build have everything it needs? Used on the finished installers.

Uses throwaway settings. Prints a JSON report, and writes it to $SOTTO_SELFTEST_OUT if set (a windowed
app on Windows has nowhere to print to)."""
from __future__ import annotations

import json
import os
import platform
import shutil
import sys
import tempfile
import traceback
import wave


def run(args: list[str]) -> int:
    report: dict = {"system": platform.platform(), "python": platform.python_version()}
    ok = True

    def step(name, fn):
        nonlocal ok
        try:
            report[name] = fn() or "ok"
        except BaseException:
            ok = False
            report[name] = traceback.format_exc()

    tmp = tempfile.mkdtemp(prefix="sotto-selftest-")
    for v in ("CONFIG", "DATA", "CACHE"):
        os.environ[f"XDG_{v}_HOME"] = tmp

    def interface():
        from PySide6.QtCore import QTimer

        from . import app
        app.SOCKET = f"sotto-selftest-{os.getpid()}"  # or it would take the place of the one that somebody is dictating with
        a = app.App(sys.argv[:1])
        pages = []
        for i in range(a.window.property("pageCount")):
            a.window.setProperty("page", i)
            a.qt.processEvents()
            pages.append(i)
        shot = a.window.grabWindow()
        QTimer.singleShot(1500, a.qt.quit)
        a.run()
        return f"{len(pages)} pages, {shot.width()}x{shot.height()}, version {app.__version__}"

    def speech():
        from . import localstt
        name = next(m for m in localstt.MODELS if localstt.installed(m))
        with wave.open(args[0]) as f:
            assert (f.getframerate(), f.getnchannels(), f.getsampwidth()) == (16000, 1, 2), "need 16 kHz mono 16-bit"
            r = localstt.Recognizer()
            try:
                return r.transcribe(name, f.readframes(f.getnframes()), "en")
            finally:
                r.stop()

    def sound():
        if sys.platform.startswith("linux"):
            return next(filter(None, map(shutil.which, ("parecord", "pw-record"))), None) or "no recorder installed"
        return __import__("sounddevice").get_portaudio_version()[1]

    def learning():
        from .learn import Personal, Term
        fixed = Personal([Term("Qwen", uses=3)]).fix("why is Quen slow")[0]
        assert fixed == "why is Qwen slow", fixed

    def finding():
        import sqlite3

        from .memory import Memory
        from .store import Store
        path = os.path.join(tmp, "selftest.db")
        Store(path).add("x", "The spare key is with Mrs. Halloran", "", 1, 1, True, True)
        m = Memory(path)
        assert m.find("Who has the spare key?").moments, "nothing found" if m.ready else "no full-text search"
        m.close()
        return f"SQLite {sqlite3.sqlite_version}"


    def sync():
        import segno

        from . import sealed
        me, key = sealed.new_keys(), sealed.random(32)
        page = sealed.write_page(me, None, bytes(16), {1: key}, {me.sign: me.box}, {}, 0, b"")
        assert sealed.content_keys(page, me) == {1: key} and len(sealed.phrase_of(bytes(16)).split()) == 12
        return f"ok, QR code {segno.make('sotto:join').designator}"

    def playing():
        from . import playing as p
        return f"{'can' if p.available() else 'can not'} be recorded, permission: {p.permission() or 'none needed'}, a microphone is {'' if p.mic_in_use() else 'not '}in use"
    step("sound", sound)
    step("what the computer plays", playing)
    step("learning", learning)
    step("memory", finding)
    step("sync", sync)
    def runtime():
        from importlib.metadata import version
        from importlib.util import find_spec
        return "sherpa-onnx" + (", onnxruntime" if find_spec("onnxruntime") else ", no onnxruntime (no Cohere)") if find_spec("sherpa_onnx") else version("sherpa-onnx")
    step("engine", runtime)
    if args:
        step("speech", speech)
    def cleanup():
        from .client import Client
        from .config import Config
        from .learn import Personal
        c = Client(Config())
        try:
            got, polished = c.clean("um send it by friday no wait thursday", "other", "formal", Personal())
            assert polished and "hursday" in got and "riday" not in got, got
            return got
        finally:
            c.local_llm.stop()

    from . import locallm
    if any(map(locallm.installed, locallm.MODELS)):
        step("clean-up", cleanup)
    step("interface", interface)
    report["ok"] = ok
    out = json.dumps(report, indent=2)
    print(out)
    if path := os.environ.get("SOTTO_SELFTEST_OUT"):
        with open(path, "w", encoding="utf-8") as f:
            f.write(out)
    return 0 if ok else 1
