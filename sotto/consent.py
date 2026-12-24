"""When is a spoken word enough to let an agent do something?

Any list of dangerous commands has holes, so this is a short list of harmless ones instead: reading files of the project, tests and builds, written plainly. Whatever isn't
on it needs a key press on a card that shows all of it. That includes everything that deletes, publishes, pushes, spends or can't be undone, and everything unclear."""
from __future__ import annotations

import re

# Inside this folder, nothing hidden, no quotes or variables. A _PATH can't be a mere word, for tools that would take a word as something else to do.
_FILE = r"(?:\.|(?:\./)?\w[\w.,+@%-]*(?:/\w[\w.,+@%-]*)*/?)"
_PATH = rf"(?=\S*(?:/|\.\w*[a-z])){_FILE}"
_SCRIPT = r"(?:(?:npm|pnpm|yarn|bun) run|pnpm|yarn)"  # runs one of the project's own scripts, with whatever comes after it
_TARGETS = r"(?:test|build|check|lint)"
_PRIVATE = re.compile(r"secret|credential|passw|token|private|\.pem|\.key|id_rsa|id_ed", re.I)

# Each line is a whole command. Before adding to one, ask what a word or an option after it could start: for make it's another target, for npm it goes to a script.
_HARMLESS = re.compile("|".join((
    rf"ls(?: (?:-[lahtrR1sSdF]+|{_FILE}))*", rf"cd {_FILE}", "pwd", rf"cat(?: (?:-n|{_FILE}))+", rf"(?:head|tail)(?: (?:-\d{{1,4}}|-n ?\d{{1,5}}|{_FILE}))*", rf"wc(?: (?:-[lwcm]+|{_FILE}))*",
    rf"(?:grep|rg)(?: (?:-[rnilwcvhoEF]+|-[ABC] ?\d{{1,3}}|{_FILE}))+", rf"du(?: (?:-[sh]+|{_FILE}))*", rf"stat(?: {_FILE})+",
    rf"git status(?: (?:-s|-b|-sb|--short|{_FILE}))*", rf"git diff(?: (?:-p|-w|-b|--stat|--cached|--staged|--name-only|--name-status|{_FILE}))*",
    rf"git log(?: (?:-p|-\d{{1,3}}|-n ?\d{{1,3}}|--oneline|--stat|{_FILE}))*", rf"git show(?: (?:-p|-s|-w|--stat|--name-only|{_FILE}))*", rf"git (?:blame|ls-files)(?: (?:-w|{_FILE}))*",
    rf"(?:(?:npm|bun) test|{_SCRIPT} test(?::(?:unit|integration|e2e|ci|coverage|watch))?)(?: --)?(?: {_PATH})*", rf"{_SCRIPT} (?:build|lint|check|typecheck)",
    rf"make(?: {_TARGETS})+", r"cargo (?:build|check|clippy)(?: (?:--release|-q|-v+))*", r"cargo test(?: (?:--release|-q|-v+|\w+(?:::\w+)*))*",
    rf"go (?:test|build|vet)(?: (?:-v|-race|-short|-run \w+|\.|\./\.\.\.|(?=\./){_FILE}(?:/\.\.\.)?))*", r"tsc(?: --noEmit)?",
    rf"(?:(?:uv|poetry) run |python3? -m )?(?:pytest(?: (?:-[vqxs]+|--lf|-k \w+|{_FILE}(?:::\w+)*))*|(?:mypy|ruff check)(?: {_FILE})*)",
)), re.A)


def harmless(does: str, words: str) -> bool:
    """May a clear spoken yes allow this?"""
    if does != "run" or _PRIVATE.search(words):
        return False
    return all(_HARMLESS.fullmatch(part) for part in re.split(r" && | \| ", re.sub(r" 2>&1(?= |$)", "", words)))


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
