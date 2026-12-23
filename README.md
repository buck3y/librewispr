# Sotto

Hold a key, talk, let go. Clean text lands in whatever app you're using. Speech recognition and clean-up
run on your own server, so nothing you say leaves your network.

![Home](docs/home.png)

- **Hold to talk** in any app, or double-tap to go hands-free. Esc cancels, and Undo brings it back.
- **Cleans up as it types**: drops filler words, applies "no wait, Thursday", formats lists, numbers and paths.
- **Dictionary** for names and jargon, **snippets** for things you say often, and a **style** per kind of app.
- **Private**: text history stays in a local SQLite file (or off), and recordings are never saved.
- **Degrades gracefully**: if the clean-up model is busy or unloaded you get basic clean-up; if the server is
  unreachable, an optional local command takes over.

## Requirements

- Linux on X11. (Wayland doesn't let apps watch a global key or paste for you, so it isn't supported yet.)
- `parecord` (package `pulseaudio-utils`) and [uv](https://docs.astral.sh/uv/).
- A server with an OpenAI-compatible API: `/v1/audio/transcriptions` for speech (Parakeet TDT works very well)
  and `/v1/chat/completions` for clean-up (a small, fast, non-reasoning model). One
  [llama-swap](https://github.com/mostlygeek/llama-swap) instance can serve both.

## Run

```sh
git clone https://github.com/buck3y/sotto && cd sotto
uv sync
uv run sotto            # opens the window; set your server under Settings
uv run sotto install    # adds it to the applications menu
```

`sotto toggle`, `cancel`, `show` and `quit` control the running app, for your own shortcuts and scripts.

## Settings that aren't in the window

`~/.config/sotto/config.json`:

| Key | What it does |
| --- | --- |
| `api_key` | A key, `$ENV_VAR`, or `!command` that prints it |
| `llm_guard` | With llama-swap, only clean up while this model is already loaded, so dictating never swaps models |
| `offline_command` | Transcribes `{wav}` to stdout when the server is unreachable, e.g. `whisper-cli -m model.bin -f {wav} -nt -np` |
| `mic_command` | Replaces the recorder; must write 16 kHz mono s16le PCM to stdout |

## How it stays fast

Audio is held in memory and cut at natural pauses, so a long dictation is transcribed and cleaned while you are
still talking and only the last stretch is left when you let go. The model's output is checked against
what you said; if it answered, summarised or invented something, Sotto uses the plain transcript instead.

## Develop

```sh
uv run pytest                                              # rules, prompt helpers, storage
uv run python evals/cleanup.py -v                          # the clean-up prompt against your model
tests/tools/e2e.sh short.pcm long.pcm                      # real key events and paste, on hidden displays (needs Xephyr, metacity, xclip, ImageMagick; Ghostty for the terminal test)
tests/tools/nested.sh .venv/bin/python tests/tools/shots.py out/   # screenshots of every page
```

`SOTTO_DEBUG=1` prints state changes and timings, never your text.

## Credits

Fonts: Figtree and EB Garamond (SIL OFL, licences in `sotto/ui/fonts`). Icons after Lucide (ISC). Built with Qt for Python (LGPL).

## License

[GPL-3.0-or-later](LICENSE). The bundled fonts keep their own licence (SIL OFL). Sotto is an independent project, not affiliated with Wispr.
