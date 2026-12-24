"""Give the invented people voices, then let a speech model hear them. Needs the voices listed in README.md.

  speak.py say VOICES_FOLDER OUT      sound for every dictation, OUT/<person>-<n>.wav
  speak.py hear OUT MODEL             what LibreWispr's speech model makes of it, OUT/heard-MODEL.json"""
import json
import os
import re
import sys
import time
import wave
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).parents[2]), str(Path(__file__).parents[2] / "evals")]
import people  # noqa: E402

WHO = os.environ.get("WHO", " ".join(people.NAMES)).split()

# Kokoro 82M (Apache-2.0), Piper VCTK (voices CC BY 4.0) and Piper Thorsten (CC0). The number is the speaker.
VOICES = {"developer": ("kokoro", 29), "nurse": ("vctk", 87), "luthier": ("vctk", 79), "lawyer": ("kokoro-gb", 21), "teacher": ("vctk", 58), "accountant": ("vctk", 92), "bilingual": ("thorsten", 0), "english": ("vctk", 5)}
FOLDERS = {"kokoro": "kokoro-multi-lang-v1_0", "vctk": "vits-piper-en_GB-vctk-medium", "thorsten": "vits-piper-de_DE-thorsten-medium"}


def voice(kind: str, root: Path):
    import sherpa_onnx as so
    d = root / FOLDERS[kind.split("-")[0]]
    if kind.startswith("kokoro"):
        lex = "lexicon-gb-en.txt" if kind.endswith("gb") else "lexicon-us-en.txt"
        m = so.OfflineTtsModelConfig(kokoro=so.OfflineTtsKokoroModelConfig(model=str(d / "model.onnx"), voices=str(d / "voices.bin"), tokens=str(d / "tokens.txt"), data_dir=str(d / "espeak-ng-data"),
                                                                           dict_dir=str(d / "dict"), lexicon=f"{d / lex},{d / 'lexicon-zh.txt'}"), num_threads=6)
    else:
        m = so.OfflineTtsModelConfig(vits=so.OfflineTtsVitsModelConfig(model=str(next(iter(d.glob("*.onnx")))), tokens=str(d / "tokens.txt"), data_dir=str(d / "espeak-ng-data")), num_threads=6)
    return so.OfflineTts(so.OfflineTtsConfig(model=m, max_num_sentences=1))


def german(text: str) -> bool:
    return len(set(re.findall(r"\w+", text.lower())) & set("the is are can you we i to and our please was did".split())) < 2


def to_16k(x: np.ndarray, rate: int) -> np.ndarray:
    n = int(len(x) * 16000 / rate)
    spec = np.fft.rfft(x)  # a clean low-pass and resample in one go
    keep = int(len(spec) * min(1, 16000 / rate))
    out = np.zeros(n // 2 + 1, complex)
    out[:min(keep, len(out))] = spec[:min(keep, len(out))]
    return np.fft.irfft(out, n) * n / len(x)


if __name__ == "__main__" and sys.argv[1] == "say":
    root, out, engines = Path(sys.argv[2]), Path(sys.argv[3]), {}
    out.mkdir(parents=True, exist_ok=True)
    total, t0 = 0.0, time.time()
    for who in WHO:
        for x in people.lines(who):
            to = out / f"{who}-{x.n}.wav"
            if to.exists():
                continue
            kind, sid = VOICES["english" if who == "bilingual" and not german(x.said) else who]
            engine = engines.get(kind) or engines.setdefault(kind, voice(kind, root))
            a = engine.generate(x.said, sid=sid, speed=1.0)
            s = to_16k(np.array(a.samples, np.float64), a.sample_rate)
            s = s / max(0.01, np.abs(s).max()) * 0.5 + np.random.default_rng(x.n).normal(0, 0.0015, len(s))  # a quiet room, not silence
            s = np.concatenate([np.zeros(4800), s, np.zeros(4800)])
            tmp = to.with_suffix(".tmp")
            with wave.open(str(tmp), "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
                w.writeframes((s * 32767).astype("<i2").tobytes())
            tmp.rename(to)
            total += len(s) / 16000
        print(who, round(total), "s of sound in", round(time.time() - t0), "s", flush=True)
elif __name__ == "__main__":
    from sotto import localstt
    out, model = Path(sys.argv[2]), sys.argv[3]
    to = out / f"heard-{model}.json"
    done = json.loads(to.read_text()) if to.exists() else {}
    rec, t0 = localstt.Recognizer(), time.time()
    for who in WHO:
        for x in people.lines(who):
            if done.get(f"{who}-{x.n}", {}).get("said") == x.said:
                continue
            with wave.open(str(out / f"{who}-{x.n}.wav")) as w:
                pcm = w.readframes(w.getnframes())
            t = time.time()
            done[f"{who}-{x.n}"] = {"said": x.said, "raw": " ".join(rec.transcribe(model, pcm).split()), "s": round(time.time() - t, 2)}
            if len(done) % 25 == 0:
                to.write_text(json.dumps(done, ensure_ascii=False, indent=0))
        to.write_text(json.dumps(done, ensure_ascii=False, indent=0))
        print(who, round(time.time() - t0), "s", flush=True)
    rec.stop()
