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


def _whole_folder(command: str) -> bool:
    """grep -r on all of the current folder also prints what is in hidden files, such as .env and .git/config. rg leaves those out by itself."""
    words = re.sub(r" -[ABC] ?\d{1,3}(?= |$)", "", command).split(" ")
    files = [w for w in words[1:] if w[0] != "-"][1:]  # the first one is what to look for
    return words[0] == "grep" and any(w[0] == "-" and "r" in w for w in words) and (not files or "." in files)


def harmless(does: str, words: str) -> bool:
    """May a clear spoken yes allow this?"""
    if does != "run" or _PRIVATE.search(words):
        return False
    return all(_HARMLESS.fullmatch(part) and not _whole_folder(part) for part in re.split(r" && | \| ", re.sub(r" 2>&1(?= |$)", "", words)))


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

# Measured: in nearly every monospace font 13 pixels high a character is 7.8 wide, and the card has 384 for them. Cards.qml changes with these.
ACROSS, LINES = 49, 9


def visible(words: str) -> str:
    """Written out in full: characters that can't be seen, or that turn the text around, get their number. So does the sign that rows() uses."""
    return "".join(c if c == "\n" or c.isprintable() and c != RETURN else f"\\u{ord(c):04x}" for c in words)


RETURN = "\u21b5"


def _wide(words: str) -> int:
    return sum(1 if ord(c) < 0x300 else 2 for c in words)


def _broken(word: str, room: int) -> list[str]:
    """A word that is too long for a line, in pieces that fit."""
    out, begin, wide = [], 0, 0
    for i, c in enumerate(word):
        wide += _wide(c)
        if wide > room:
            out.append(word[begin:i])
            begin, wide = i, _wide(c)
    return [*out, word[begin:]]


def rows(shown: str) -> list[str]:
    """The lines as the card shows them, wrapped only at spaces: left to itself, Qt also breaks "--force" after the dashes. A word that's too long for a line
    begins on its own and is broken. A line break in a command starts another command, so where it could be taken for a wrapped line, it gets a sign."""
    out: list[str] = []
    lines = shown.split("\n")
    room = ACROSS - (len(lines) > 1)  # for the sign
    for i, line in enumerate(lines):
        row = None
        for word in line.split(" "):
            if row is not None and _wide(row) + 1 + _wide(word) > room:
                out.append(row)
                row = None
            row = word if row is None else f"{row} {word}"
            *full, row = _broken(row, room)
            out += full
        after = lines[i + 1].split(" ")[0] if i + 1 < len(lines) else ""
        out.append(row + RETURN if i + 1 < len(lines) and _wide(row) + 1 + _wide(after) > room else row)
    return out


def fits(shown: str) -> bool:
    """Can the card show all of it? What can't be seen can't be allowed there."""
    return _wide(shown) <= (ACROSS + 1) * LINES and len(rows(shown)) <= LINES  # the first is quick, also for a very long one: with the space or line break after it, no line holds more
