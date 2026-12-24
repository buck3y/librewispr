"""Finished text on the public set of the Voice Arena dictation benchmark: how many dictations could be sent as they are?

The clips are CC BY-NC 4.0 and not part of Sotto. Never tune or train on them: that would make the score worthless.
  dictation.py FOLDER hear MODEL             transcribe every clip (FOLDER has clips.json and clips/*.audio)
  dictation.py FOLDER clean MODEL NAME       tidy up, with "builtin" clean-up, or a server in SOTTO_LLM_URL, SOTTO_LLM_MODEL, SOTTO_KEY
  dictation.py FOLDER judge MODEL-NAME       what would still have to be fixed? Asks JUDGE_MODEL on the same server with the benchmark's own prompt
The benchmark takes the majority of five large models. One judge of our own is a guide, not the same score."""
import ast
import difflib
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from sotto import audio, localstt
from sotto.client import Client
from sotto.config import Config
from sotto.learn import Personal

folder, do = Path(sys.argv[1]), sys.argv[2]
clips = json.loads((folder / "clips.json").read_text())
KINDS = {"email": ("email", "formal"), "personal_messaging": ("chat", "casual"), "work_chat": ("work", "casual"), "ai_prompt": ("prompts", "casual"), "code": ("prompts", "casual")}
out = folder / "results"
out.mkdir(exist_ok=True)


def sound(clip: str) -> bytes:
    s, pcm = audio.FileSource(str(folder / "clips" / f"{clip}.audio")), b""
    while got := s.read():
        pcm += got
    return pcm


def client() -> Client:
    c = Config(Path(tempfile.mkdtemp()) / "config.json")
    if url := os.environ.get("SOTTO_LLM_URL"):
        c.data |= {"llm_source": "server", "llm_url": url, "llm_model": os.environ["SOTTO_LLM_MODEL"], "llm_key": "$SOTTO_KEY", "llm_guard": os.environ.get("SOTTO_GUARD", "")}
    c.data |= {"stt_local": sys.argv[3], "language": "en"}
    return Client(c)


if do == "hear":
    c, done = client(), {}
    c.local.load(sys.argv[3])
    for r in clips:
        pcm = bytes(9600) + sound(r["clip"]) + bytes(9600)
        t = time.monotonic()
        done[r["clip"]] = {"raw": c.transcribe(pcm), "s": round(time.monotonic() - t, 3)}
    (out / f"{sys.argv[3]}.json").write_text(json.dumps(done))
    took = sorted(d["s"] for d in done.values())
    print(sys.argv[3], len(done), f"half within {took[len(took) // 2]:.2f} s, nine in ten within {took[int(len(took) * .9)]:.2f} s")
elif do == "clean":
    c, heard, done = client(), json.loads((out / f"{sys.argv[3]}.json").read_text()), {}
    print("clean-up by:", c.check(warm=True), c.polisher)
    c.warm_up() if c.polisher == "builtin" else None
    plain = 0
    for r in clips:
        t = time.monotonic()
        text, polished = c.clean(heard[r["clip"]]["raw"], *KINDS.get(r["domain"], ("other", "formal")), Personal([], {}))
        done[r["clip"]] = {"text": text, "s": round(time.monotonic() - t, 3), "polished": polished}
        plain += not polished
    (out / f"{sys.argv[3]}-{sys.argv[4]}.json").write_text(json.dumps(done))
    took = sorted(d["s"] for d in done.values())
    print(sys.argv[4], len(done), f"half within {took[len(took) // 2]:.2f} s, nine in ten within {took[int(len(took) * .9)]:.2f} s; basic rules used for {plain}")
    c.local_llm.stop()
