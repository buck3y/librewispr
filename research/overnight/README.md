# Learning overnight: what helps, measured

Can Sotto get noticeably better for one person while the computer isn't used, without sending anything anywhere? This folder holds the experiments. What proved itself is in
[`sotto/habits.py`](../../sotto/habits.py) and [`sotto/overnight.py`](../../sotto/overnight.py), behind **Settings > Learn overnight**.

RESULTS

## The people

`evals/people/*.txt`: a developer, a nurse, a guitar maker, a lawyer, and someone who mixes German and English. All invented, written by hand, 954 dictations in one month. Each line has what they said and
what they wanted written. Weeks 1 to 3 are for learning. The 303 dictations of week 4 are the test, and nothing is learned from them. Two more people were written before the method was
finished and measured only once, at the end.

They are tidier than real people. Every line that could show a habit does show it, and nobody changes their mind. Take the size of the gain as an upper limit, and the order of the methods as the result.

## Do it again

```sh
uv run python evals/month.py HEARD.json live 0.4                      # three weeks of dictating, 40% of the mistakes corrected
uv run python evals/month.py HEARD.json test 0.4 none today habits nights
```

| File | What it does |
| --- | --- |
| `speak.py` | Gives the invented people voices, and lets a speech model hear them (makes `HEARD.json`) |
| `hear_words.py` | Speech recognition that listens for the words a person uses (`_listen_for` in `sotto/cohere.py`) |
| `two_ears.py` | Learns from where a larger speech model hears something else |
| `bystanders.py` | Do habits touch text they have nothing to do with? |
| `textedit.py`, `train.sh`, `standard.py` | Trains the clean-up model a little on one person, and checks what it forgot |
| `voice.py` | Trains the speech model a little on one voice |

The training libraries (PyTorch, Transformers, PEFT) are not part of Sotto. `train.sh` puts them in a folder of their own.

## Models, voices and recordings used

| What | Licence |
| --- | --- |
| [Cohere Transcribe 2.0 nano and 2B](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) | Apache-2.0 |
| [Text Edit 0.8B and 2B](https://huggingface.co/OpenWhispr/openwhispr-text-edit-2b-GGUF) | AGPL-3.0 |
| [Qwen 3.5 4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF), configuration of [Qwen 3.5 0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B) and 2B | Apache-2.0 |
| [Kokoro 82M](https://huggingface.co/hexgrad/Kokoro-82M) voices: developer, lawyer | Apache-2.0 |
| [Piper VCTK](https://huggingface.co/rhasspy/piper-voices) voices: nurse (Indian English), luthier (Scottish), and others | Trained on VCTK, CC BY 4.0 |
| [Piper Thorsten](https://github.com/thorstenMueller/Thorsten-Voice) voice: bilingual | CC0 |
| [CMU ARCTIC](http://festvox.org/cmu_arctic/) recordings: three Indian English speakers, one Scottish | Free for any use |
| [OpenSLR 70](https://www.openslr.org/70/) recordings: Nigerian English | CC BY-SA 4.0 |

None of it is in this repository. The Voice Arena clips were not used, and neither was anyone's real dictation.
