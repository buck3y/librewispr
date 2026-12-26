# Choosing models

LibreWispr uses two. A **speech** model turns your voice into text, and an optional **clean-up** model turns that text into what you meant to
type. Set both on the **Models** page. Each can run on your computer, on a server you own, or through an API key.

If you just want it to work: press **Download** when you first open LibreWispr. It picks a speech model and a clean-up model that suit your computer. That's all.

## Speech

### On this computer (recommended)

At the top of the page is **Best for this computer**, and most people never need to look any further. LibreWispr finds out what your computer has and picks the model from that:

| Your computer | Speech model | Download |
| --- | --- | --- |
| A Mac with Apple silicon, or a computer with a capable graphics chip, and 16 GB of memory | **Cohere Transcribe, full size, with Cohere Nano** | 2.7 GB |
| The same with less memory, or a graphics card with less than 6 GB of its own | **Cohere Nano** | 0.5 GB |
| No capable graphics chip, and a processor with 8 threads or more | **Cohere Transcribe** | 1.0 GB |
| An older computer | **Parakeet Unified** for English, **Ribbon 1** for other European languages | 0.5 to 0.7 GB |

Cohere speaks 14 languages: Arabic, Chinese, Dutch, English, French, German, Greek, Italian, Japanese, Korean, Polish, Portuguese, Spanish and Vietnamese. If you speak one of the other 16 that LibreWispr knows, such as Swedish or
Ukrainian, it picks Ribbon 1 on every computer. For Japanese, Korean, Chinese, Arabic and Vietnamese it is always a Cohere model, because nothing else here knows them.

**Two models for one choice.** The full-size model is the most accurate, but it takes long over long pieces. So it listens while you talk, and when you have talked for more than 8 seconds, Cohere Nano hears what is left once you let go of the key. Shorter dictations
are heard by the large model, because it mishears less. Only if it wouldn't be done half a second after you let go, because the computer is busy, Nano takes over. On a computer where it takes more than 0.9 seconds for the sample below, that only goes for the first 3 seconds.
Nano is downloaded first, so you can dictate after 0.5 GB while the large one is still on its way. The two use about 3 GB of memory. If you have the large model already, the page offers to add Nano.

**What counts as capable:** any Apple silicon, a graphics card with 3 GB of memory or more, or a built-in graphics chip from about 2020 or later (Radeon 680M and newer, Intel Iris Xe and Arc). The driver is asked, through
Vulkan, in a program of its own. If it crashes or doesn't answer within 15 seconds, LibreWispr goes on as if there were no graphics chip.

### Measured, not guessed

What a computer has says only roughly how fast it is. So after a download, and once after each update, LibreWispr times the models on your computer: each hears the same recording of six seconds three times, and the fastest counts, because
other programs only ever make it slower. The recording comes with LibreWispr, is read by a computer voice, and says nothing about you. This happens in the background, when nobody has dictated for a minute and the computer isn't busy, and it stops
at once when you press the key. The times stay in the settings on this computer.

- The Models page shows the time next to each model, and marks the fastest one here and the most accurate one.
- If a sentence takes longer than a second and another model would be clearly faster, LibreWispr says so once, with a button to use that one. Nothing changes if you don't press it.
- If the graphics chip is slow or a model hears wrong words with it, the same model is tried on the processor too, and runs there from then on if that is faster or right. This is the only thing that changes by itself. After an update
  both are tried again.

### The models

| Model | Languages | Download | Word errors\* | The six seconds\*\* |
| --- | --- | --- | --- | --- |
| **Cohere Transcribe, full size** | 14 | 2.3 GB | **5.3%** | 0.5 s on the graphics chip, 3.6 s on the processor |
| **Cohere Nano** | 14 | 0.5 GB | close to the next one, which is the same model | **0.2 s** on the graphics chip, 0.7 s on the processor |
| **Cohere Transcribe** | 14 | 1.0 GB | 5.7% | 0.5 s on the processor |
| **Parakeet Unified** | English | 0.7 GB | 6.4% | 0.3 s on the processor |
| **Ribbon 1** | 25 European languages | 0.5 GB | 6.3% | 0.3 s on the processor |
| **Parakeet small** | English | 0.1 GB | 8.7% | 0.1 s on the processor |

