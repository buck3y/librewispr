# Choosing models

LibreWispr uses two. A **speech** model turns your voice into text, and an optional **clean-up** model turns that text into what you meant to
type. Set both on the **Models** page. Each can run on your computer, on a server you own, or through an API key.

If you just want it to work: press **Download** when you first open LibreWispr. It picks a speech model and a clean-up model that suit your computer. That's all.

## Speech

### On this computer (recommended)

Choose a model and press **Download**. It runs on the processor, so you don't need a graphics card.

| Model | Languages | Download | Word errors* | Time for a 5-second sentence** |
| --- | --- | --- | --- | --- |
| **Cohere Transcribe, full size** | 14, see below | 2.3 GB | **5.3%** | 0.4 s with a graphics chip, 0.8 to 1 s without |
| **Cohere Transcribe** | 14, see below | 954 MB | 5.7% | 0.5 s |
| **Parakeet Unified** | English | 663 MB | 6.4% | **0.2 s** |
| **Ribbon 1** | 25 European languages | 508 MB | 6.3% | 0.3 s |
| **Parakeet small** | English | 108 MB | 8.7% | 0.1 s |

\* On 240 real recordings from eight public test sets: meetings, earnings calls, podcasts, speeches, readings and noisy rooms. Differences of
less than about one point could be luck. \*\* On a Framework 13 laptop (AMD), on the processor unless it says otherwise.

- **Cohere Transcribe, full size** is the most accurate, and the difference shows in real dictation: out of 151 spoken messages, 40 had a word wrong with it, 59 with the smaller Cohere and
  66 with Parakeet Unified. Choose it on a Mac with Apple silicon, or on a computer with a graphics chip (a laptop's built-in one is enough) and 16 GB of memory. It uses about 3 GB of that while loaded.
- **Cohere Transcribe** runs well on any fairly recent processor.
- **Parakeet Unified** gives you the text the instant you let go, and suits older computers.

The other models use about 1 to 1.4 GB of memory while loaded, and the small one half that. Cohere speaks Arabic, Chinese, Dutch, English, French, German, Greek, Italian,
Japanese, Korean, Polish, Portuguese, Spanish and Vietnamese. Neither size is available on Intel Macs.

After half an hour without dictation the model leaves memory, and it loads again while you start talking.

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
[the words it knows you use](learning.md). With one, it also applies corrections ("no wait, Thursday"), punctuates properly, and formats lists and paths.

### On this computer (recommended)

Choose a model and press **Download**. LibreWispr fetches the model and the engine that runs it, [llama.cpp](https://github.com/ggml-org/llama.cpp), checks both, and starts
them only while you're dictating. It uses your graphics chip if it can, and is quick without one.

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
