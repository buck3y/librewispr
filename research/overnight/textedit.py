"""Teach a clean-up model one person's way of writing, on an ordinary computer, and give the result to LibreWispr's engine.

OpenWhispr publishes Text Edit only as GGUF, so the weights are read back out of that file. That is also the best starting point for the small
adapter (LoRA): it is trained against exactly the rounded weights that the engine will run it on.

  textedit.py check GGUF CONFIG_FOLDER                         does the model still work after the round trip?
  textedit.py train GGUF CONFIG_FOLDER PAIRS.json OUT [--minutes 15] [--epochs 3] [--rank 8] [--rate 2e-4]
        PAIRS: [{"messages": [...], "answer": "..."}]. Saves after every round over the data and carries on from there when started again.
  It uses an NVIDIA card or Apple's graphics if there is one, and the processor otherwise (--on cpu, cuda or mps to choose).
  then: python llama.cpp/convert_lora_to_gguf.py OUT --base CONFIG_FOLDER --outfile OUT/adapter.gguf --outtype f16
        llama-server --model GGUF --lora OUT/adapter.gguf"""
import argparse
import ctypes
import json
import random
import resource
import sys
import time
from pathlib import Path

import torch

NAMES = {"attn_norm": "input_layernorm", "post_attention_norm": "post_attention_layernorm", "ffn_norm": "post_attention_layernorm", "ffn_gate": "mlp.gate_proj", "ffn_up": "mlp.up_proj", "ffn_down": "mlp.down_proj",
         "attn_q": "self_attn.q_proj", "attn_k": "self_attn.k_proj", "attn_v": "self_attn.v_proj", "attn_output": "self_attn.o_proj", "attn_q_norm": "self_attn.q_norm", "attn_k_norm": "self_attn.k_norm",
         "attn_qkv": "linear_attn.in_proj_qkv", "attn_gate": "linear_attn.in_proj_z", "ssm_beta": "linear_attn.in_proj_b", "ssm_alpha": "linear_attn.in_proj_a", "ssm_conv1d": "linear_attn.conv1d",
         "ssm_norm": "linear_attn.norm", "ssm_out": "linear_attn.out_proj"}


def weights(path: str, precision: torch.dtype) -> dict[str, torch.Tensor]:
    """The tensors of a Qwen 3.5 GGUF under the names and in the shapes transformers expects: conversion/qwen.py of llama.cpp, backwards."""
    from gguf import GGUFReader
    from gguf.quants import dequantize
    out = {}
    for t in GGUFReader(path).tensors:
        x = torch.from_numpy(dequantize(t.data, t.tensor_type).copy()).float()
        x = x.reshape([int(n) for n in reversed(t.shape)])
        if x.numel() > 1_000_000:  # the big ones at once, or all of them would be in memory in full precision
            x = x.to(precision)
        if not t.name.startswith("blk."):
            name = {"token_embd.weight": "model.embed_tokens.weight", "output_norm.weight": "model.norm.weight", "output.weight": "lm_head.weight"}[t.name]
            out[name] = x - 1 if "norm" in t.name else x
            continue
        _, n, part = t.name.split(".", 2)
        at = f"model.layers.{n}."
        if part == "ssm_a":
            out[at + "linear_attn.A_log"] = torch.log(-x)
        elif part == "ssm_dt.bias":
            out[at + "linear_attn.dt_bias"] = x
        else:
            key, kind = part.rsplit(".", 1)
            if key == "ssm_conv1d":
                x = x[:, None, :]
            elif key.endswith("norm") and key != "ssm_norm":
                x = x - 1  # stored around zero in transformers
            out[at + NAMES[key] + "." + kind] = x
    return out


def load(gguf: str, config: str, kind=torch.bfloat16):
    from transformers import AutoConfig, AutoTokenizer
    from transformers.models.qwen3_5.modeling_qwen3_5 import Qwen3_5ForCausalLM
    c = AutoConfig.from_pretrained(config)
    c = getattr(c, "text_config", c)
    with torch.device("meta"):
        model = Qwen3_5ForCausalLM(c)
    w = {k: v.to(kind) for k, v in weights(gguf, kind).items()}
    w.setdefault("lm_head.weight", w["model.embed_tokens.weight"])
    missing, extra = model.load_state_dict(w, strict=False, assign=True)
    assert not missing and not extra, (missing[:5], extra[:5])
    model.model.rotary_emb = type(model.model.rotary_emb)(config=c)
    return model.eval(), AutoTokenizer.from_pretrained(config)


def place(a) -> tuple[str, torch.dtype]:
    where = a.on or ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    return where, torch.float32 if where == "mps" else torch.bfloat16


def request(tok, messages: list[dict]) -> str:
    return tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)