\* On 240 real recordings from eight public test sets: meetings, earnings calls, podcasts, speeches, readings and noisy rooms. Differences of
less than about one point could be luck. Cohere Nano was compared with the full size on another set, 12 dictations: 9.5% and 8.8%.

\*\* **Measured on one computer:** a Framework 13 laptop with an AMD Ryzen processor, its built-in Radeon 780M, 30 GB of memory and GNU/Linux, with Vulkan, while other programs were running. The processor times are therefore on the high side.
No Mac, no Windows computer and no graphics card of its own has been timed by us yet. For those, the choice above is an estimate, and what LibreWispr measures on your computer decides.

How the two Cohere models on the graphics chip compare over longer stretches, on the same laptop (the middle value of several tries):

| Seconds of sound | 1 | 4 | 8 | 16 | 24 | Loading |
| --- | --- | --- | --- | --- | --- | --- |
| **Full size** | 0.24 s | 0.42 s | 0.73 s | 1.59 s | 2.24 s | 8 s |
| **Nano** | 0.07 s | 0.18 s | 0.20 s | 0.82 s | 0.98 s | 2 s |

The difference in accuracy shows in real dictation: out of 151 spoken messages, 40 had a word wrong with the full size, 59 with Cohere Transcribe and 66 with Parakeet Unified. Cohere Transcribe and Cohere Nano are the same model, prepared for the
processor and for the graphics chip. None of the Cohere models is available on Intel Macs.

While loaded, the full size uses 2.4 GB of memory, Cohere Nano 0.6 GB, the others about 1 to 1.4 GB, and the small one half that. With 16 GB of memory or more, they stay loaded. With less, a model leaves memory after half an hour without
dictation, and loads again while you start talking.

### My own server

Another computer with LibreWispr can be that server: [`librewispr serve`](serve.md) sets it up in a minute. Otherwise, any server with OpenAI's `/v1/audio/transcriptions` works. Enter its address up to and including `/v1`, for example
`http://192.168.1.20:8080/v1`, then choose the model. If the server can't be reached and you've also downloaded a built-in model,
LibreWispr uses that one, so it's worth having both on a laptop.

### API key

OpenAI and Groq work with a key. Your audio is sent to them.

## Telling speakers apart

