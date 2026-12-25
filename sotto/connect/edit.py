"""Changing someone else's settings file without disturbing it: one entry goes in or comes out, and every other character stays as it was.

JSON may have comments and trailing commas, which several agents allow. Whatever this doesn't understand raises Unreadable, and the file is left alone."""
from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field


class Unreadable(Exception):
    """The file isn't valid, or is written in a way that can't be changed safely. Says where, never what is in it."""


# --- JSON -----------------------------------------------------------------------------------------------------

@dataclass
class Node:
    start: int
    end: int = 0
    value: object = None
    keys: dict[str, tuple[int, "Node"]] = field(default_factory=dict)  # of an object: name -> (where the name starts, its value)
    items: list["Node"] = field(default_factory=list)                 # of a list


_SPACE = re.compile(r"(?:[\s\ufeff]+|//[^\n]*|/\*.*?\*/)*", re.S)
_WORD = re.compile(r"-?\d[\d.eE+-]*|true|false|null")
_STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"')


def _bad(text: str, at: int) -> Unreadable:
    return Unreadable(f"line {text.count(chr(10), 0, at) + 1} isn't valid JSON")


def _skip(text: str, at: int) -> int:
    return _SPACE.match(text, at).end()


def _node(text: str, at: int) -> Node:
    c, node = text[at:at + 1], Node(at)
    if c == '"':
        if not (m := _STRING.match(text, at)):
            raise _bad(text, at)
        node.end = m.end()
        try:
            node.value = json.loads(m[0], strict=False)
        except ValueError:
            raise _bad(text, at) from None
    elif c in ("{", "["):
        close, node.value = "}" if c == "{" else "]", {} if c == "{" else []
        at = _skip(text, at + 1)
        while text[at:at + 1] != close:
            if c == "{":
                name = _node(text, at)
                colon = _skip(text, name.end)
                if not isinstance(name.value, str) or text[colon:colon + 1] != ":" or name.value in node.keys:
                    raise _bad(text, at)
                child = _node(text, _skip(text, colon + 1))
                node.keys[name.value] = (at, child)
                node.value[name.value] = child.value
            else:
                child = _node(text, at)
                node.items.append(child)
                node.value.append(child.value)
            at = _skip(text, child.end)
            if text[at:at + 1] == ",":
                at = _skip(text, at + 1)
            elif text[at:at + 1] != close:
                raise _bad(text, at)
        node.end = at + 1
    elif m := _WORD.match(text, at):
        node.end = m.end()
        try:
            node.value = json.loads(m[0])
        except ValueError:
            raise _bad(text, at) from None
    else:
        raise _bad(text, at)
    return node


def parse(text: str) -> Node:
    """An empty file counts as an empty object."""
    at = _skip(text, 0)
    if at == len(text):
        return Node(at, at, {})
    try:
        root = _node(text, at)
    except RecursionError:
        raise Unreadable("it is nested too deeply") from None
    if _skip(text, root.end) != len(text):
        raise _bad(text, _skip(text, root.end))
    if not isinstance(root.value, dict):
        raise Unreadable("it doesn't hold an object")
    return root


def _find(root: Node, path: tuple[str, ...]) -> Node | None:
    for name in path:
        if name not in root.keys:
            return None
        root = root.keys[name][1]
    return root


def _indents(text: str, node: Node) -> tuple[str, str]:
    """The indentation of a node's own line, and one step of it in this file."""
    line = text[text.rfind("\n", 0, node.start) + 1:node.start]
    step = re.search(r"\n([ \t]+)\S", text)
    return re.match(r"[ \t]*", line)[0], step[1] if step else "  "


def written(value: object, step: str, deep: int = 0) -> str:
    """JSON the way people write it: what fits on a line stays on one."""
    flat = json.dumps(value, ensure_ascii=False)
    if len(flat) + deep * len(step) <= 150 and (deep or len(flat) < 60) or not isinstance(value, (dict, list)) or not value:
        return flat
    pad, end = "\n" + step * (deep + 1), "\n" + step * deep
    if isinstance(value, dict):
        return "{" + ",".join(f"{pad}{json.dumps(k, ensure_ascii=False)}: {written(v, step, deep + 1)}" for k, v in value.items()) + end + "}"
    return "[" + ",".join(pad + written(v, step, deep + 1) for v in value) + end + "]"


