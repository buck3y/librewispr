"""Which models a computer gets, with stand-ins for many computers, and what measuring them changes."""
import sys
import time
import wave
from types import SimpleNamespace

import pytest

from test_ahead import to_the_moment

from sotto import best, computer, locallm, localstt
from sotto.config import Config


def chip(name, kind, gb, version=(1, 3), halves=True, dots=True):
    """As Vulkan describes it. kind: 1 built in, 2 a card of its own, 4 the processor in disguise."""
    return {"name": name, "kind": kind, "version": version, "halves": halves, "dots": dots, "gb": gb}


DISGUISED = chip("llvmpipe (LLVM 20.1.2, 256 bits)", 4, 15.6, (1, 4), dots=False)
RADEON = chip("AMD Radeon 780M Graphics", 1, 10.6, (1, 4))
#                        graphics chips, memory, threads, Apple silicon        English, Swedish, Japanese, clean-up
COMPUTERS = {
    "no graphics chip": ([], 15.6, 8, False, "cohere", "ribbon", "cohere", "text-edit-2b"),
    "old Intel laptop": ([chip("Intel(R) HD Graphics 520 (SKL GT2)", 1, 5.8, dots=False), DISGUISED], 7.6, 4, False, "parakeet-en", "ribbon", "cohere", "text-edit-0.8b"),
    "old Intel laptop with much memory": ([chip("Intel(R) UHD Graphics 620 (KBL GT2)", 1, 11.6, dots=False), DISGUISED], 15.6, 8, False, "cohere", "ribbon", "cohere", "text-edit-2b"),
    "very old one, whose driver can't do it": ([chip("Intel(R) HD Graphics 4000 (IVB GT2)", 1, 1.5, (1, 2), halves=False, dots=False)], 7.6, 4, False, "parakeet-en", "ribbon", "cohere", "text-edit-0.8b"),
    "Mac M1, 8 GB": ([], 8, 8, True, "cohere-nano", "ribbon", "cohere-nano", "text-edit-0.8b"),
    "Mac M3, 16 GB": ([], 16, 8, True, "cohere-2b", "ribbon", "cohere-2b", "text-edit-2b"),
    "gaming PC, 8 GB of video memory": ([chip("Intel(R) UHD Graphics 770", 1, 15.8), chip("NVIDIA GeForce RTX 4060", 2, 8.0)], 31.8, 20, False, "cohere-2b", "ribbon", "cohere-2b", "text-edit-2b"),
    "PC with a small card": ([chip("NVIDIA GeForce GTX 1650", 2, 4.0)], 15.9, 12, False, "cohere-nano", "ribbon", "cohere-nano", "text-edit-2b"),
    "PC with a card that is too small": ([chip("NVIDIA GeForce GT 1030", 2, 2.0)], 15.9, 12, False, "cohere", "ribbon", "cohere", "text-edit-2b"),
    "laptop, 8 GB": ([chip("Intel(R) Iris(R) Xe Graphics (TGL GT2)", 1, 5.7), DISGUISED], 7.5, 8, False, "cohere-nano", "ribbon", "cohere-nano", "text-edit-0.8b"),
    "the laptop it was measured on": ([DISGUISED, RADEON], 30.6, 16, False, "cohere-2b", "ribbon", "cohere-2b", "text-edit-2b"),
    "virtual machine without Vulkan": ([DISGUISED], 7.8, 4, False, "parakeet-en", "ribbon", "cohere", "text-edit-0.8b"),
}


def pretend(monkeypatch, found, gb, threads, mac):
    monkeypatch.setattr(computer, "MAC", mac)
    monkeypatch.setattr(computer.platform, "machine", lambda: "arm64" if mac else "x86_64")
    for module in (computer, locallm):
        monkeypatch.setattr(module, "memory_gb", lambda: gb)
    monkeypatch.setattr(locallm, "ROOMY", gb >= 15.5)
    monkeypatch.setattr(localstt.os, "cpu_count", lambda: threads)
    monkeypatch.setattr(localstt, "available", lambda: list(localstt.MODELS))
    monkeypatch.setattr(localstt, "installed", lambda m: False)
    monkeypatch.setattr(computer, "_known", computer.best(found))
    monkeypatch.setattr(locallm, "ON_PROCESSOR", set())


