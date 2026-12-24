# Sotto

Hold a key, talk, let go. Clean text lands in whatever app you're using.

Sotto is free, open-source dictation for **Windows, macOS and Linux**. Speech recognition runs on your own computer, it learns the words you use,
and nothing you say has to leave your machine.

![Home](docs/home.png)

## Download

Get the latest version from the **[releases page](https://github.com/buck3y/sotto/releases/latest)**: an installer for Windows, a DMG for Mac (Apple silicon
or Intel), and a .deb or AppImage for Linux. Then follow the [install guide](docs/install.md), because Windows and macOS ask you to confirm apps
that aren't signed with a paid certificate.

## What it does

- **Dictate anywhere.** Hold Right Ctrl (Right Option on a Mac) and talk. Double-tap to go hands-free. Esc cancels, and Undo brings it back.
- **Types what you meant.** Drops the ums, applies "no wait, Thursday", formats lists, and writes numbers and paths the way you would.
- **Edits by voice.** Select text, hold Shift and the key, and say "make this shorter" or "reply that Thursday works". [Editing](docs/editing.md)
- **Learns your words.** Names, products and jargon come out right after one correction, or sooner if you let it read your notes.
  [How it learns](docs/learning.md)
- **Records for hours.** Add Space to the key for a lecture or meeting. The text is saved as you go, and audio and video files work too.
  [Long recordings](docs/recordings.md)
- **Never loses what you said.** If a dictation fails, the microphone drops out or the computer crashes, the sound is kept and you can try again.
- **Fits the app.** Formal in email, relaxed in chat, exact in a terminal, plus your own instructions for each.
- **Your models.** Use the built-in speech models, Ollama, LM Studio, your own server, or an API key. [Choosing models](docs/models.md)
- **Private.** No account and no analytics. History stays on your computer for as long as you want. [Privacy](docs/privacy.md)

| | |
| --- | --- |
| ![Recordings](docs/recording.png) | ![Dictionary](docs/dictionary.png) |

## How good is it?

Measured, with the scripts in this repository, on a laptop without a graphics card:

- **Speech:** 5.7% word errors with Cohere Transcribe on 240 real recordings of meetings, calls, podcasts and noisy rooms.
  [All the models](docs/models.md)
- **Your words:** of 48 spoken sentences with names and jargon in them, the speech model alone spelled 16 right. With those words learned, 42. On the 240
  ordinary recordings it changed nothing it shouldn't have. (The 48 were computer voices, so treat it as a guide.)
- **Speed:** a 5-second sentence is in your text box about a second after you let go, clean-up included.

## Run from source

```sh
git clone https://github.com/buck3y/sotto && cd sotto
uv sync
uv run sotto
```

You need [uv](https://docs.astral.sh/uv/). `sotto toggle`, `record`, `paste` (the last dictation again), `cancel`, `show`, `quit` and `transcribe FILE.wav` control the running app, for your own shortcuts and scripts.

## Contributing

Bug reports and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains how the code is laid out and how to test it.

## Credits

Speech models: [Cohere Transcribe](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) (Apache-2.0) and NVIDIA
[Parakeet](https://huggingface.co/nvidia/parakeet-unified-en-0.6b) (NVIDIA Open Model License, CC BY 4.0), converted and run with
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache-2.0). Word list from [wordfreq](https://github.com/rspeer/wordfreq) (CC BY-SA 4.0). Fonts: Figtree and EB Garamond
(SIL OFL). Icons after [Lucide](https://lucide.dev) (ISC). Interface built with Qt for Python (LGPL).

## License

[GPL-3.0-or-later](LICENSE): use it, change it and share it, and pass on the same freedom. Sotto is an independent project, not affiliated with Wispr.
