"""The names of common tools, right from the first day: "cube control" -> kubectl, "Github" -> GitHub.

Speech models hear most of them, but not all, and seldom with the right capitals. So the ones that can't be anything else are put right where
somebody works with computers: in terminals, editors and AI chats. The user's own dictionary always goes first. The list, and the rules for it,
are in data/tools-en.txt."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

_BEFORE, _AFTER = r"(?<![\w/\\@~$#=.\-])", r"(?![\w/\\@=])(?![.:\-]\w)"  # paths, addresses, flags and packages are exact already
_COMMAND = re.compile(r"\b(?:install|import|pip3?|npm|pnpm|yarn|npx|uv|uvx|brew|apt|cargo|from|docker|git|sudo|run|exec|add|remove)\s+(?:-\S+\s+)*$", re.I)

# After these only the name of a package can come, and that is small and in one piece: "npm install es lint" -> eslint. "Install Tail scale on the server" isn't one of them.
_PACKAGE = re.compile(r"(?:\b(?:(?:npm|pnpm|yarn|bun|uv|pip3?|pipx|brew|apt|apt-get|dnf|snap|cargo|gem|docker)\s+(?:(?:install|uninstall|add|remove|run|exec|pull|start|stop|restart|i)\s+)?|npx\s+|bunx\s+|uvx\s+)|(?:^|\n)\s*(?:import|from)\s+)(?:-\S+\s+)*$", re.I)


class Rule(NamedTuple):
    word: str
    said: tuple           # the words it is heard as
    after: frozenset = frozenset()   # one of these has to come right after it,
    before: frozenset = frozenset()  # or one of these right before


def _words(t: str) -> tuple:
    return tuple(re.split(r"[ \-]+", t.strip().lower()))


@lru_cache(maxsize=1)
def _rules() -> tuple[re.Pattern, dict[tuple, list[Rule]]]:
    known: dict[tuple, list[Rule]] = {}
    for line in (Path(__file__).parent / "data/tools-en.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        word, _, heard = line.removeprefix("-").partition(" = ")
        heard, _, after = heard.partition(" / ")
        heard, _, before = heard.partition(" \\ ")
        sides = [frozenset(w.strip() for w in side.split(",") if w.strip()) for side in (after, before)]
        for h in filter(None, (h.strip() for h in heard.split(","))):
            known.setdefault(_words(h), []).append(Rule(word, _words(h), *sides))
        if re.fullmatch(r"\w+", word) and not line.startswith("-"):
            known.setdefault((word.lower(),), []).append(Rule(word, (word.lower(),)))
    every = "|".join(r"[ \-]".join(map(re.escape, said)) for said in sorted(known, key=lambda s: -sum(map(len, s))))
    return re.compile(f"{_BEFORE}({every}){_AFTER}", re.I), known


def fix(said: str, mine=()) -> str:
    """Tool names as they are written. `mine` are the user's own words, which mean what they mean."""
    rx, known = _rules()
    own = {_words(w) for w in mine}
    out, done = [], 0
    for m in rx.finditer(said):
        heard = m[1]
        words = _words(heard)
        if words in own:
            continue
        for rule in known.get(words, []):
            if rule.after or rule.before:
                after, before = re.match(r"[ \-]([a-z]+)", said[m.end():], re.I), re.search(r"([a-z]+) $", said[:m.start()], re.I)
                if not (after and after[1].lower() in rule.after or before and before[1].lower() in rule.before):
                    continue
            word = rule.word
            if heard == word or heard.islower() and heard == word.lower():
                break  # right already, or a command or package: those are written small
            if word.islower() and heard == word.capitalize() and re.search(r"(?:^|[.!?:]\s+|\n)$", said[:m.start()]):
                break  # "Pytest is slow."
            if _PACKAGE.search(said[:m.start()]):
                word = re.sub(r" |\.(?=js$)", "", word.lower())
                if heard == word:
                    break
            elif word.lower() == heard.lower() and _COMMAND.search(said[:m.start()]):
                word = word.lower()
            out += [said[done:m.start()], word]
            done = m.end()
            break
    return "".join(out) + said[done:]