@pytest.mark.parametrize("name", COMPUTERS)
def test_every_computer_gets_what_suits_it(monkeypatch, name):
    found, gb, threads, mac, english, swedish, japanese, cleaner = COMPUTERS[name]
    pretend(monkeypatch, found, gb, threads, mac)
    assert (localstt.recommended("en"), localstt.recommended("sv"), localstt.recommended("ja"), locallm.recommended()) == (english, swedish, japanese, cleaner)


@pytest.mark.parametrize("does", ["import os; os.abort()", "import time; time.sleep(60)", "import sys; open(sys.argv[1], 'w').write('rubb')", "import sys; open(sys.argv[1], 'w').write('[{}]')"])
def test_a_driver_that_crashes_or_hangs_costs_nothing(monkeypatch, does):
    monkeypatch.setattr(computer, "MAC", False)
    monkeypatch.setattr(computer, "ASK_S", 3 if "sleep" not in does else 0.5)
    monkeypatch.setattr(computer, "_known", computer.Graphics("from before", True, 8, True))
    monkeypatch.setattr(computer, "_asked", computer.threading.Event())
    monkeypatch.setattr(computer, "_program", lambda path: [sys.executable, "-c", does, path])
    begun = time.monotonic()
    assert computer.ask() is None and computer.graphics() is None and time.monotonic() - begun < 5
    pretend(monkeypatch, [], 15.6, 8, False)
    assert localstt.recommended("en") == "cohere"


def test_the_question_itself(tmp_path, monkeypatch):
    """Whatever this computer has: the program answers, in a file, and says nothing when there is no Vulkan."""
    monkeypatch.setattr(computer, "MAC", False)
    for f in computer._question():
        assert f["name"] and f["kind"] in range(5) and f["version"] >= (1, 0) and f["gb"] >= 0
    monkeypatch.setattr(computer.ctypes, "CDLL", lambda name: (_ for _ in ()).throw(OSError(name)))
    assert computer.answer(str(tmp_path / "x")) == 0 and (tmp_path / "x").read_text() == "[]"


# --- after measuring ------------------------------------------------------------------------------------------

def test_a_slow_choice_gives_way_to_the_most_accurate_that_is_clearly_faster(monkeypatch):
    pretend(monkeypatch, [], 15.6, 8, False)
    assert localstt.recommended("en", {"cohere": 900}) == "cohere", "nobody waits long for that"
    assert localstt.recommended("en", {"cohere": 2400}) == "parakeet-small" and localstt.recommended("ja", {"cohere": 2400}) == "cohere", "nothing faster knows Japanese"
    assert localstt.faster("cohere", "en", {"cohere": 2400, "parakeet-en": 1100}) == "parakeet-en", "what was measured counts, not what was expected"
    pretend(monkeypatch, [RADEON], 30, 16, False)
    assert localstt.faster("cohere", "en", {"cohere": 1500}) == "cohere-nano" and localstt.faster("cohere-2b", "en", {"cohere-2b": 1900}) == "cohere-nano"
    locallm.ON_PROCESSOR.update(("cohere-nano", "cohere-2b"))
    assert localstt.recommended("en", {"cohere-2b": 4000, "cohere-nano": 2200}) == "cohere", "the same model, by the engine that is quicker on a processor"


def test_of_two_that_work_together_the_quick_one_is_waited_for(monkeypatch):
    pretend(monkeypatch, [RADEON], 30, 16, False)
    times = {"cohere-2b": 1900, "cohere-nano": 200}
    assert localstt.wait("cohere-2b", times) == 1900
    monkeypatch.setattr(localstt, "installed", lambda m: True)
    assert localstt.wait("cohere-2b", times) == 200 and localstt.wait("cohere-2b", {**times, "cohere-2b": 3500}) == 3500, "one that falls behind while somebody talks is no help"
    assert localstt.recommended("en", {**times, "cohere-2b": 3500}) == "cohere-nano"


def test_the_clean_up_model_goes_by_time_too(monkeypatch):
    pretend(monkeypatch, [RADEON], 30, 16, False)
    assert locallm.recommended({"text-edit-2b": 700}) == "text-edit-2b" and locallm.recommended({"text-edit-2b": 1800}) == "text-edit-0.8b"
    assert locallm.recommended({"text-edit-2b": 1800, "text-edit-0.8b": 1700}) == "text-edit-2b", "for a tenth of a second, nobody changes models"