def _insert(text: str, node: Node, name: str | None, value: object) -> str:
    """Put a first member into an object, or a last item into a list: Codex knows the hooks that the user trusts by their place in it."""
    nl = "\r\n" if "\r\n" in text else "\n"
    here, step = _indents(text, node)
    if step.startswith("\t"):
        step = "\t"
    body = written(value, step, 1).replace("\n" + step, "\n").replace("\n", nl + here + step)
    entry = (f"{json.dumps(name)}: " if name is not None else "") + body
    at = node.start + 1
    if not (node.keys or node.items):
        if text[at:node.end - 1].strip():  # only remarks in there
            return text[:at] + f"{nl}{here}{step}{entry}" + text[at:]
        return text[:at] + f"{nl}{here}{step}{entry}{nl}{here}" + text[node.end - 1:]
    remark = re.compile(r"[ \t]*(?://[^\r\n]*|/\*(?:(?!\*/)[^\n])*\*/[ \t]*(?=\r?\n))?")
    if node.items:
        last = node.items[-1].end
        comma = _skip(text, last)
        after = text[comma:comma + 1] == ","  # some people end lists with one
        if not after:
            text, comma = text[:last] + "," + text[last:], last
        if "\n" not in text[node.start:node.items[0].start]:
            return text[:comma + 1] + f" {json.dumps(value, ensure_ascii=False)}" + "," * after + text[comma + 1:]
        end = remark.match(text, comma + 1).end()
        return text[:end] + f"{nl}{here}{step}{entry}" + "," * after + text[end:]
    rest = remark.match(text, at)
    if text[rest.end():rest.end() + 2].lstrip("\r")[:1] == "\n":  # one entry on each line; a remark after the bracket stays with it
        return text[:rest.end()].rstrip("\r") + f"{nl}{here}{step}{entry}," + text[rest.end():]
    flat = (f"{json.dumps(name)}: " if name is not None else "") + json.dumps(value, ensure_ascii=False)
    return text[:at] + f"{flat}, " + text[at:]


def _sure(text: str, path: tuple[str, ...], right) -> str:
    """Read it once more before anybody writes it: what went in has to be in its place, and what came out has to be gone."""
    if not right(get(text, path)):
        raise Unreadable("it is written in a way that LibreWispr can't change safely")
    return text


def put(text: str, path: tuple[str, ...], value: object) -> str:
    """Set one member that isn't there yet, making the objects around it when they are missing."""
    whole = json.loads(json.dumps(value))
    if not text.strip("\ufeff \t\r\n"):
        for name in reversed(path):
            value = {name: value}
        return written(value, "  ") + "\n"
    root = parse(text)
    for depth in range(len(path) - 1, -1, -1):
        if (parent := _find(root, path[:depth])) is not None:
            if not isinstance(parent.value, dict):
                raise Unreadable(f"\"{'.'.join(path[:depth])}\" isn't an object")
            for name in reversed(path[depth + 1:]):
                value = {name: value}
            return _sure(_insert(text, parent, path[depth], value), path, lambda there: there == whole)
    raise AssertionError


def add(text: str, path: tuple[str, ...], item: object) -> str:
    """Put an item into a list, making the list when it is missing."""
    found = _find(parse(text), path) if text.strip() else None
    if found is None:
        return put(text, path, [item])
    if not isinstance(found.value, list):
        raise Unreadable(f"\"{'.'.join(path)}\" isn't a list")
    return _sure(_insert(text, found, None, item), path, lambda there: there == [*found.value, json.loads(json.dumps(item))])


_TOKEN = re.compile(r'"(?:[^"\\\n]|\\.)*"|//[^\n]*|/\*.*?\*/', re.S)


def _close(before: str, gap: str, after: str) -> str:
    """Both sides without what was between them. A // remark goes on until the end of its line, so there the line break stays."""
    last = next(iter([m for m in _TOKEN.finditer(before)][-1:]), None)
    if last and last[0].startswith("//") and last.end() == len(before) and not re.match(r"[ \t]*\r?\n", after):
        return before + ("\r\n" if "\r\n" in gap else "\n") + after
    return before + after


def _cut(text: str, parent: Node, start: int, end: int) -> str:
    """Take out one entry with its comma and the line it was on."""
    before = len(text[:start].rstrip(" \t\r\n"))
    comma = _skip(text, end)
    if text[comma:comma + 1] == ",":
        if "\n" in text[before:start]:
            return _close(text[:before], text[before:start], text[comma + 1:])
        return text[:start if text[comma + 1:comma + 2] == " " else before] + text[comma + 1:].removeprefix(" ")  # on the same line as its neighbours
    others = [n.end for n in (*(n for _, n in parent.keys.values()), *parent.items) if n.end <= start]
    if others:  # the last one: the comma before it goes too
        comma = _skip(text, max(others))
        return _close(text[:comma] + text[comma + 1:max(before, comma + 1)], text[before:start], text[end:])
    return _close(text[:before], text[before:start], text[end:].lstrip(" \t\r\n") if before == parent.start + 1 else text[end:])


