"""`librewispr connect`: plugs LibreWispr into the coding agents on this computer, and `librewispr disconnect` takes it out again.

Most agents load a folder that LibreWispr can call its own. Where a settings file of the user's has to change, only one entry goes in: the rest keeps every
character, the file is backed up first, and disconnecting gives back the same bytes. A file that can't be read is left alone.

The agents get to LibreWispr through a small starter script, so when LibreWispr moves or updates, only that script changes and no settings do."""
from __future__ import annotations

import contextlib
import difflib
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .. import __version__
from ..config import DATA_DIR
from ..system import WINDOWS, command
from .agents import ALL, Agent, Change, Me, template, version_of, which
from .edit import Unreadable, check

FOLDER = DATA_DIR / "connect"
USAGE = """usage: librewispr connect [AGENT...] [--yes] [--dry-run]    plug LibreWispr into your coding agents
       librewispr connect --status                      show what is connected, and repair what an update broke
       librewispr disconnect [AGENT...] [--dry-run]     put everything back as it was

agents: """ + ", ".join(a.key for a in ALL)
GIVES = {"tools": "LibreWispr's tools", "names": "file and function names from the project", "recap": "\"recap\"", "icon": "the mark"}


# --- how agents reach LibreWispr -----------------------------------------------------------------------------------

def me() -> Me:
    if WINDOWS:  # there the installed program never moves
        exe = Path(command()[0])
        return Me(exe.with_name("sotto-cli.exe") if exe.name.lower() in ("librewispr.exe", "sotto.exe") and exe.with_name("sotto-cli.exe").exists() else exe, None)
    return Me(FOLDER / "sotto", FOLDER / "sotto-icon")


def scripts() -> dict[Path, str]:
    if WINDOWS:
        return {}
    exe = command()
    if exe[0] == "/opt/sotto/sotto":  # from the .deb
        exe = ["/usr/bin/sotto"]
    return {me().launcher: template("sotto.sh", SOTTO=shlex.join(exe)), me().icon: template("icon.sh")}


def _write_scripts() -> None:
    for path, text in scripts().items():
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            _write(path, text.encode(), 0o755)


# --- files ----------------------------------------------------------------------------------------------------