class Ear:
    """A speech model that takes a while, on each of the two chips."""
    ms, says, made = {False: 0, True: 0}, {False: computer.SAID, True: computer.SAID}, []

    def __init__(self, processor=None):
        self.on_processor, self.closed = bool(processor), False
        self.made.append(self)

    def has(self, name):
        return False

    def peek(self, name, pcm, language, clean, talk, wanted):
        if self.closed:
            raise localstt.SpeechError("closed")
        wanted()
        time.sleep(self.ms[self.on_processor] / 1000)
        return self.says[self.on_processor]

    def close(self):
        self.closed = True

    stop = close


@pytest.fixture
def watch(monkeypatch):
    pretend(monkeypatch, [RADEON], 30, 16, False)
    monkeypatch.setattr(localstt, "Recognizer", Ear)
    monkeypatch.setattr(computer, "USUAL", {**computer.USUAL, "cohere-nano": (10, 40)})
    monkeypatch.setattr(Ear, "made", [])
    client = SimpleNamespace(local=Ear(), local_quick=Ear(), local_llm=Ear(), hurry=lambda: None)
    Ear.made.clear()
    return computer.Stopwatch(client, lambda: False)


@to_the_moment
@pytest.mark.parametrize("graphics, processor, garbled, better", [(5, 1, False, False), (40, 80, False, False), (80, 40, False, True), (42, 40, False, False), (5, 40, True, True)])
def test_the_processor_does_it_if_the_graphics_chip_is_slower_or_wrong(watch, monkeypatch, graphics, processor, garbled, better):
    monkeypatch.setattr(Ear, "ms", {False: graphics, True: processor})
    monkeypatch.setattr(Ear, "says", {False: "Thank you. Thank you. Thank you." if garbled else computer.SAID, True: computer.SAID.lower().replace("again ", "")})
    got = watch.time("cohere-nano")
    assert got["processor"] is better and (processor if better else graphics) <= got["ms"] < 200
    assert len(Ear.made) == (1 if graphics == 5 and not garbled else 2) and all(e.closed for e in Ear.made), "one that is quick isn't tried twice, and nothing stays in memory"


def test_a_model_that_only_makes_things_up_has_no_time(watch, monkeypatch):
    monkeypatch.setattr(Ear, "says", {False: "Thank you.", True: ""})
    assert watch.time("cohere-nano") == {"ms": 0, "processor": False}


def test_measuring_ends_at_once_for_somebody_who_talks(watch, monkeypatch):
    monkeypatch.setattr(Ear, "ms", {False: 300, True: 300})
    got = []
    t = computer.threading.Thread(target=lambda: got.append(watch.time("cohere-nano")))
    t.start()
    time.sleep(0.1)
    watch.halt()
    t.join(1)
    assert got == [None] and Ear.made[0].closed and len(Ear.made) == 1


def test_the_sample_is_small_and_what_it_says_is_known():
    with wave.open(str(computer.SAMPLE)) as f:
        assert (f.getframerate(), f.getnchannels(), f.getsampwidth()) == (16000, 1, 2) and 5.5 < f.getnframes() / 16000 < 6.5
    assert computer.SAMPLE.stat().st_size < 200_000
    assert computer.heard_right("could you send me the notes from this morning i'd like to read them before we meet on thursday afternoon") and not computer.heard_right("I'd like to thank you.")


def test_the_engine_is_told_which_chip(tmp_path, monkeypatch):
    started = []

    class Runs:
        pid, stdin, _handle = 1, None, 0

        def __init__(self, cmd, **_):
            started.append(cmd[cmd.index("--device") + 1] if "--device" in cmd else "graphics")
            self.over = False

        def poll(self):
            return 1 if self.over else None

        def kill(self):
            self.over = True

        def wait(self, *_):
            pass
    monkeypatch.setattr(locallm.subprocess, "Popen", Runs)
    monkeypatch.setattr(locallm.httpx, "get", lambda *a, **k: SimpleNamespace(is_success=True))
    for name, fake in (("root", lambda: tmp_path), ("_engine", lambda since=0: tmp_path / "llama-server"), ("installed", lambda name: True), ("ON_PROCESSOR", set())):
        monkeypatch.setattr(locallm, name, fake)
    s = locallm.LocalServer()
    assert s.ensure("cohere-nano") and s.ensure("cohere-nano") and started == ["graphics"] and not s.on_processor
    locallm.ON_PROCESSOR.add("cohere-nano")
    assert s.ensure("cohere-nano") and s.ensure("cohere-nano") and started == ["graphics", "none"] and s.on_processor, "it changes over by itself, once"
    forced = locallm.LocalServer(processor=False)
    assert forced.ensure("cohere-nano") and started[-1] == "graphics"
    for server in (s, forced):
        server.close()


