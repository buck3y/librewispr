"""Which models are best on this computer: chosen by what it has, then measured while nobody dictates, and said once if another one would be faster. See docs/models.md."""
from __future__ import annotations

import os
import platform
import threading
import time

from PySide6.QtCore import Property, QObject, QTimer, Signal

from . import __version__, computer, locallm, localstt
from .engine import log
from .system import WINDOWS, memory_gb

TOGETHER = "The large one listens while you talk. After a long dictation, the small one hears your last words, so the text is there as soon as you stop."
QUIET_S = 60  # so long after the last dictation, nobody minds the work


def this_computer() -> str:
    """Settings can be taken along to another one, where the times mean nothing."""
    return f"{platform.system()} {platform.machine()}, {os.cpu_count()} threads, {memory_gb():.0f} GB"


def seconds(ms: int) -> str:
    return f"{max(ms, 100) / 1000:.1f}".removesuffix(".0") + (" second" if 950 <= ms < 1050 else " seconds")


class Best(QObject):
    changed = Signal()
    _met = Signal()
    _timed = Signal(str, object)

    def __init__(self, hub):
        super().__init__(hub)
        self.hub, self.config, self.client, self.engine = hub, hub.config, hub.client, hub.engine
        self._stopwatch: computer.Stopwatch | None = None
        self._moved = False  # a model runs on the other chip from now on
        kept = self.config["measured"]
        self._kept: dict = kept if kept.get("computer") == this_computer() else {"computer": this_computer()}
        self._apply()
        self._met.connect(self._know)
        self._timed.connect(self._keep)
        hub.modelsChanged.connect(self.changed)
        self._timer = QTimer(self, interval=20_000)
        self._timer.timeout.connect(self.look)
        self._timer.start()
        self.engine.changed.connect(self._make_way)
        self.engine.delivered.connect(lambda: QTimer.singleShot(1500, self.say))  # when somebody has just waited, and the text is there

    # --- what there is ------------------------------------------------------------------------------------
    def begin(self) -> None:
        """Ask for the graphics chip. The rest is known at once."""
        threading.Thread(target=lambda: (computer.ask(), self._met.emit()), daemon=True).start()

    def _know(self) -> None:
        chip = computer.graphics()
        if self._kept.setdefault("graphics", chip.name if chip else "") != (chip.name if chip else ""):  # another one than when it was measured
            self._kept = {"computer": this_computer(), "graphics": chip.name if chip else "", "told": self._kept.get("told", [])}
            self._apply()
        self.hub.met()

    @property
    def times(self) -> dict[str, int]:
        """ms for one sentence, of the models that were measured here."""
        return {m: t["ms"] for m, t in self._kept.get("models", {}).items() if t["ms"]}

    @property
    def language(self) -> str:
        return self.hub.spoken or self.config["language"]

    def speech(self) -> str:
        return localstt.recommended(self.language, self.times)

    def cleaner(self) -> str:
        return locallm.recommended(self.times)

    # --- on the Models page -------------------------------------------------------------------------------
    def about(self, name: str) -> dict:
        """What the page says about a model that can be chosen there."""
        times, speech = self.times, name in localstt.MODELS
        kind = localstt if speech else locallm
        here = [m for m in times if m in kind.MODELS and kind.installed(m)]
        chosen = self.config["stt_local"]
        return {"time": self._sentence(times.get(name, 0)), "fastest": len(here) > 1 and name == min(here, key=times.get), "accurate": speech and name == localstt.most_accurate(self.language),
                "best": name == (self.speech() if speech else self.cleaner()), "helps": speech and name != chosen and name in localstt.together(chosen) and self.config["stt_source"] == "builtin"}

    @staticmethod
    def _sentence(ms: int) -> str:
        return f"A sentence takes {seconds(ms)} on this computer." if ms else ""

    def _card(self) -> dict:
        """The choice at the top: the best speech model for this computer, or two that work together."""
        c, name = self.config, self.speech()
        parts, gone, jobs = localstt.together(name), localstt.missing(name), self.hub.jobs
        size, chosen = {m: localstt.MODELS[m]["mb"] for m in parts}, c["stt_source"] == "builtin" and c["stt_local"] == name
        working = [m for m in parts if m in jobs and not jobs[m]["error"]]
        now = localstt.wait(c["stt_local"], self.times) if c["stt_source"] == "builtin" and not chosen else 0
        why = f"The one you use takes {seconds(now)} for a sentence on this computer. This one is clearly faster. " if now > computer.SLOW_MS else ""
        return {"id": name, "label": localstt.label(name), "mb": sum(size[m] for m in gone), "used": chosen and not gone, "adds": chosen and len(gone) < len(parts) and bool(gone), "parts": list(parts),
                "detail": why + (TOGETHER if len(parts) > 1 else localstt.MODELS[name]["detail"]), "time": self._sentence(localstt.wait(name, self.times)), "busy": bool(working),
                "share": sum(size[m] * (jobs[m]["progress"] if m in working else m not in gone) for m in parts) / sum(size.values()), "trouble": next((jobs[m]["error"] for m in parts if m in jobs and jobs[m]["error"]), "")}

    card = Property(dict, _card, notify=changed)

    # --- measuring ----------------------------------------------------------------------------------------
    def _due(self) -> list[str]:
        """After a download, and after an update: whatever is used on this computer and wasn't measured by this version. The chosen ones first."""
        c, known = self.config, self._kept.get("models", {})
        found = [m for m in dict.fromkeys((*localstt.together(c["stt_local"]), *localstt.available())) if localstt.installed(m)] if c["stt_source"] == "builtin" else []
        if c["cleanup"] and c["llm_source"] == "builtin":
            found += [m for m in locallm.MODELS if locallm.installed(m)]
        return [m for m in found if known.get(m, {}).get("version") != __version__]

    def _busy(self) -> bool:
        return bool(self.engine.recorder or self.engine.working or self.engine.state != "idle" or self.hub.notes.active or time.monotonic() - self.engine.last_input < QUIET_S)

    def look(self) -> None:
        """Measure, if there's something to measure and this is a good moment."""
        if self._stopwatch or self._busy() or self.hub.loading or not WINDOWS and os.getloadavg()[0] > (os.cpu_count() or 4) / 2:
            return
        if not (due := self._due()):
            return
        self._stopwatch = watch = computer.Stopwatch(self.client, self._busy)
        log("measuring", *due)

        def work() -> None:
            for name in due:
                try:
                    got = watch.time(name)
                except Exception:  # whatever it is, trying again and again wouldn't help
                    got = {"ms": 0, "processor": False}
                if not got:
                    break
                self._timed.emit(name, got)
            self._timed.emit("", None)
        threading.Thread(target=work, name="sotto-stopwatch", daemon=True).start()

    def _make_way(self) -> None:
        if self._stopwatch and self.engine.recorder:
            threading.Thread(target=self._stopwatch.halt, daemon=True).start()  # somebody is talking already: not even this may hold them up

    def close(self) -> None:
        self._timer.stop()
        if self._stopwatch:
            self._stopwatch.halt()

    def _keep(self, name: str, got: dict | None) -> None:
        log("measured", name or "it's over", got or "")
        if not got:
            again, self._stopwatch, self._moved = self._moved or self._stopwatch.emptied, None, False
            if again and locallm.ROOMY and not self.engine.recorder:  # have them ready again, for the next dictation
                threading.Thread(target=self.client.get_ready, daemon=True).start()
            return
        self._moved |= got["processor"] != (name in locallm.ON_PROCESSOR)
        self._kept = {**self._kept, "models": {**self._kept.get("models", {}), name: {**got, "version": __version__}}}
        self.config.set("measured", self._kept)
        self._apply()
        self.hub.modelsChanged.emit()

    def _apply(self) -> None:
        locallm.ON_PROCESSOR.clear()
        locallm.ON_PROCESSOR.update(m for m, t in self._kept.get("models", {}).items() if t["processor"])
        self.client.short_s = localstt.short_s(self.times)
        self.client.pace.sample_ms = self.times.get(locallm.SPEECH, self.client.pace.sample_ms)

    # --- saying so ----------------------------------------------------------------------------------------
    def tip(self) -> tuple[str, str, str]:
        """What to say, about which model, and how it helps. Empty if everything is quick, or it was said before."""
        c, told = self.config, self._kept.get("told", [])
        if c["stt_source"] == "builtin" and not c["stt_coming"] and localstt.installed(c["stt_local"]):
            now, ms = c["stt_local"], localstt.wait(c["stt_local"], self.times)
            other = next((m for m in localstt.missing(now)), "") if ms > computer.SLOW_MS else ""  # the quick one that belongs to it
            other = other or localstt.faster(now, self.language, self.times)
            if other and other not in told:
                return other, f"Dictation takes about {seconds(ms)} here", f"{localstt.MODELS[other]['label']} {'makes it faster' if other in localstt.together(now) else 'is faster'}."
        ms = self.times.get(c["llm_local"], 0)
        if c["cleanup"] and c["llm_source"] == "builtin" and ms > computer.SLOW_MS and (other := self.cleaner()) != c["llm_local"] and other not in told:
            return other, f"Tidying up takes about {seconds(ms)} here", f"{locallm.MODELS[other]['label']} is faster."
        return "", "", ""

    def say(self) -> None:
        """Once, with one button."""
        name, what, why = self.tip()
        if not name or self.engine.state != "idle" or self._stopwatch:
            return
        there, mb = (localstt.installed, localstt.MODELS) if name in localstt.MODELS else (locallm.installed, locallm.MODELS)
        size = "" if there(name) else f" It's a download of {mb[name]['mb'] / 1000:.1f} GB."
        self._kept = {**self._kept, "told": [*self._kept.get("told", []), name]}
        self.config.set("measured", self._kept)
        self.engine.offer(what, "Use it", lambda: self.hub.useModel(name), why + size)
