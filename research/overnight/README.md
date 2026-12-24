# Learning overnight: what helps, measured

Can LibreWispr get noticeably better for one person while the computer isn't used, without sending anything anywhere? This folder holds the experiments. What proved itself is in
[`sotto/habits.py`](../../sotto/habits.py) and [`sotto/overnight.py`](../../sotto/overnight.py), behind **Settings > Learn overnight**.

## What came out

Week 4, words to fix per 100, and dictations that are fine as they are. 40% of the mistakes in weeks 1 to 3 had been corrected (12 to 53 for each person). Speech by the small Cohere model, clean-up by Text Edit 2B.

| | Five people, 303 dictations | Two more, kept aside until the end, 46 dictations |
| --- | --- | --- |
| No learning | 26.9, 17.8% | 44.6, 8.7% |
| Today: dictionary and mishearings | 24.8, 23.1% | 43.2, 8.7% |
| + habits, every night, each night only if it helps | 19.4, 27.7% | 39.3, 10.9% |
| + three earlier corrections shown to the clean-up model | **17.5, 34.0%** | **35.9, 15.2%** |

The steps from today to habits (-6.9 to -4.4) and from habits to examples (-2.5 to -1.0) are more than luck, 95% sure (worked out before LibreWispr 0.8 was merged in, the numbers above after it).

**It all depends on how much gets corrected.** Words to fix per 100, five people:

| Mistakes corrected | None | 15% | 40% | All |
| --- | --- | --- | --- | --- |
| Today | 26.6 | 25.4 | 24.8 | 24.6 |
| Habits | 26.6 | 22.1 | 19.4 | 15.7 |
| And earlier corrections shown | 26.6 | 20.6 | 17.5 | 14.4 |

That's why there is a key for [putting the last one right](../../docs/editing.md#put-the-last-one-right). Measured on the way: marking rare words and names finds 46% of what these people corrected, with two marks in each dictation. After a word has
been learned, it's right the next time in 37 of 57 cases. The others were misheard in yet another way, so LibreWispr says "LibreWispr listens for Kowalski now" and doesn't promise more.

Habits help after 5 to 20 corrections and are nearly complete after 80. Of 240 transcripts of strangers they change two at most, and the lawyer's nine, all "don't" to "do not". The 30 tricky dictations of `evals/cleanup.py` stay at 29 with both sizes.

**Tried and not built**

| | Result |
| --- | --- |
| Training the small **speech** model on one person's corrected dictations | The most promising. Nurse 21.9% to 15.4% misheard, luthier 18.1% to 11.4%, with 8 to 10 minutes of sound and 4 to 5 minutes of training on a laptop's processor (4.7 GB), every mistake corrected. Nothing made up, standard speech not worse. It runs in LibreWispr's engine. The finished text goes from 23.8 to 16.8 words to fix. But these are computer voices. A real Nigerian speaker, reading sentences with names that never came back: 8.1% to 7.6% with 18 minutes, dictations with a mistake 49 to 38 of 100 |
| Training the **clean-up** model on one person | Nurse, 0.8B: 40.5 to 19.3 words to fix after 23 minutes. But in 20 of 63 dictations it writes a word or number that was neither heard nor meant. Behind a check for that: 22.3 and 5 of 63 |
| Listening for the person's words while transcribing | Own words heard right 61% to 66%, but only 17.5 to 17.4 words to fix afterwards. Could be luck |
| Comparing two speech models at night | 14.9% to 14.6% misheard. The larger one gets the same names wrong |

## What the first versions got wrong

Worth knowing before changing `habits.py`. The score didn't show any of these.

- "a day" became "BD", which turned "once a day" into a wrong dose. A replacement only counts now if every word it writes is what the person wrote there.
- "number" and "five" were learned as things to leave out. Nothing that was said may disappear now, and no number may change.
- A deleted habit came back with a neighbour ("the blood pressure").
- With examples in the request, "75 mg" became the "30 mg" of an earlier dictation. Numbers and unusual words that sound like nothing that was heard are refused now, and the text is cleaned again without examples.

## The people

`evals/people/*.txt`: a developer, a nurse, a guitar maker, a lawyer, and someone who mixes German and English. All invented, written by hand, 954 dictations in one month. Each line has what they said and
what they wanted written. Weeks 1 to 3 are for learning. The 303 dictations of week 4 are the test, and nothing is learned from them. Two more people were written before the method was
finished and kept aside until the end.

They are tidier than real people. Every line that could show a habit does show it, and nobody changes their mind. Their voices, on the other hand, are harder to understand than most people's. Take the order of the
methods as the result, and the size of the gain with care.

## Do it again

```sh
uv run python evals/month.py HEARD.json live 0.4                      # three weeks of dictating, 40% of the mistakes corrected
uv run python evals/month.py HEARD.json test 0.4 none today habits nights
```

| File | What it does |
| --- | --- |
| `speak.py` | Gives the invented people voices, and lets a speech model hear them (makes `HEARD.json`) |
| `listen_for.py`, `hear_words.py` | Speech recognition that listens for the words a person uses |
| `two_ears.py` | Learns from where a larger speech model hears something else |
| `bystanders.py` | Do habits touch text they have nothing to do with? |
| `textedit.py`, `train.sh`, `pairs/`, `standard.py` | Trains the clean-up model a little on one person, and checks what it forgot |
| `voice.py`, `labels.py` | Trains the speech model a little on one person, and works out what was said from a correction |
| `leaks.py`, `night.py`, `speed.py` | Does anything come over from earlier dictations? What does one night decide? How long does it take? |

The training libraries (PyTorch, Transformers, PEFT) are not part of LibreWispr. `train.sh nurse 2b` puts them in a folder of their own, and trains Text Edit on one invented person with an NVIDIA card, Apple silicon or just a
processor. It has only been run on a processor so far. On this laptop's processor (Ryzen 7 7840U) the 0.8B model took 5 seconds for each dictation and round.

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