# --- keeping it, and saying so ----------------------------------------------------------------------------------

class Engine(best.QObject):
    changed, delivered = best.Signal(), best.Signal()

    def __init__(self):
        super().__init__()
        self.recorder, self.working, self.state, self.last_input, self.offered = None, False, "idle", -1000.0, []

    def offer(self, *what):
        self.offered.append(what)


class Hub(best.QObject):
    modelsChanged = best.Signal()

    def __init__(self, config):
        super().__init__()
        self.config, self.engine, self.client, self.notes = config, Engine(), SimpleNamespace(get_ready=lambda: self.ready.append(1), pace=localstt.Pace()), SimpleNamespace(active=False)
        self.jobs, self.loading, self.spoken, self.used, self.ready = {}, False, "en", [], []

    def useModel(self, name):
        self.used.append(name)

    def met(self):
        pass


@pytest.fixture
def hub(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    pretend(monkeypatch, [RADEON], 30, 16, False)
    here = {"cohere"}
    monkeypatch.setattr(localstt, "installed", lambda m: m in here)
    monkeypatch.setattr(locallm, "installed", lambda m: m in here)
    monkeypatch.setattr(best.os, "getloadavg", lambda: (0, 0, 0), raising=False)
    timed = []

    class Watch:
        halted = emptied = False
        took = {"cohere": 2400, "cohere-nano": 300, "text-edit-2b": 500}

        def __init__(self, client, busy):
            Watch.last = self

        def time(self, name):
            timed.append(name)
            return None if self.halted else {"ms": self.took[name], "processor": name == "text-edit-2b"}

        def halt(self):
            self.halted = True
    monkeypatch.setattr(computer, "Stopwatch", Watch)
    h = Hub(Config(tmp_path / "config.json"))
    h.here, h.timed, h.Watch = here, timed, Watch

    def fresh():
        return best.Best(h)

    def settle(b):
        end = time.monotonic() + 3
        while b._stopwatch and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.002)
    h.fresh, h.settle = fresh, settle
    return h


def test_it_measures_once_after_a_download_and_after_an_update_and_keeps_it(hub, monkeypatch):
    b = hub.fresh()
    hub.engine.last_input = time.monotonic()
    b.look()
    assert not b._stopwatch, "somebody was just here"
    hub.engine.last_input, hub.loading = -1000.0, True
    b.look()
    assert not b._stopwatch, "a download is running"
    hub.loading = False
    b.look()
    hub.settle(b)
    b.look()
    assert hub.timed == ["cohere"] and b.times == {"cohere": 2400} and not b._stopwatch and not hub.ready
    hub.here.add("text-edit-2b")
    b = hub.fresh()  # the next start
    b.look()
    hub.settle(b)
    assert hub.timed == ["cohere", "text-edit-2b"] and b.times == {"cohere": 2400, "text-edit-2b": 500} and locallm.ON_PROCESSOR == {"text-edit-2b"}
    end = time.monotonic() + 2
    while not hub.ready and time.monotonic() < end:
        time.sleep(0.002)
    assert hub.ready, "it runs on the other chip now, and nobody should wait for that"
    monkeypatch.setattr(best, "__version__", "99.0")
    b.look()
    hub.settle(b)
    assert hub.timed[2:] == ["cohere", "text-edit-2b"], "once more with a new version"
    monkeypatch.setattr(best, "this_computer", lambda: "another one")
    assert hub.fresh().times == {} and locallm.ON_PROCESSOR == set(), "settings that were taken along"


def test_another_graphics_chip_makes_the_old_times_worthless(hub, monkeypatch):
    b = hub.fresh()
    b._know()
    b.look()
    hub.settle(b)
    b._know()
    assert b.times
    monkeypatch.setattr(computer, "_known", computer.best([chip("NVIDIA GeForce RTX 4060", 2, 8.0)]))
    b._know()
    assert not b.times and b._due() == ["cohere"]


