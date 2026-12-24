# Choosing models

Sotto uses two. A **speech** model turns your voice into text, and an optional **clean-up** model turns that text into what you meant to
type. Set both on the **Models** page. Each can run on your computer, on a server you own, or through an API key.

If you just want it to work: download the speech model Sotto suggests, then install Ollama for clean-up.

## Speech

### On this computer (recommended)

Choose a model and press **Download**. It runs on the processor, so you don't need a graphics card.

| Model | Languages | Download | Word errors* | Time for a 5-second sentence** |
| --- | --- | --- | --- | --- |
| **Cohere Transcribe** | 14, see below | 954 MB | **5.7%** | 0.5 s |
| **Parakeet Unified** | English | 663 MB | 6.4% | **0.2 s** |
| **Parakeet v3** | 25 European languages | 672 MB | 7.6% | 0.2 s |
| **Parakeet small** | English | 108 MB | 8.7% | 0.1 s |

\* On 240 real recordings from eight public test sets: meetings, earnings calls, podcasts, speeches, readings and noisy rooms. Cohere's
lead over Parakeet v3 is solid at that size; its lead over Parakeet Unified is likely, not certain. \*\* On a Framework 13 laptop (AMD),
processor only.

Choose **Cohere** for accuracy, or **Parakeet Unified** if you want text the instant you let go, or have an older computer. The first three use
about 1 to 1.4 GB of memory while loaded, and the small one half that. Cohere speaks Arabic, Chinese, Dutch, English, French, German, Greek, Italian,
Japanese, Korean, Polish, Portuguese, Spanish and Vietnamese. It isn't available on Intel Macs.

After half an hour without dictation the model leaves memory, and it loads again while you start talking.

### My own server

Any server with OpenAI's `/v1/audio/transcriptions`. Enter its address up to and including `/v1`, for example
`http://192.168.1.20:8080/v1`, then choose the model. If the server can't be reached and you've also downloaded a built-in model,
Sotto uses that one, so it's worth having both on a laptop.

### API key

OpenAI and Groq work with a key. Your audio is sent to them.

## Clean-up

Without a clean-up model, Sotto still removes ums and repeated words and fixes [the words it knows you use](learning.md). With one, it also applies corrections ("no
wait, Thursday"), punctuates properly, formats lists, and writes numbers and paths the way you'd type them.

### Ollama

1. Install [Ollama](https://ollama.com/download) and open it.
2. In Sotto, go to **Models > Clean-up > On this computer**, and press **Download** next to the suggested model.
3. Press **Use**, then **Run a test**.

The suggested model, `qwen3.5:4b`, is a 3.4 GB download. If you have a graphics card with 8 GB or more, or a Mac with 16 GB or more, a larger model
does noticeably better: run `ollama pull qwen3.5:9b` and choose it from the list.

### LM Studio

Load a model, open the **Developer** tab, and start the server. Sotto finds it by itself.

### llama.cpp, llama-swap, vLLM and others

Enter the address and pick the model under **My own server**. Sotto asks the server to turn "thinking" off. If your model thinks anyway, turn it
off on the server, because it makes every dictation slower.

With **llama-swap**, asking for a model can push another one off the graphics card. To stop dictation from doing that, set `llm_guard` in
[`config.json`](privacy.md) to the name of the model that should already be loaded. When it isn't, Sotto uses basic clean-up instead.

### API key

OpenAI, Anthropic, Groq and OpenRouter work with a key. The text of what you say is sent to them; your voice isn't. Pick a small, fast model.

## How good does the clean-up model need to be?

`evals/cleanup.py` runs 30 tricky dictations through your model: corrections, lists, paths, and requests it must not
answer. Results so far:

| Model | Passed | Typical time |
| --- | --- | --- |
| Qwen 4 35B-A3B on a graphics card | 30 of 30 | 0.7 s |
| Qwen 3.5 4B on a processor | 29 of 30 | 1.8 s |

The small model's misses are text it leaves less tidy. Sotto compares every answer with what you said, and falls back to basic clean-up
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