def _write(path: Path, data: bytes, mode: int | None = None) -> None:
    """All or nothing. A linked settings file, as people with a dotfiles folder have, stays a link."""
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, new = tempfile.mkstemp(dir=path.parent, prefix=".sotto-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(new, mode)
        os.replace(new, path)
    except BaseException:
        Path(new).unlink(missing_ok=True)
        raise


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except (FileNotFoundError, NotADirectoryError):
        return None


def _sum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Record:
    """What was written where, and what was there before."""

    def __init__(self):
        self.path = FOLDER / "state.json"
        try:
            self.agents: dict[str, dict] = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.agents = {}

    def save(self) -> None:
        _write(self.path, json.dumps(self.agents, indent=1).encode(), 0o600)

    def keep(self, data: bytes) -> str:
        """A copy of a settings file. Those can hold keys, so nobody else may read it."""
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{_sum(data)[:12]}"
        (FOLDER / "backups").mkdir(parents=True, exist_ok=True, mode=0o700)
        _write(FOLDER / "backups" / name, data, 0o600)
        return name


@dataclass
class Step:
    """What happens to one file."""
    change: Change
    old: bytes | None
    new: bytes | None         # None: the file goes
    before: bytes | None = None  # as it is without LibreWispr

    @property
    def needed(self) -> bool:
        return self.old != self.new

    def show(self) -> str:
        """Only what goes in or out. The lines around it can hold keys and are never shown."""
        path, what = _short(self.change.path), self.change.says
        if self.change.text is not None:
            return f"  {'new file' if self.old is None else 'remove' if self.new is None else 'update'}  {path}  ({what})"
        if self.new is None:
            return f"  remove    {path}  (it only held LibreWispr)"
        old, new = (self.old or b"").decode("utf-8", "replace"), self.new.decode("utf-8", "replace")
        out = [f"  {'new file' if self.old is None else 'change  '}  {path}  ({what})"]
        a, b = old.splitlines(), new.splitlines()
        for kind, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if kind == "insert":
                out += [f"      + {line}" for line in b[j1:j2]]
            elif kind == "delete":
                out += [f"      - {line}" if "sotto" in line.lower() else "      - (a line of LibreWispr's)" for line in a[i1:i2]]
            elif kind == "replace":
                x, y = "\n".join(a[i1:i2]), "\n".join(b[j1:j2])
                start = len(os.path.commonprefix([x, y]))
                end = len(os.path.commonprefix([x[start:][::-1], y[start:][::-1]]))
                out += [f"      + {line}" for line in y[start:len(y) - end].splitlines() if line.strip()]
                out += [f"      - {line}" for line in x[start:len(x) - end].splitlines() if "sotto" in line.lower()]
        return "\n".join(out)


def _short(path: Path) -> str:
    return "~/" + path.relative_to(Path.home()).as_posix() if path.is_relative_to(Path.home()) else str(path)


def _decode(data: bytes | None) -> str:
    try:
        return (data or b"").decode("utf-8")
    except UnicodeDecodeError:
        raise Unreadable("it isn't UTF-8 text") from None


def _step(change: Change, record: dict, off: bool = False) -> Step:
    """Work out one file, without writing. `off` takes LibreWispr out."""
    path, seen = change.path, record.get(str(change.path), {})
    old = _read(path)
    if change.text is not None:
        if old is not None and not seen and b"sotto" not in old.lower():
            raise Unreadable("there is a file with that name that isn't LibreWispr's")
        return Step(change, old, None if off else change.text.encode())
    text = _decode(old)
    try:
        was = change.read(text)
        clean = change.take(text)
        check(was, change.read(clean), change.but)
        kept = _read(FOLDER / "backups" / seen["was"]) if seen.get("was") else None
        if seen and old is not None and _sum(old) == seen["wrote"] and (kept is not None or not seen["was"]):
            before = kept  # nobody touched it since: exactly what was there
        else:
            before = old if clean == text else clean.encode() if change.read(clean) or not seen or seen["was"] else None
        if off or not change.put:
            return Step(change, old, before, before)
        put = change.put(clean)
        new = change.read(put)
        check(change.read(clean), new, change.but)
    except RecursionError:
        raise Unreadable("it is nested too deeply") from None
    return Step(change, old, old if new == was else put.encode(), before)  # the same settings in another order are fine


@dataclass
class Plan:
    agent: Agent
    home: Path
    version: tuple[int, ...]
    steps: list[Step] = field(default_factory=list)
    trouble: list[str] = field(default_factory=list)

    @property
    def needed(self) -> list[Step]:
        return [s for s in self.steps if s.needed]


def plan(agent: Agent, record: Record, off: bool = False, version: tuple[int, ...] | None = None) -> Plan:
    known = record.agents.get(agent.key, {})
    home = Path(known["home"]) if known and off else agent.home()
    p = Plan(agent, home, version if version is not None else version_of(agent.program))
    for change in agent.changes(home, me(), p.version or (9999,)):
        try:
            p.steps.append(_step(change, known.get("files", {}), off))
        except Unreadable as e:
            p.trouble.append(f"{_short(change.path)}: {e}. LibreWispr left it alone.")
        except OSError as e:
            p.trouble.append(f"{_short(change.path)}: {e.strerror}. LibreWispr left it alone.")
    return p


def carry_out(p: Plan, record: Record, off: bool = False) -> None:
    known = record.agents.setdefault(p.agent.key, {"home": str(p.home), "files": {}, "folders": []})
    kept = {f["was"] for f in known["files"].values()} - {None}
    known.update(home=str(p.home), version=".".join(map(str, p.version)), sotto=__version__)
    for step in p.needed or []:
        path = step.change.path
        if step.change.text is None and _read(path) != step.old:  # the agent wrote its settings while the question was open
            step = _step(step.change, known["files"], off)
        if step.new is None:
            path.unlink(missing_ok=True)
        else:
            known.setdefault("folders", []).extend([str(f) for f in reversed([path.parent, *path.parent.parents]) if not f.exists()])
            if step.change.text is None and not off and step.change.put:
                old = known["files"].get(str(path))
                was = old["was"] if old and old["wrote"] == _sum(step.old or b"") else record.keep(step.before) if step.before is not None else None
                known["files"][str(path)] = {"wrote": _sum(step.new), "was": was}
            elif not off and step.change.text is not None:
                known["files"][str(path)] = {"wrote": _sum(step.new), "was": None}
            _write(path, step.new)
        if off or step.new is None or not (step.change.put or step.change.text is not None):
            known["files"].pop(str(path), None)
        record.save()  # after every file, so that a crash halfway can still be undone
    for path, seen in list(known["files"].items()):  # left by an older LibreWispr, or for an older agent
        if seen["was"] is None and path not in {str(s.change.path) for s in p.steps} and _sum(_read(Path(path)) or b"") == seen["wrote"]:
            Path(path).unlink()
            del known["files"][path]
    if off:
        for folder in [*(p.home / f for f in p.agent.litter), *reversed(known.get("folders", []))]:  # the ones that weren't there before, as far as they are empty
            with contextlib.suppress(OSError):
                Path(folder).rmdir()
    if off and not p.trouble:
        for name in kept:
            (FOLDER / "backups" / name).unlink(missing_ok=True)
        del record.agents[p.agent.key]
    record.save()


# --- does it work? --------------------------------------------------------------------------------------------

def _run(args: list[str], said: str = "", seconds: float = 20) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(args, input=said, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=seconds)
    except (OSError, subprocess.TimeoutExpired):
        return None


def works() -> list[str]:
    """Start LibreWispr the way agents will. Says what is wrong."""
    wrong, m = [], me()
    hello = _run([str(m.launcher), "mcp"], '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n')
    if not hello or '"name": "sotto"' not in hello.stdout:
        wrong.append(f"{_short(m.launcher)} mcp didn't answer")
    quiet = _run([str(m.launcher), "hook", "test"], "{}")
    if not quiet or quiet.returncode or quiet.stdout or quiet.stderr:
        wrong.append(f"{_short(m.launcher)} hook wasn't quiet")
    if m.icon and ((mark := _run(["sh", str(m.icon)])) is None or mark.returncode):
        wrong.append(f"{_short(m.icon)} didn't run")
    return wrong


def _proof(agent: Agent) -> bool | None:
    """Ask the agent itself. None when it can't say."""
    if not agent.proof:
        return None
    r = _run([which(agent.program) or agent.program, *agent.proof], seconds=40)
    return None if r is None or r.returncode else bool(re.search(rf"^\W*{re.escape(agent.listed)}", re.sub(r"\x1b\[[\d;]*m", "", r.stdout + r.stderr), re.M))


# --- the commands ---------------------------------------------------------------------------------------------

def _plain() -> None:
    """Windows writes to files and pipes in an old alphabet that has no ✓."""
    with contextlib.suppress(AttributeError):
        sys.stdout.reconfigure(errors="replace")


def _name(p: Plan) -> str:
    return f"{p.agent.name} {'.'.join(map(str, p.version))}".strip()


def _pick(names: list[str]) -> tuple[list[Agent], list[str]]:
    known = {a.key: a for a in ALL} | {a.program: a for a in ALL}
    return [known[n] for n in names if n in known], [n for n in names if n not in known]


def _yes(question: str) -> bool:
    try:
        with contextlib.ExitStack() as stack:  # `curl … | sh` keeps standard input for the script
            source = sys.stdin if sys.stdin and sys.stdin.isatty() else stack.enter_context(open("con" if WINDOWS else "/dev/tty"))
            print(question, end=" ", flush=True)
            return source.readline().strip().lower() in ("", "y", "yes")
    except OSError:
        print(f"{question}\nThere's nobody to ask here. Run it again with --yes to go ahead.")
        return False


def connect(args: list[str]) -> int:
    _plain()
    flags = {a for a in args if a.startswith("-")}
    agents, unknown = _pick([a for a in args if not a.startswith("-")])
    if unknown or flags - {"--yes", "-y", "--dry-run", "--status"}:
        print(USAGE, file=sys.stderr)
        return 2
    if "--status" in flags:
        return status(agents)
    here = [a for a in agents or ALL if which(a.program)]
    for a in agents:
        if a not in here:
            print(f"{a.name} isn't installed here: there is no \"{a.program}\" command.")
    if not here:
        print("No coding agents found. LibreWispr knows " + ", ".join(a.name for a in ALL) + ".")
        return 1
    record, plans = Record(), []
    for a in here:
        version = version_of(a.program)
        if version and version < a.oldest:
            print(f"{a.name} {'.'.join(map(str, version))} is too old: LibreWispr needs {'.'.join(map(str, a.oldest))} or later. Update it, then run this again.")
            continue
        plans.append(plan(a, record, version=version))
    todo = [p for p in plans if p.needed]
    for p in plans:
        print(f"\n{_name(p)}" + ("" if p.needed else ": connected already, nothing to do" if not p.trouble else ""))
        for s in p.needed:
            print(s.show())
        for t in p.trouble:
            print(f"  ! {t}")
    if not todo:
        return int(any(p.trouble for p in plans) or not plans)
    if "--dry-run" in flags:
        print("\nNothing was changed.")
        return 0
    if not flags & {"--yes", "-y"} and not _yes(f"\nChange {sum(len(p.needed) for p in todo)} files? `librewispr disconnect` puts everything back. [Y/n]"):
        print("Nothing was changed.")
        return 1
    _write_scripts()
    wrong = works()
    if wrong:
        print("LibreWispr can't be started for agents, so nothing was changed: " + "; ".join(wrong) + ".")
        return 1
    print()
    failed = False
    for p in todo:
        try:
            carry_out(p, record)
        except (OSError, Unreadable) as e:
            failed = True
            print(f"✗ {p.agent.name}: {e}. What was already written can be undone with: librewispr disconnect {p.agent.key}")
            continue
        seen = _proof(p.agent)
        failed |= seen is False or bool(p.trouble)
        gives = [GIVES[g] for g in p.agent.gives if not (g == "icon" and WINDOWS and p.agent.look_needs_a_shell)]
        print(f"{'✗' if seen is False else '✓'} {p.agent.name}: {', '.join(gives)}" + (". It doesn't list LibreWispr, though. Try: librewispr connect --status" if seen is False else ""))
        if "icon" in p.agent.gives and not (WINDOWS and p.agent.look_needs_a_shell):
            print(f"  The mark is {p.agent.look}.")
        for more in (p.agent.after, p.agent.hint(p.home)):
            if more:
                print(f"  {more}")
    print("\nHold your dictation key in any of them and talk. The mark shows when LibreWispr is ready, listening or tidying up.")
    return int(failed)


def disconnect(args: list[str]) -> int:
    _plain()
    flags = {a for a in args if a.startswith("-")}
    agents, unknown = _pick([a for a in args if not a.startswith("-")])
    if unknown or flags - {"--yes", "-y", "--dry-run"}:
        print(USAGE, file=sys.stderr)
        return 2
    record, failed = Record(), False
    for a in agents or [a for a in ALL if a.key in record.agents]:
        known = record.agents.get(a.key, {})
        p = plan(a, record, off=True, version=tuple(int(n) for n in known.get("version", "").split(".") if n))
        if not known and not p.needed:
            print(f"{a.name} isn't connected.")
            continue
        for s in p.needed if "--dry-run" in flags else []:
            print(s.show())
        for t in p.trouble:
            print(f"  ! {t}")
        if "--dry-run" in flags:
            continue
        carry_out(p, record, off=True)
        failed |= bool(p.trouble)
        print(f"{a.name}: " + ("some of it is still there, see above" if p.trouble else "put back as it was"))
    if not agents and not record.agents and "--dry-run" not in flags:
        for path in (*scripts(), record.path):
            path.unlink(missing_ok=True)
        for folder in (FOLDER / "backups", FOLDER):
            with contextlib.suppress(OSError):
                folder.rmdir()
    return int(failed)


def status(agents: list[Agent]) -> int:
    record, bad = Record(), False
    if record.agents:
        _write_scripts()
        for w in works():
            print(f"! {w}")
            bad = True
    for a in agents or ALL:
        if not which(a.program):
            if a.key in record.agents:
                print(f"{a.name}: connected, but it isn't installed any more. To clean up: librewispr disconnect {a.key}")
            continue
        if a.key not in record.agents:
            print(f"{a.name}: not connected. To connect: librewispr connect {a.key}")
            continue
        p = plan(a, record)
        broken = p.needed
        if broken:  # agreed to before, so no need to ask again
            carry_out(p, record)
        seen = _proof(a)
        bad |= seen is False or bool(p.trouble)
        print(f"{_name(p)}: connected" + (f", repaired {', '.join(_short(s.change.path) for s in broken)}" if broken else "") + (", but it doesn't list LibreWispr" if seen is False else ""))
        for t in p.trouble:
            print(f"  ! {t}")
    return int(bad)


def refresh() -> None:
    """Called when the app starts: a new version of LibreWispr brings its own files up to date. It never touches the user's settings by itself."""
    record = Record()
    if not record.agents:
        return
    _write_scripts()
    for a in ALL:
        known = record.agents.get(a.key)
        if not known or known.get("sotto") == __version__:
            continue
        p = plan(a, record, version=tuple(int(n) for n in known.get("version", "").split(".") if n))
        p.steps = [s for s in p.steps if s.change.text is not None and str(s.change.path) in known["files"]]
        carry_out(p, record)