def test_somebody_who_begins_to_talk_is_not_kept_waiting(hub):
    b = hub.fresh()
    b.look()
    hub.engine.recorder = object()
    hub.engine.changed.emit()
    end = time.monotonic() + 2
    while not hub.Watch.last.halted and time.monotonic() < end:
        time.sleep(0.002)
    assert hub.Watch.last.halted
    hub.engine.recorder = None
    hub.settle(b)


def test_it_says_once_that_another_model_is_faster(hub):
    b = hub.fresh()
    b.say()
    assert not hub.engine.offered, "nothing was measured yet"
    b.look()
    hub.settle(b)
    hub.engine.state = "notice"
    b.say()
    assert not hub.engine.offered, "not over something else"
    hub.engine.state = "idle"
    b.say()
    b.say()
    hub.fresh().say()
    (what, button, do, why), = hub.engine.offered
    assert (what, button, why) == ("Dictation takes about 2.4 seconds here", "Use it", "Cohere Nano is faster. It's a download of 0.5 GB.") and not hub.used
    do()
    assert hub.used == ["cohere-nano"] and hub.config["stt_local"] == "cohere", "nothing changes without a click"


def test_the_choice_at_the_top_says_why_if_the_one_in_use_is_slow(hub):
    for ms, why in ((2100, "The one you use takes 2.1 seconds for a sentence on this computer. This one is clearly faster. The large one listens"), (700, "The large one listens")):
        hub.config.data["measured"] = {"computer": best.this_computer(), "models": {"cohere": {"ms": ms, "processor": False, "version": "x"}}}
        assert hub.fresh().card["detail"].startswith(why)


def test_the_large_one_alone_is_offered_the_quick_one(hub):
    hub.here.clear()
    hub.here.add("cohere-2b")
    hub.config.data["stt_local"] = "cohere-2b"
    hub.config.data["measured"] = {"computer": best.this_computer(), "models": {"cohere-2b": {"ms": 1900, "processor": False, "version": best.__version__}}}
    b = hub.fresh()
    assert b.tip() == ("cohere-nano", "Dictation takes about 1.9 seconds here", "Cohere Nano makes it faster.")
    card = b.card
    assert card["adds"] and not card["used"] and card["mb"] == localstt.MODELS["cohere-nano"]["mb"] and card["label"] == "Cohere Transcribe, full size, with Cohere Nano"
    assert b.about("cohere-nano")["helps"] and b.about("cohere-2b")["accurate"]
    hub.here.add("cohere-nano")
    assert b.card["used"] and not b.card["adds"] and b.tip()[0] == ""


def test_a_slow_large_model_leaves_the_last_words_to_the_quick_one(hub):
    hub.here.clear()
    hub.here.update(("cohere-2b", "cohere-nano"))
    hub.config.data["stt_local"] = "cohere-2b"
    for ms, up_to, waits in ((450, 8, 450), (1400, 3, 210)):
        hub.config.data["measured"] = {"computer": best.this_computer(), "models": {m: {"ms": t, "processor": False, "version": best.__version__} for m, t in (("cohere-2b", ms), ("cohere-nano", 210))}}
        b = hub.fresh()
        assert hub.client.short_s == up_to and localstt.wait("cohere-2b", b.times) == waits and b.tip()[0] == ""


def test_marks_and_times(hub):
    hub.here.update(("cohere-nano", "parakeet-en", "text-edit-2b"))
    hub.config.data["measured"] = {"computer": best.this_computer(), "models": {m: {"ms": ms, "processor": False, "version": "x"} for m, ms in (("cohere", 620), ("cohere-nano", 204), ("parakeet-en", 260), ("text-edit-2b", 0))}}
    b = hub.fresh()
    assert b.about("cohere-nano")["fastest"] and b.about("cohere-nano")["time"] == "A sentence takes 0.2 seconds on this computer."
    assert not b.about("cohere")["fastest"] and not b.about("text-edit-2b")["fastest"] and b.about("text-edit-2b")["time"] == ""
    assert best.seconds(1000) == "1 second" and best.seconds(40) == "0.1 seconds" and best.seconds(2000) == "2 seconds"
    hub.spoken = "sv"
    assert b.about("ribbon")["accurate"] and not b.about("cohere-2b")["accurate"] and b.speech() == "ribbon"