def check(a) -> None:
    from sotto import text
    model, tok = load(a.gguf, a.config)
    for said in ("um so can you uh send me the the report by friday no wait thursday end of day", "restart the server on port eighty eighty and check the cube control logs"):
        ids = tok(request(tok, text.tuned_messages(said, "other", "formal", ["kubectl"])), return_tensors="pt").input_ids
        t = time.time()
        out = model.generate(ids, max_new_tokens=60, do_sample=False, eos_token_id=tok.convert_tokens_to_ids("<|im_end|>"))
        print(repr(tok.decode(out[0, ids.shape[1]:], skip_special_tokens=True)), f"{time.time() - t:.1f} s", flush=True)


def peak(where: str) -> float:
    if where == "cuda":
        return round(torch.cuda.max_memory_allocated() / 1e9, 1)
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1e9 if sys.platform == "darwin" else 1e6), 1)


def train(a) -> None:
    from peft import LoraConfig, PeftModel, get_peft_model
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    state = json.loads((out / "state.json").read_text()) if (out / "state.json").exists() else {"epoch": 0, "seconds": 0, "log": []}
    if state["epoch"] >= a.epochs:
        return print("already done", state)
    torch.manual_seed(0)
    where, kind = place(a)
    model, tok = load(a.gguf, a.config, kind)
    model.to(where)
    if state["epoch"]:
        model = PeftModel.from_pretrained(model, out, is_trainable=True)
    else:
        model = get_peft_model(model, LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.05, target_modules=a.where.split(","), task_type="CAUSAL_LM"))
    knobs = [p for p in model.parameters() if p.requires_grad]
    for p in knobs:
        p.data = p.data.float()
    print("on", where, "training", sum(p.numel() for p in knobs), "of", sum(p.numel() for p in model.parameters()), "numbers", flush=True)
    pairs = json.loads(Path(a.pairs).read_text())
    rows = []
    for p in pairs:
        ask = tok(request(tok, p["messages"]), add_special_tokens=False).input_ids
        say = tok(p["answer"] + "<|im_end|>\n", add_special_tokens=False).input_ids
        rows.append((ask, say))
    steps = a.epochs * ((len(rows) + a.batch - 1) // a.batch)
    opt = torch.optim.AdamW(knobs, lr=a.rate, weight_decay=0.0)
    if (out / "opt.pt").exists():
        opt.load_state_dict(torch.load(out / "opt.pt", weights_only=True))
    begun = time.time()
    model.train()
    if where == "cpu":  # a third slower, for a fraction of the memory
        model.get_base_model().gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    trim = ctypes.CDLL("libc.so.6").malloc_trim if sys.platform == "linux" else lambda _: None  # texts of every length leave holes that add up to gigabytes
    step = state["epoch"] * ((len(rows) + a.batch - 1) // a.batch)
    for epoch in range(state["epoch"], a.epochs):
        order, total, t0 = list(range(len(rows))), 0.0, time.time()
        random.Random(epoch).shuffle(order)
        for i in range(0, len(order), a.batch):
            for g in opt.param_groups:  # warm up a little, then slow down
                g["lr"] = a.rate * min(1, (step + 1) / 10) * (0.1 + 0.9 * (1 - step / steps))
            for j in order[i:i + a.batch]:  # one at a time: no padding, and little memory
                ask, say = rows[j]
                ids = torch.tensor([ask + say], device=where)
                with torch.autocast(where, torch.bfloat16, enabled=where != "mps"):
                    hidden = model.get_base_model().model(input_ids=ids[:, :-1], use_cache=False).last_hidden_state[:, len(ask) - 1:]
                    logits = model.get_base_model().lm_head(hidden)
                loss = torch.nn.functional.cross_entropy(logits.float()[0], ids[0, len(ask):])
                (loss / min(a.batch, len(order) - i)).backward()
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
        (out / "state.json").write_text(json.dumps({**state, "pairs": len(rows), "peak_gb": peak(where)}))
        print(f"round {epoch + 1}: loss {total / len(rows):.4f}, {time.time() - t0:.0f} s, {(time.time() - t0) / len(rows):.2f} s each", flush=True)
        if time.time() - begun + (time.time() - t0) > a.minutes * 60 and epoch + 1 < a.epochs:
            print("time is up; start me again to carry on", flush=True)
            raise SystemExit(75)
    print("peak memory", peak(where), "GB")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).parents[2]))
    p = argparse.ArgumentParser()
    p.add_argument("do", choices=["check", "train"])
    p.add_argument("gguf")
    p.add_argument("config")
    p.add_argument("pairs", nargs="?")
    p.add_argument("out", nargs="?")
    p.add_argument("--minutes", type=float, default=15)
    p.add_argument("--epochs", type=int, default=3)
    p.add_argument("--rank", type=int, default=8)
    p.add_argument("--batch", type=int, default=4)
    p.add_argument("--rate", type=float, default=2e-4)
    p.add_argument("--on", default="")
    p.add_argument("--where", default="in_proj_qkv,out_proj,q_proj,v_proj,o_proj,gate_proj,up_proj,down_proj")
    torch.set_num_threads(8)
    a = p.parse_args()
    {"check": check, "train": train}[a.do](a)
