"""`sotto selftest [speech.wav]`: does this build have everything it needs? Used on the finished installers.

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
from pathlib import Path


def run(args: list[str], window: bool = True) -> int:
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
    os.environ["SOTTO_HOME"] = f"{tmp}/home"
    os.environ["TMPDIR"] = tmp  # a door of its own as well, so that this can't reach the Sotto that somebody is using

    def interface():
        from PySide6.QtCore import QTimer

        from . import app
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

    def sync():
        import segno

        from . import sealed
        me, key = sealed.new_keys(), sealed.random(32)
        page = sealed.write_page(me, None, bytes(16), {1: key}, {me.sign: me.box}, {}, 0, b"")
        assert sealed.content_keys(page, me) == {1: key} and len(sealed.phrase_of(bytes(16)).split()) == 12
        return f"ok, QR code {segno.make('sotto:join').designator}"

    def folder():
        """The files and the index, both ways."""
        from .config import Config
        from .shelf.mirror import Mirror
        from .store import Store
        home, store, config = Path(tmp) / "folder", Store(f"{tmp}/folder.db"), Config(Path(tmp) / "folder.json")
        mirror = Mirror(home, store.path, config, config.update)
        store.add_word("Zed")
        assert mirror.round(), mirror.trouble
        with open(home / "words.txt", "a", encoding="utf-8") as f:
            f.write("Written by hand\n")
        assert mirror.round(look=True) and len(store.words()) == 2, mirror.trouble or store.words()
        store.add_word("Last")
        assert mirror.round() and "Last\n" in (home / "words.txt").read_text(encoding="utf-8"), mirror.trouble

    def playing():
        from . import playing as p
        return f"{'can' if p.available() else 'can not'} be recorded, permission: {p.permission() or 'none needed'}, a microphone is {'' if p.mic_in_use() else 'not '}in use"
    step("sound", sound)
    step("what the computer plays", playing)
    step("learning", learning)
    step("sync", sync)
    step("folder", folder)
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

    def headless():
        """The engine starts, answers over its socket, and has loaded nothing that draws."""
        import threading
        import time

        from sotto_cli import wire

        from . import __version__
        got = {}

        def ask():
            for _ in range(100):
                try:
                    wire.connect(1, here=True).close()
                    got.update(wire.hello())
                    return wire.tell("quit", here=True)
                except wire.NotRunning:
                    time.sleep(0.1)
        threading.Thread(target=ask, daemon=True).start()
        from .headless import run as engine
        code = engine(stay=True)
        assert code == 0 and got.get("version") == __version__ and not got["window"], got
        drawn = [m for m in ("PySide6.QtWidgets", "PySide6.QtQml", "PySide6.QtQuick") if m in sys.modules]
        assert not drawn, drawn
        return f"answers, {len(got['can'])} requests, version {__version__}"
    step("interface", interface) if window else step("engine by itself", headless)
    report["ok"] = ok
    out = json.dumps(report, indent=2)
    print(out)
    if path := os.environ.get("SOTTO_SELFTEST_OUT"):
        with open(path, "w", encoding="utf-8") as f:
            f.write(out)
    return 0 if ok else 1
