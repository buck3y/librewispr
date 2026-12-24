"""Builds the clean-up engine for this computer and puts the 30 cases of evals/cleanup.py to it. Run it from the repository's root:

    [SMALL=1] uv run python android/tools/writer.py [--threads 4] [--processor armv8.2_2] [-v]

Phones have Arm processors, which the emulator can't show: the workflow runs this on an Arm computer. --processor picks the
library for an older one, and SMALL=1 is how it runs on phones with 6 GB of memory. It needs cmake, ninja and a C++ compiler, and downloads llama.cpp's source and the model (0.5 GB) once,
to android/build/writer.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent))
from sotto import text  # noqa: E402

WORK = HERE / "build/writer"


def fetch(url: str, sha256: str) -> Path:
    to = WORK / url.rsplit("/", 1)[1]
    if not to.exists():
        print("fetching", url, flush=True)
        urllib.request.urlretrieve(url, to.with_suffix(".part"))
        to.with_suffix(".part").rename(to)
    with open(to, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha256:
            raise SystemExit(f"{to} isn't what it should be")
    return to


def answers() -> list[list[str]]:
    def plain(cell: str) -> str:
        return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "r": "\r", "0": "\0"}.get(m[1], m[1]), cell)
    lines = (HERE / "core/src/sharedTest/resources/sotto/parity.tsv").read_text(encoding="utf-8").split("\n")
    return [[plain(c) for c in line.split("\t")] for line in lines]


def engine() -> Path:
    tag = re.search(r'llama = "(.+?)"', (HERE / "gradle/libs.versions.toml").read_text())[1]
    sha = re.search(r'llama\.cpp-.+?tar\.gz">\s*<sha256 value="(\w+)"', (HERE / "gradle/verification-metadata.xml").read_text())[1]
    packed, source, out = fetch(f"https://github.com/ggml-org/llama.cpp/archive/refs/tags/{tag}.tar.gz", sha), WORK / f"llama.cpp-{tag}", WORK / "build"
    if not source.exists():
        with tarfile.open(packed) as t:
            t.extractall(WORK, filter="data")
        # Not every compiler knows the newest processors yet, and phones don't need them: see build.gradle.kts.
        make = source / "ggml/src/CMakeLists.txt"
        make.write_text("".join(line for line in make.read_text().splitlines(keepends=True) if not re.search(r"cpu_backend_variant\(.* (SME|AMX_TILE)", line)))
    for step in (["cmake", "-G", "Ninja", "-S", HERE / "app/src/main/cpp", "-B", out, f"-DLLAMA={source}", "-DCMAKE_BUILD_TYPE=Release"], ["ninja", "-C", out, "writer"]):
        got = subprocess.run(step, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if got.returncode:
            raise SystemExit(got.stdout[-6000:])
    return out


def memory(pid: int) -> str:
    try:
        got = dict(re.findall(r"^(RssAnon|RssFile):\s+(\d+)", Path(f"/proc/{pid}/status").read_text(), re.M))
        return f"{int(got['RssAnon']) // 1024} MB of its own, {int(got['RssFile']) // 1024} MB of the model's file"
    except (OSError, KeyError):
        return "?"


def main() -> None:
    ask = argparse.ArgumentParser()
    ask.add_argument("--threads", default="4")
    ask.add_argument("--processor", default="")
    ask.add_argument("-v", action="store_true")
    want = ask.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    rows = answers()
    _, _, _, url, sha = next(r for r in rows if r[0] == "writer" and r[1] == "text-edit-0.8b")
    model, out = fetch(url, sha), engine()
    libraries = [str(f) for f in out.glob("**/libggml-cpu-*.*") if f.suffix in (".so", ".dylib") and want.processor in f.name]
    p = subprocess.Popen([out / "writer", model, want.threads, *libraries], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    print(os.path.basename(p.stderr.readline().decode().split("from ")[-1].strip()), flush=True)
    while not (line := p.stderr.readline().decode()).startswith("open"):
        if not line:
            raise SystemExit("the writer didn't start")
    print(line.strip())
    right, waited, sums = 0, [], [0.0] * 6
    instructions = first = ""
    for _, name, system, said, most, style, must, must_not in (r for r in rows if r[0] == "ask"):
        def write() -> list[str]:
            p.stdin.write(("\x1f".join([system, "", said, most, "60000"]) + "\x1e").encode())
            p.stdin.flush()
            got = b""
            while not got.endswith(b"\x1e"):
                if not (c := p.stdout.read(1)):
                    raise SystemExit("the writer ended")
                got += c
            return got[:-1].decode().split("\x1f")
        if system != instructions:  # on a phone, these have been read while somebody was talking
            instructions = system
            write()
            first = first or memory(p.pid)
        began = time.monotonic()
        why, answer, numbers = write()
        waited.append((time.monotonic() - began) * 1000)
        sums = [a + float(b) for a, b in zip(sums, numbers.split())]
        clean = text.tidy(answer, style)
        wrong = [f"missing {m}" for m in json.loads(must) if not re.search(m, clean)] + [f"has {m}" for m in json.loads(must_not) if re.search(m, clean)] + ([why] if why != "ok" else [])
        right += not wrong
        if wrong or want.v:
            print("FAIL" if wrong else "ok  ", f"{name:13} {waited[-1]:5.0f} ms  {clean!r}  {wrong or ''}")
    waited.sort()
    read, read_ms, written, write_ms, guessed, steps = sums
    print(f"{right}/{len(waited)} right, {want.threads} threads. Median {waited[len(waited) // 2]:.0f} ms, slowest {waited[-1]:.0f} ms. "
          f"Read {read / read_ms * 1000:.0f} tokens a second, wrote {written / write_ms * 1000:.0f} ({guessed:.0f} of {written:.0f} guessed, in {steps:.0f} steps). "
          f"Memory after the first answer: {first}. After the last: {memory(p.pid)}")
    p.stdin.close()
    if right < 27:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
