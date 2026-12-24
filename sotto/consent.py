"""When is a spoken word enough to let an agent do something?

Any list of dangerous commands has holes, so this is a short list of harmless ones instead: reading files of the project, tests and builds, written plainly. Whatever isn't
on it needs a key press on a card that shows all of it. That includes everything that deletes, publishes, pushes, spends or can't be undone, and everything unclear."""
from __future__ import annotations

import re

_FILE = re.compile(r"(?:\./)?\w[\w.,+@%-]*(?:(?:/|::?)\w[\w.,+@%-]*)*/?|\.|\./\.\.\.", re.A)  # inside this folder, nothing hidden, no quotes or variables
_PRIVATE = re.compile(r"secret|credential|passw|token|private|\.pem|\.key|id_rsa|id_ed", re.I)
_HARMLESS = [(re.compile(rf"(?:{what})(?= |$)"), re.compile(options)) for what, options in (
    (r"ls|cat|head|tail|wc|grep|rg|pwd|du|stat|cd|git (?:status|diff|log|show|blame|ls-files)", r"-\w+|--(?:stat|oneline|cached|staged|name-only|name-status|short)"),
    (r"(?:npm|pnpm|yarn|bun) (?:run )?(?:test(?::\w+)?|build|lint|check|typecheck)|cargo (?:test|build|check|clippy)|go (?:test|build|vet)|make (?:test|build|check|lint)|tsc"
     r"|(?:uv run |poetry run |python3? -m )?(?:pytest|mypy|ruff check)", r"-v+|-q|-x|-s|-k|--|--lf|--release|--noEmit"))]


def harmless(does: str, words: str) -> bool:
    """May a clear spoken yes allow this?"""
    if does != "run" or _PRIVATE.search(words):
        return False
    return all(_plain(part) for part in re.split(r" && | \| ", re.sub(r" 2>&1(?= |$)", "", words)))


def _plain(command: str) -> bool:
    for start, option in _HARMLESS:
        if m := start.match(command):
            return all(_FILE.fullmatch(w) or option.fullmatch(w) for w in command[m.end():].split(" ") if w)
    return False


_YES = {"yes", "yes please", "yes go ahead", "yes do it", "yes do that", "yes you can", "yes you may", "yes allow it", "yes that's fine"}
_NO = {"no", "nope", "don't", "stop", "never"}
_VAGUE = {"yes", "yeah", "yep", "yup", "ok", "okay", "sure", "fine", "alright", "right", "go", "do", "mhm", "uh", "um", "hm", "well", "maybe"}


def verdict(said: str) -> bool | None:
    """True for a clear yes, False for a no or for other instructions. None for what could be either: then nothing happens."""
    words = re.findall(r"[\w']+", said.lower().replace("’", "'"))
    if " ".join(words) in _YES:
        return True
    if words and words[0] in _NO:
        return False
    if len(words) < 3 or words[0] in _VAGUE and not {"but", "only", "if", "except", "instead", "first", "not", "don't"} & set(words):
        return None
    return False


def reason(said: str) -> str:
    """What the agent is told with a no."""
    return "The user said no." if len(said.split()) < 2 else f"The user didn't allow it, and said: {said}"


# --- showing exactly what is asked for -----------------------------------------------------------------------

ACROSS, LINES = 54, 9  # characters that surely fit on a line of the card, and lines on a card


def visible(words: str) -> str:
    """Written out in full: characters that can't be seen, or that turn the text around, get their number."""
    return "".join(c if c == "\n" or c.isprintable() else f"\\u{ord(c):04x}" for c in words)


def fits(shown: str) -> bool:
    """Can the card show all of it? What can't be seen can't be allowed there."""
    return sum(max(1, -(-sum(1 if ord(c) < 0x300 else 2 for c in line) // ACROSS)) for line in shown.split("\n")) <= LINES