def remove(text: str, path: tuple[str, ...], ours=lambda value: True) -> str:
    """Take out a member, or the items of a list, for which `ours` holds. Objects and lists left empty by that go as well."""
    while text.strip():
        parent, found = _find(root := parse(text), path[:-1]), _find(root, path)
        if found is None:
            return text
        if isinstance(found.value, list):
            i = next((i for i in found.items if ours(i.value)), None)
            if i is None:
                return text
            if len(found.items) > 1:
                text = _cut(text, found, i.start, i.end)
                continue
        elif not ours(found.value):
            return text
        while len(path) > 1 and len(parent.keys) == 1:  # it was the only one in there
            path = path[:-1]
            parent = _find(root, path[:-1])
        start, node = parent.keys[path[-1]]
        return _sure(_cut(text, parent, start, node.end), path, lambda there: there is None)
    return text


def replace(text: str, path: tuple[str, ...], value: str) -> str:
    node = _find(parse(text), path)
    return text[:node.start] + json.dumps(value, ensure_ascii=False) + text[node.end:]


def get(text: str, path: tuple[str, ...]) -> object:
    found = _find(parse(text), path)
    return found.value if found else None


# --- TOML -----------------------------------------------------------------------------------------------------

_HEADER = re.compile(r"""\s*\[\[?((?:"(?:[^"\\\n]|\\.)*"|'[^'\n]*'|[^\[\]"'\n])+)\]\]?\s*(?:#.*)?$""")


def toml(text: str) -> dict:
    try:
        return tomllib.loads(text.removeprefix("\ufeff").replace("\r\n", "\n"))
    except tomllib.TOMLDecodeError as e:
        where = re.search(r"at line (\d+)", str(e))
        raise Unreadable(f"line {where[1]} isn't valid TOML" if where else "it isn't valid TOML") from None


def _parts(name: str) -> tuple[str, ...]:
    return tuple(m[1] if m[1] is not None else m[2] if m[2] is not None else m[3] for m in re.finditer(r'"([^"]*)"|\'([^\']*)\'|([\w-]+)', name))


def tables(text: str) -> list[tuple[tuple[str, ...], int, int]]:
    """Every table: its name, and the span from its header to the next one. The first is what comes before any header."""
    out, at, start, name, inside, deep = [], 0, 0, (), "", 0
    for line in text.splitlines(keepends=True):
        if not inside and deep <= 0 and (m := _HEADER.match(line)):
            out.append((name, start, at))
            name, start = _parts(m[1]), at
        else:  # keep track of long strings and lists, which can hold lines that look like headers
            rest = line
            while rest:
                if inside:
                    if (end := rest.find(inside)) < 0:
                        break
                    rest, inside = rest[end + 3:], ""
                    continue
                m = re.search(r'"""|\'\'\'|"(?:[^"\\\n]|\\.)*"|\'[^\'\n]*\'|#|[\[\]{}]', rest)
                if not m or m[0] == "#":
                    break
                if m[0] in ('"""', "'''"):
                    inside = m[0]
                else:
                    deep += m[0] in ("[", "{")
                    deep -= m[0] in ("]", "}")
                rest = rest[m.end():]
        at += len(line)
    out.append((name, start, at))
    return out


def append(text: str, block: str) -> str:
    """Tables go at the end, after an empty line."""
    nl = "\r\n" if "\r\n" in text else "\n"
    gap = "" if not text.strip() else nl if text.endswith("\n") else nl * 2
    return text + gap + block.strip("\n").replace("\n", nl) + nl


def drop(text: str, ours) -> str:
    """Take out the tables for which ours(name, text) holds, and the empty line that `append` put before them."""
    out = ""
    for name, start, end in tables(text):
        part = text[start:end]
        if not name or not ours(name, part):
            out += part
            continue
        out = re.sub(r"(?<=\n)\r?\n\Z", "", out)
        after = re.search(r"(?:^[ \t]*(?:#[^\n]*)?\r?\n)*\Z", part, re.M)[0]  # empty lines and remarks after ours belong to the next table
        if end < len(text) or "#" in after:
            out += after
    return out


# --- a last look before writing --------------------------------------------------------------------------------

def _leaves(value: object, path: tuple = ()) -> list[tuple[tuple, str]]:
    if isinstance(value, dict):
        if any(isinstance(v, str) and "sotto" in v.lower() for v in value.values()):  # an entry that runs LibreWispr is ours as a whole
            return []
        return [leaf for k, v in value.items() for leaf in _leaves(v, (*path, k))]
    if isinstance(value, list):
        return [leaf for v in value for leaf in _leaves(v, (*path, "[]"))]
    return [(path, repr(value))]


def check(old: object, new: object, but: tuple[str, ...] = ()) -> None:
    """Everything that isn't about LibreWispr has to be in both. `but` names a part that is meant to change."""
    def others(data):
        return sorted(leaf for leaf in _leaves(data) if "sotto" not in str(leaf).lower() and not (but and leaf[0][:len(but)] == but))
    if others(old) != others(new):
        raise Unreadable("it is written in a way that LibreWispr can't change safely")
