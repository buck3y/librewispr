"""How much better does the speech model get at one person's voice, if it is trained a little on that voice?

  voice.py list DOWNLOADS OUT                     sound and texts of each speaker, the last 100 kept apart as the test: OUT/<speaker>.json
  voice.py hear OUT/<speaker>.json MODEL          errors of a model that LibreWispr offers
  voice.py train MODEL_FOLDER OUT/<speaker>.json OUT_ADAPTER [--clips 100] [--minutes 15] [--epochs 4]
  voice.py score MODEL_FOLDER ROWS.json [ADAPTER]  errors on the test part, or on every row of a list without one
  voice.py merge MODEL_FOLDER ADAPTER OUT         the trained model in one piece, for llama.cpp's convert_hf_to_gguf.py (once as it is, once with --mmproj)
  voice.py errors PAIRS.json -                    errors in a list of [what was said, what was heard]

Rows: {"wav": path, "text": what was said, "test": true or false}. Runs on the processor."""
import argparse
import ctypes
import json
import random
import re
import resource
import sys
import time
import wave
from pathlib import Path

import numpy as np


def sound(path: str) -> np.ndarray:
    import soundfile
    x, rate = soundfile.read(path, dtype="float32")
    x = x if x.ndim == 1 else x.mean(axis=1)
    if rate != 16000:
        from speak import to_16k
        x = to_16k(x.astype(np.float64), rate).astype(np.float32)
    return x


def errors(pairs: list[tuple[str, str]]) -> dict:
    import jiwer
    from whisper_normalizer.english import EnglishTextNormalizer
    norm = EnglishTextNormalizer()
    ref, hyp = [norm(a) for a, _ in pairs], [norm(b) for _, b in pairs]
    return {"wer": round(100 * jiwer.wer(ref, hyp), 2), "clips_wrong": sum(a != b for a, b in zip(ref, hyp)), "clips": len(pairs)}


def make_list(a) -> None:
    down, out = Path(a.a).resolve(), Path(a.b)
    out.mkdir(parents=True, exist_ok=True)
    people: dict[str, list] = {}
    for d in sorted((down / "arctic").glob("cmu_us_*_arctic")):  # CMU ARCTIC: free for any use
        for m in re.finditer(r'\( (\S+) "(.*)" \)', (d / "etc/txt.done.data").read_text()):
            if (w := d / "wav" / f"{m[1]}.wav").exists():
                people.setdefault("arctic-" + d.name.split("_")[2], []).append((str(w), m[2]))
    for f in ("male", "female"):  # OpenSLR 70, Nigerian English: CC BY-SA 4.0
        for row in (down / f"slr70/line_index_{f}.tsv").read_text().splitlines():
            name, text = row.split("\t")[:2]
            w = down / "slr70" / f / f"{name}.wav"
            if w.exists():
                people.setdefault(f"nigeria-{name[:9].replace('_', '')}", []).append((str(w), text.replace('\\"', '"')))
    for who, rows in people.items():
        if len(rows) >= 230:
            random.Random(who).shuffle(rows)
            (out / f"{who}.json").write_text(json.dumps([{"wav": w, "text": t, "test": i >= len(rows) - 100} for i, (w, t) in enumerate(rows)]))
            print(who, len(rows))


def hear(a) -> None:
    sys.path.insert(0, str(Path(__file__).parents[2]))
    from sotto import localstt
    rows, rec, pairs, t = json.loads(Path(a.a).read_text()), localstt.Recognizer(), [], time.time()
    for r in rows:
        if r.get("test", True) or a.all:
            pcm = (np.clip(sound(r["wav"]), -1, 1) * 32767).astype("<i2").tobytes()
            r["raw"] = rec.transcribe(a.b, pcm, "en")
            pairs.append((r["text"], r["raw"]))
    rec.stop()
    Path(a.a).with_suffix(f".{a.b}.out").write_text(json.dumps([r for r in rows if "raw" in r]))
    print(Path(a.a).stem, a.b, errors(pairs), f"{time.time() - t:.0f} s", flush=True)


