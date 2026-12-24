"""The names of common tools, right from the first day: "cube control" -> kubectl, "Github" -> GitHub.

Speech models hear most of them, but few people call a word processor's "engine x" nginx. So these are only put right where somebody works with
computers: in terminals, editors and AI chats. The user's own dictionary always goes first. The list is data/tools-en.txt."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from .learn import common

_BEFORE, _AFTER = r"(?<![\w/\\@~$#=.\-])", r"(?![\w/\\@=])(?![.:\-]\w)"  # paths, addresses, flags and packages are exact already
_COMMAND = re.compile(r"\b(?:install|import|pip3?|npm|pnpm|yarn|npx|uv|uvx|brew|apt|cargo|from|docker|git|sudo|run|exec|add|remove)\s+(?:-\S+\s+)*$", re.I)
REACH = 9  # words to either side


class Rule(NamedTuple):
    word: str
    near: frozenset = frozenset()  # empty: always
    said: tuple = ()  # the words it may be heard as, or all of them joined
    whole: bool = False  # only when it was heard as one word: "read me" may just be "read me"


def _tokens(heard: str) -> str:
    return r"[ \-]?".join(re.escape(t) for t in heard.split())


def _parts(word: str) -> str:
    """GitHub -> git, hub: how it may have been taken apart."""
    return " ".join(re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", word)).lower()


@lru_cache(maxsize=1)
def _rules() -> tuple[re.Pattern, dict[str, list[Rule]]]:
    known: dict[str, list[Rule]] = {}
    shapes: dict[str, None] = {}  # as an ordered set

    def add(heard: str, rule: Rule) -> None:
        key = re.sub(r"[ \-]", "", heard.lower())
        shapes[_tokens(heard)] = None
        words = tuple(re.split(r"[ \-]", heard.lower()))
        letters = tuple(re.sub(r"\b(\w) (?=\w\b)", r"\1", " ".join(words)).split())  # "s q lite" is also "sq lite", but "is t o" isn't "is to"
        for form in dict.fromkeys((words, letters)):
            if form == words or not any(len(w) < 4 and w in common() for w in form if w not in words):
                known.setdefault(key, []).append(rule._replace(said=form))
    for line in (Path(__file__).parent / "data/tools-en.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        sure, _, heard = line.partition(" = ")
        if not heard and " ? " in line:
            word, _, rest = line.partition(" ? ")
            heard, _, near = rest.partition(" / ")
            for h in heard.split(","):
                add(h.strip(), Rule(word, near=frozenset(n.strip() for n in near.split(","))))
            continue
        if re.fullmatch(r"[\w ]+", sure):
            add(sure, Rule(sure, whole=" " not in sure))
        for h in filter(None, [_parts(sure) if re.fullmatch(r"\w+", sure) and " " in _parts(sure) else "", *(h.strip() for h in heard.split(","))]):
            add(h, Rule(sure))
    every = "|".join(sorted(shapes, key=len, reverse=True))
    return re.compile(f"{_BEFORE}({every}){_AFTER}", re.I), known


def fix(said: str, mine=()) -> str:
    """Tool names as they are written. `mine` are the user's own words, which mean what they mean."""
    rx, known = _rules()
    own = {re.sub(r"[ \-]", "", w.lower()) for w in mine}
    out, done = [], 0
    for m in rx.finditer(said):
        heard = m[1]
        key = re.sub(r"[ \-]", "", heard.lower())
        if key in own:
            continue
        around: set[str] | None = None
        for rule in known.get(key, []):
            words = tuple(re.split(r"[ \-]", heard.lower()))
            if len(words) > 1 and (rule.whole or words != rule.said):
                continue
            if rule.near:
                if around is None:
                    around = {w.lower() for w in re.findall(r"[^\W_]+", said[:m.start()])[-REACH:] + re.findall(r"[^\W_]+", said[m.end():])[:REACH]}
                if not rule.near & around:
                    continue
            word = rule.word
            if heard == word or heard.islower() and re.fullmatch(r"\w+", heard) and heard == word.lower():
                break  # right already, or a command or package: those are written small
            if word.islower() and heard == word.capitalize() and re.search(r"(?:^|[.!?:]\s+|\n)$", said[:m.start()]):
                break  # "Pytest is slow."
            if word.lower() == heard.lower() and _COMMAND.search(said[:m.start()]):
                word = word.lower()
            out += [said[done:m.start()], word]
            done = m.end()
            break
    return "".join(out) + said[done:]