An optional download of 83 MB that shows [who said what](recordings.md#who-said-what) in long recordings. It's NVIDIA's Nemotron 3 Diarization, and it runs on the processor next to any speech model, also when that is on a server.
An hour of sound takes it about two minutes on a Framework 13 laptop (AMD), and it uses about 400 MB of memory while a recording runs. Not available on Intel Macs.

## Clean-up

Without a clean-up model, LibreWispr still removes ums and repeated words, writes numbers, times and amounts the way you'd type them ("eighty dollars" becomes $80, in English), and fixes
[the words it knows you use](learning.md). With one, it also applies corrections ("no wait, Thursday", or "You know what? Let's order tacos"), punctuates properly, and formats lists and paths.

### On this computer (recommended)

The 2B model is suggested if there is more than 9 GB of memory, and either a capable graphics chip or a processor with 8 threads or more. Everybody else is offered the 0.8B. LibreWispr times these as well, with short sentences to tidy up.
If the 2B takes longer than a second on your computer and the 0.8B would be clearly faster, it says so once.

Choose a model and press **Download**. LibreWispr fetches the model and the engine that runs it, [llama.cpp](https://github.com/ggml-org/llama.cpp), checks both, and starts
them only while you're dictating. It uses your graphics chip if that is faster.

| Model | Download | 30 tricky dictations* | On built-in graphics | On the processor |
| --- | --- | --- | --- | --- |
| **Text Edit 2B** | 1.3 GB | 28 right | 0.6 s | 0.9 s |
| **Text Edit 0.8B** | 0.5 GB | 28 to 29 right | 0.4 s | 0.5 s |

\* The same test as [below](#how-good-does-the-clean-up-model-need-to-be), on a Framework 13 laptop (AMD).

These models were trained by [OpenWhispr](https://github.com/OpenWhispr/openwhispr) for this one job (AGPL-3.0). They tidy dictation and nothing else, so they never answer what you say,
but they can't follow your own instructions from the Style page, [edit by voice](editing.md) or write [notes](recordings.md#written-notes). The models under **Notes**, further down on the same page, do the last two and read slides, all on this computer: **Qwen 3.5 9B** (6.6 GB, better with 24 GB of memory) writes clearly better notes than **Qwen 3.5 4B** (3.4 GB, better with 16 GB). [The difference](recordings.md#written-notes). Or add a larger general model in one of the ways below. If you use your own server and it's
away, LibreWispr uses the model on this computer until it's back.

### Ollama

A free app that runs general models, for editing by voice and your own instructions.

1. Install [Ollama](https://ollama.com/download) and open it.
2. In LibreWispr, go to **Models > Clean-up > On this computer**, and press **Download** in the Ollama box.
3. Press **Use**, then **Run a test**.

The suggested model, `qwen3.5:4b`, is a 3.4 GB download. If you have a graphics card with 8 GB or more, or a Mac with 16 GB or more, a larger model
does noticeably better: run `ollama pull qwen3.5:9b` and choose it from the list.

### LM Studio

Load a model, open the **Developer** tab, and start the server. LibreWispr finds it by itself.

### llama.cpp, llama-swap, vLLM and others

Enter the address and pick the model under **My own server**. LibreWispr asks the server to turn "thinking" off. If your model thinks anyway, turn it
off on the server, because it makes every dictation slower.

With **llama-swap**, asking for a model can push another one off the graphics card. To stop dictation from doing that, set `llm_guard` in
[`config.json`](privacy.md) to the name of the model that should already be loaded. When it isn't, LibreWispr uses basic clean-up instead.

### API key

OpenAI, Anthropic, Groq and OpenRouter work with a key. The text of what you say is sent to them; your voice isn't. Pick a small, fast model.

## How good does the clean-up model need to be?

`evals/cleanup.py` runs 30 tricky dictations through your model: corrections, lists, paths, and requests it must not
answer. Results so far:

| Model | Passed | Typical time |
| --- | --- | --- |
| Qwen 4 35B-A3B on a graphics card | 30 of 30 | 0.7 s |
| Qwen 3.5 4B on a processor | 29 of 30 | 1.8 s |
| Text Edit 0.8B on a laptop processor | 29 of 30 | 0.5 s |
| Text Edit 2B on a laptop's built-in graphics | 28 of 30 | 0.6 s |

The misses are text left less tidy, such as a spoken list that stays a sentence. LibreWispr compares every answer with what you said, and falls back to basic clean-up
if the model answered a question, summarised, or made something up.

```sh
uv run python evals/cleanup.py -v
```

## It isn't working

| What you see | What to do |
| --- | --- |
| "Can't reach the speech server" | Is the server running? Does the address end in `/v1`? Try opening `ADDRESS/models` in a browser |
| "…rejected the API key" | Paste the key again. Some keys only cover certain models |
| "No usable answer" when you run a test | Check the model name. If the model "thinks" first, turn that off or choose another |
| Text arrives, but ums and corrections are still there | The clean-up model is slow or unloaded, so basic clean-up stepped in. Run a test to see how long it takes |
| "Didn't catch that" | Check the microphone in Settings, and its volume in your system's sound settings |