def load(folder: str, adapter: str = "", train: bool = False):
    import torch
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor
    torch.set_num_threads(8)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(folder, dtype=torch.bfloat16 if train else torch.float32)
    if adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter, is_trainable=train)
        if not train:
            model = model.merge_and_unload()
    return model.eval(), AutoProcessor.from_pretrained(folder)


def transcribe(model, proc, clips: list[np.ndarray], size: int = 8) -> list[str]:
    import torch
    order, out = sorted(range(len(clips)), key=lambda i: len(clips[i])), {}
    for i in range(0, len(order), size):
        part = order[i:i + size]
        q = proc.apply_transcription_request([clips[j] for j in part], language="en")
        with torch.inference_mode(), torch.autocast("cpu", torch.bfloat16):
            got = model.generate(**q, max_new_tokens=160)
        for j, t in zip(part, proc.decode(got, skip_special_tokens=True, audio_chunk_index=q["audio_chunk_index"])):
            out[j] = t
    return [out[i] for i in range(len(clips))]


def score(a) -> None:
    model, proc = load(a.a, a.c or "")
    rows = [r for r in json.loads(Path(a.b).read_text()) if r.get("test", True)]
    if a.clips:
        rows = rows[::max(1, len(rows) // a.clips)]
    t = time.time()
    texts = transcribe(model, proc, [sound(r["wav"]) for r in rows])
    for r, x in zip(rows, texts):
        r["raw"] = x
    to = Path(a.c or a.a).with_suffix("") if a.c else Path(a.b).parent / "base"
    to.mkdir(exist_ok=True)
    (to / f"scored-{Path(a.b).stem}.json").write_text(json.dumps(rows))
    print(Path(a.b).stem, a.c or "as it comes", errors([(r["text"], r["raw"]) for r in rows]), f"{time.time() - t:.0f} s", flush=True)


def merge(a) -> None:
    """Under the names the model was published with: transformers uses others, and llama.cpp's script doesn't know those."""
    import hashlib
    import shutil

    import torch
    from peft import PeftModel
    from safetensors.torch import load_file, save_file
    from transformers import AutoModelForSpeechSeq2Seq

    def mark(t: torch.Tensor) -> str:
        return hashlib.sha256(repr(t.shape).encode() + t.contiguous().view(torch.uint8).numpy().tobytes()).hexdigest()
    published = load_file(str(Path(a.a) / "model.safetensors"))
    model = AutoModelForSpeechSeq2Seq.from_pretrained(a.a, dtype=torch.bfloat16)
    theirs = {mark(t): name for name, t in model.state_dict().items() if t.dtype == torch.bfloat16}
    names = {name: theirs.get(mark(t)) for name, t in published.items() if t.dtype == torch.bfloat16}
    merged = PeftModel.from_pretrained(model.float(), a.b).merge_and_unload().to(torch.bfloat16).state_dict()
    out, changed = dict(published), 0
    for name, other in names.items():
        if other and not torch.equal(merged[other], published[name]):
            out[name], changed = merged[other].contiguous().clone(), changed + 1
    Path(a.c).mkdir(parents=True, exist_ok=True)
    for f in Path(a.a).iterdir():
        if f.suffix in (".json", ".jinja"):
            shutil.copy(f, a.c)
    save_file(out, str(Path(a.c) / "model.safetensors"), metadata={"format": "pt"})
    print(changed, "of", len(published), "tensors changed;", sum(not v for v in names.values()), "without a match")


def train(a) -> None:
    import torch
    from peft import LoraConfig, get_peft_model
    out = Path(a.c)
    out.mkdir(parents=True, exist_ok=True)
    state = json.loads((out / "state.json").read_text()) if (out / "state.json").exists() else {"epoch": 0, "seconds": 0, "log": []}
    if state["epoch"] >= a.epochs:
        return print("already done", state)
    torch.manual_seed(0)
    model, proc = load(a.a, str(out) if state["epoch"] else "", True)
    if not state["epoch"]:
        parts = {"encoder": r".*encoder\.layers\.\d+\.(self_attn\.(q_proj|k_proj|v_proj|o_proj|linear_\w+)|feed_forward[12]\.(up_proj|down_proj|gate_proj))",
                 "decoder": r".*decoder\.layers\.\d+\..*(q_proj|v_proj|o_proj|up_proj|down_proj|gate_proj)"}
        where = "|".join(parts[p] for p in a.where.split(","))
        model = get_peft_model(model, LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, target_modules=where))
    knobs = [p for p in model.parameters() if p.requires_grad]
    for p in knobs:
        p.data = p.data.float()
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})  # a third slower, and a fraction of the memory
    trim = ctypes.CDLL("libc.so.6").malloc_trim if sys.platform == "linux" else lambda _: None  # clips of every length leave holes that add up to gigabytes
    print("training", sum(p.numel() for p in knobs), "of", sum(p.numel() for p in model.parameters()), "numbers", flush=True)
    rows = [r for r in json.loads(Path(a.b).read_text()) if not r.get("test")]
    rows = rows[:a.clips] if a.clips else rows
    clips = [sound(r["wav"])[:16000 * 25] for r in rows]
    opt = torch.optim.AdamW(knobs, lr=a.rate, weight_decay=0.0)
    if (out / "opt.pt").exists():
        opt.load_state_dict(torch.load(out / "opt.pt", weights_only=True))
    per = (len(rows) + a.batch - 1) // a.batch
    begun, step = time.time(), state["epoch"] * per
    for m in model.modules():  # the running statistics of the voice it was made with stay as they are
        if isinstance(m, torch.nn.modules.batchnorm._BatchNorm):
            m.eval()
    head = "<|startofcontext|><|startoftranscript|><|pnc|><|verbatim|><|en|>"
    for epoch in range(state["epoch"], a.epochs):
        order, total, t0 = list(range(len(rows))), 0.0, time.time()
        random.Random(epoch).shuffle(order)
        for i in range(0, len(order), a.batch):
            for g in opt.param_groups:
                g["lr"] = a.rate * min(1, (step + 1) / 10) * (0.1 + 0.9 * (1 - step / (per * a.epochs)))
            part = order[i:i + a.batch]
            for j in part:  # one at a time: a batch of long clips needs more than 6 GB
                q = proc(audio=[clips[j]], text=[head + rows[j]["text"] + "<|endoftext|>"], output_labels=True, sampling_rate=16000)
                q = {k: v for k, v in q.items() if k in ("input_features", "attention_mask", "decoder_input_ids", "decoder_attention_mask", "labels")}
                with torch.autocast("cpu", torch.bfloat16):
                    loss = model(**q).loss
                (loss / len(part)).backward()
                total += loss.item()
            torch.nn.utils.clip_grad_norm_(knobs, 1.0)
            opt.step()
            opt.zero_grad()
            trim(0)
            step += 1
        state["epoch"], state["seconds"] = epoch + 1, state["seconds"] + time.time() - t0
        state["log"].append(round(total / len(rows), 4))
        model.save_pretrained(out)
        torch.save(opt.state_dict(), out / "opt.pt")
        (out / "state.json").write_text(json.dumps({**state, "clips": len(rows), "minutes_of_sound": round(sum(map(len, clips)) / 960000, 1), "peak_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 1)}))
        print(f"round {epoch + 1}: loss {total / len(rows):.4f}, {time.time() - t0:.0f} s for {sum(map(len, clips)) / 960000:.1f} minutes of sound", flush=True)
        if time.time() - begun + (time.time() - t0) > a.minutes * 60 and epoch + 1 < a.epochs:
            print("time is up; start me again to carry on", flush=True)
            raise SystemExit(75)
    print("peak memory", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 1), "GB")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("do", choices=["list", "hear", "train", "score", "merge", "errors"])
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("c", nargs="?")
    p.add_argument("--clips", type=int, default=0)
    p.add_argument("--minutes", type=float, default=15)
    p.add_argument("--epochs", type=int, default=4)
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--rate", type=float, default=2e-4)
    p.add_argument("--where", default="encoder,decoder")
    p.add_argument("--all", action="store_true")
    a = p.parse_args()
    {"list": make_list, "hear": hear, "train": train, "score": score, "merge": merge, "errors": lambda a: print(errors([tuple(p) for p in json.loads(Path(a.a).read_text())]))}[a.do](a)