else:
    source = (folder / "prompts.txt").read_text()
    parts = {n.targets[0].id: n.value for n in ast.parse(source).body if isinstance(n, ast.Assign)}
    base, lenient = ast.literal_eval(parts["BASE"]), ast.literal_eval(parts["LENIENT"])
    drafts, where = json.loads((out / f"{sys.argv[3]}.json").read_text()), out / f"{sys.argv[3]}-judged.json"
    http = httpx.Client(timeout=180, headers={"Authorization": f"Bearer {os.environ['SOTTO_KEY']}"})

    def same(draft: str, fixed: str) -> bool:
        def norm(t):  # what the benchmark leaves out as well: punctuation around words, capitals, spaces
            words = re.sub(r"[^\w@./:$%#+=<>_'’-]+", " ", unicodedata.normalize("NFKC", t).casefold().replace("’", "'")).split()
            return [w for w in (w.strip(".,:;!?'-") for w in words) if w]
        x, y = norm(draft), norm(fixed)
        return all(op == "equal" or allowed(" ".join(x[i1:i2]), " ".join(y[j1:j2]))
                   for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes())

    def allowed(had: str, wants: str) -> bool:
        """Edits that the benchmark's own prompt rules out, and that small judges make all the same: openers put back in, articles, one or many,
        contractions, list numbers, "number 12" for "#12", and the same words joined or apart. Nothing with code signs in it, and nothing that changes a word."""
        if not had and re.fullmatch(r"((so|okay|ok|oh|well|and|honestly|actually|alright|like|the|a|an|\d) ?)+", wants):
            return True
        if had.replace("number ", "#") == wants or {had, wants} in ({"everyone", "everybody"}, {"gonna", "going to"}, {"kinda", "kind of"}, {"one on one", "1:1"}, {"ok", "okay"}):
            return True
        if re.search(r"[_./#@:$=<>]", had + wants) or not had:
            return False
        plain = [re.sub(r"\b(a|an|the)\b", "", re.sub(r"'(s|d|ve|re|ll|m)\b", "", t)).split() for t in (had, wants)]
        return ["".join(w.removesuffix("s") for w in p).replace("-", "") for p in plain][0] == "".join(w.removesuffix("s") for w in plain[1]).replace("-", "")

    def ask(r, model=os.environ["JUDGE_MODEL"]):
        d = drafts[r["clip"]]["text"]
        said = base.format(lenient=lenient, spoken=f"<spoken>\n{r['spoken_text']}\n</spoken>\n\n", intended=r["intended_text"], draft=d)
        body = {"model": model, "temperature": 0, "max_tokens": 16000, "presence_penalty": 0, "frequency_penalty": 0, "repeat_penalty": 1.0, "messages": [{"role": "user", "content": said}], "response_format": {
            "type": "json_schema", "json_schema": {"name": "fixed", "schema": {"type": "object", "properties": {"fixed": {"type": "string"}}, "required": ["fixed"]}}}}
        got = http.post(os.environ["SOTTO_LLM_URL"] + "/chat/completions", json=body)
        got.raise_for_status()
        return r["clip"], json.loads(got.json()["choices"][0]["message"]["content"])["fixed"]
    earlier = json.loads(where.read_text()) if where.exists() else {}
    with ThreadPoolExecutor(1) as ex:  # one at a time: the server may have other work
        fixed = dict(ex.map(ask, [r for r in clips if earlier.get(r["clip"], {}).get("draft") != drafts[r["clip"]]["text"]]))
        fixed = {c: fixed.get(c) or earlier[c].get("first", earlier[c]["fixed"]) for c in drafts}
        # A quick judge corrects too much. With JUDGE_AGAIN, what it would fail is looked at once more by another. Slow, and hard on a shared server.
        doubt = [r for r in clips if not same(drafts[r["clip"]]["text"], fixed[r["clip"]])]
        second = dict(ex.map(lambda r: ask(r, os.environ["JUDGE_AGAIN"]), doubt)) if os.environ.get("JUDGE_AGAIN") else {}
    result = {c: {"draft": drafts[c]["text"], "first": f, "fixed": second.get(c, f), "ok": same(drafts[c]["text"], second.get(c, f))} for c, f in fixed.items()}
    where.write_text(json.dumps(result))
    kinds: dict[str, list] = {}
    for r in clips:
        kinds.setdefault(r["domain"], []).append(result[r["clip"]]["ok"])
    print(sys.argv[3], f"could be sent as they are: {100 * sum(v['ok'] for v in result.values()) / len(result):.1f}%", {k: f"{sum(v)}/{len(v)}" for k, v in kinds.items()})
