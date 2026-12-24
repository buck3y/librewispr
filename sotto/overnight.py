"""What LibreWispr does while nobody needs the computer: go over the day's corrections, and keep what helps.

A new set of habits is only used if it would have saved this person work on dictations it hasn't seen. That is checked in rounds: a fifth of the
corrections since the last change is put aside, habits are learned from all the others, and both the new and the present set are tried on that
fifth. For the test it learns from a single correction where it would normally want two, so what passes is the careless version, and what is used is
the careful one. If the present set does as well, the new one is thrown away and the same corrections count again the next night.

Everything stays in the local database. Nothing is kept but the replacements, and each can be deleted, or a whole night undone.
"""
from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .habits import Earlier, Example, Habit, Habits, errors, learn
from .system import LINUX, MAC, WINDOWS

FEWEST = 5            # corrections before it's worth a look
TRIED = 20            # corrected dictations to try the clean-up model on
ROUNDS = 5
QUIET_S = 10 * 60     # nobody touched the keyboard or talked for this long
EVERY_S = 20 * 3600   # once a night
HOT_C = 80


@dataclass
class Night:
    """What came out of it."""
    habits: list[Habit]                                   # all of them, new and old
    new: list[Habit] = field(default_factory=list)
    changed: list[Habit] = field(default_factory=list)    # in more or fewer kinds of text, or seen more often
    gone: list[Habit] = field(default_factory=list)       # the person kept undoing these
    tested: int = 0                                       # corrected dictations it was tried on, without having seen them
    before: int = 0                                       # words still wrong in those, with the habits there were
    after: int = 0                                        # and with the new ones
    better: bool = False
    shown: bool = False                                   # the clean-up model gets to see earlier corrections


def study(examples: list[Example], since: int, now: list[Habit], never: set[tuple[str, str]], stopped: Callable[[], bool] = lambda: False) -> Night | None:
    """Learn from everything, and say whether it's an improvement. `since`: the number of examples that `now` had already seen.
    None if there isn't enough yet, or if someone came back to the computer."""
    fresh = [i for i, e in enumerate(examples) if i >= since and e.corrected]
    if len(fresh) < FEWEST:
        return None
    present, before, after = Habits(now), 0, 0
    for r in range(ROUNDS):
        aside = set(fresh[r::ROUNDS])
        trial = learn([e for i, e in enumerate(examples) if i not in aside], now, never, stopped, eager=1)
        if stopped():
            return None
        unseen = [examples[i] for i in sorted(aside)]
        before, after = before + errors(present, unseen), after + errors(Habits(trial), unseen)
    habits = learn(examples, now, never, stopped)
    if stopped():
        return None
    had, have = {(h.said, h.typed): h for h in now}, {(h.said, h.typed) for h in habits}
    old = [h for h in habits if (h.said, h.typed) in had]
    return Night(habits, [h for h in habits if (h.said, h.typed) not in had], [h for h in old if (h.kinds, h.fixed) != (had[h.said, h.typed].kinds, had[h.said, h.typed].fixed)],
                 [h for h in now if (h.said, h.typed) not in have], len(fresh), before, after, after < before)


def try_showing(examples: list[Example], habits: Habits, clean: Callable[[Example, Earlier | None], str | None], stopped: Callable[[], bool] = lambda: False) -> tuple[int, int, int] | None:
    """Would the clean-up model do better if it saw how this person corrected similar dictations? Each of the newest ones is done over, with and without
    the ones before it. (how many, words wrong without, words wrong with), or None if there aren't enough or someone came back."""
    corrected = [e for e in examples if e.corrected and e.raw]
    tried = range(max(FEWEST, len(corrected) - TRIED), len(corrected))
    if len(tried) < FEWEST:
        return None
    without = with_ = 0
    for i in tried:
        e = corrected[i]
        for earlier in (None, Earlier(corrected[:i])):
            out = None if stopped() else clean(e, earlier)
            if out is None:
                return None
            wrong = errors(habits, [Example(e.kind, out, e.wanted, True)])
            without, with_ = (without + wrong, with_) if earlier is None else (without, with_ + wrong)
    return len(tried), without, with_


# --- is this a good moment? -------------------------------------------------------------------------------------

def plugged_in() -> bool:
    """Computers without a battery count as plugged in, and so do those that won't say."""
    try:
        if WINDOWS:
            import ctypes
            status = (ctypes.c_ubyte * 12)()
            ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
            return status[0] != 0
        if MAC:
            return "Battery Power" not in subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=3).stdout
        supplies = {p: (p / "type").read_text().strip() for p in Path("/sys/class/power_supply").glob("*") if (p / "type").exists()}
        mains = [(p / "online").read_text().strip() == "1" for p, kind in supplies.items() if kind in ("Mains", "USB") and (p / "online").exists()]
        batteries = [p for p, kind in supplies.items() if kind == "Battery" and (not (p / "scope").exists() or (p / "scope").read_text().strip() != "Device")]  # not the mouse's
        return any(mains) or not batteries
    except (OSError, subprocess.TimeoutExpired, AttributeError):
        return True


def calm() -> bool:
    """Neither busy nor hot, as far as the system says."""
    try:
        if not WINDOWS and os.getloadavg()[0] > (os.cpu_count() or 4) / 4:
            return False
        if LINUX:
            return all(int(t.read_text()) < HOT_C * 1000 for t in Path("/sys/class/thermal").glob("thermal_zone*/temp"))
    except (OSError, ValueError):
        pass
    return True


def good_moment(last_input: float, last_night: float) -> bool:
    """last_input: when a key was last pressed or a dictation ended (time.monotonic()). last_night: when it last ran (time.time())."""
    return time.monotonic() - last_input > QUIET_S and not 0 <= time.time() - last_night < EVERY_S and plugged_in() and calm()
