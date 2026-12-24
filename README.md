<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.webp">
    <img src="docs/images/banner-light.webp" width="100%" alt="LibreWispr. Clear transcription at the press of a key. Free dictation for Windows, macOS and Linux.">
  </picture>
</p>

<p align="center">
  <b>Talk, and clean text lands in whatever app you're using.</b><br>
  Free and open source. It runs on your own computer, and there's no account.
</p>

<p align="center">
  <a href="https://github.com/buck3y/librewispr/releases/latest"><img src="docs/images/download-windows.webp" width="180" alt="Download for Windows"></a>
  <a href="https://github.com/buck3y/librewispr/releases/latest"><img src="docs/images/download-macos.webp" width="180" alt="Download for macOS"></a>
  <a href="https://github.com/buck3y/librewispr/releases/latest"><img src="docs/images/download-linux.webp" width="180" alt="Download for Linux"></a>
</p>

<p align="center">
  <a href="https://github.com/buck3y/librewispr/releases/latest"><img src="https://img.shields.io/github/v/release/buck3y/librewispr?style=flat-square&label=latest&labelColor=1A1A1A&color=0F4A43" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-GPL--3.0--or--later-0F4A43?style=flat-square&labelColor=1A1A1A" alt="Licence: GPL-3.0-or-later"></a>
  <img src="https://img.shields.io/badge/for-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-0F4A43?style=flat-square&labelColor=1A1A1A" alt="For Windows, macOS and Linux">
</p>

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/images/demo-still-dark.webp">
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/images/demo-still-light.webp">
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/demo-dark.webp">
    <img src="docs/images/demo-light.webp" width="100%" alt="Animation. Someone holds Right Ctrl and says: um, can you send me the report by Friday, no wait, Thursday, end of day. They let go, and the message box reads: Can you send me the report by Thursday, end of day?">
  </picture>
  <br><sub>One real dictation, in real time. Both models are running on a laptop with no separate graphics card.</sub>
</p>

> [!NOTE]
> **LibreWispr was called Sotto until December 24, 2026.** The current download still carries the old name, so you will see Sotto in the app, in the file names below, and in the command `sotto`. The next version brings the new name, and everything you have saved stays where it is.

## Download

Everything is on the **[latest release](https://github.com/buck3y/librewispr/releases/latest)** page.

| Your computer | Choose |
| --- | --- |
| Windows 10 or 11 | `Sotto-…-setup.exe` |
| Mac with Apple silicon, macOS 14 or later | `Sotto-…-apple-silicon.dmg` |
| Mac with an Intel processor, macOS 14 or later | `Sotto-…-intel.dmg` |
| Ubuntu, Debian, Linux Mint, Pop!_OS | `sotto_…_amd64.deb` |
| Any other Linux | `Sotto-…-x86_64.AppImage` |

**Windows and macOS will show a warning** the first time, because the installers aren't signed with a paid certificate. The
[install guide](docs/install.md) shows what to press, and how to check your download.

Then open the app, download the two models it suggests, and hold **Right Ctrl** (**Right Option** on a Mac).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-dark.webp">
  <img src="docs/images/home-light.webp" width="100%" alt="LibreWispr's Home page. A green panel reads: Hold Right Ctrl and say it. Below it is a searchable list of today's dictations.">
</picture>

## What it does

### Types what you meant

Ums and false starts go. Corrections are applied. Times, numbers and paths look the way you'd type them.

| You say | You get |
| --- | --- |
| um can you uh send me the draft by friday no wait thursday | Can you send me the draft by Thursday? |
| So the meeting is at two thirty, no, scratch that, three o'clock, in the small room. | So the meeting is at 3:00 in the small room. |
| Open slash etc slash hosts, and, um, add a line for the new server. | Open /etc/hosts and add a line for the new server |

### Learns your words

Names, products and jargon usually come out right after one correction. LibreWispr also notices unusual words you keep using, and can pick them up from a folder
of your notes if you let it. [How it learns](docs/learning.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dictionary-dark.webp">
  <img src="docs/images/dictionary-light.webp" width="100%" alt="The Dictionary page, listing words added by you, learned from your corrections, learned from how you talk, and learned from your notes.">
</picture>

### Fits the app

Full sentences in an email, relaxed in a chat, exact in a terminal. You choose the style for each kind of app.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/style-dark.webp">
  <img src="docs/images/style-light.webp" width="100%" alt="The Style page, showing the same message as Formal, Casual and very casual for personal chat apps.">
</picture>

### Works with your terminal and coding agents

In a terminal, file and function names come out the way your project spells them: say "open engine dot py" and you get `engine.py`. And Claude Code, or any
agent that speaks MCP, can ask you something out loud and hear your answer.

```sh
claude mcp add sotto -- sotto mcp   # your agent can ask you questions by voice
claude "$(sotto listen)"            # talk instead of typing the prompt
claude "$(sotto recap)"             # closed the wrong terminal? start again with everything you said in it
```

[Terminals and coding agents](docs/agents.md)

### Writes the notes for you

Record a lecture, a meeting or a long thought, for hours if you like. LibreWispr writes the summary, the to-do list with its deadlines, and the topics with their key terms. It can
fill a Markdown file while people talk, and keep every slide from the one window you choose. A model on your own computer does all of it, without internet.

```sh
sotto record --to notes.md --lecture --slides Zoom
```

[Long recordings and notes](docs/recordings.md)

### Holds on to what you said

If a dictation fails, the microphone drops out or the computer crashes, the sound is kept and you can try again. A small pill at the bottom of the screen
tells you what's going on.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/pill-dark.webp">
  <img src="docs/images/pill-light.webp" width="100%" alt="The pill in five states: listening, hands-free with cancel and stop buttons, tidying up, Cancelled with an Undo button, and a warning that reads: I can't hear you. Is the microphone on?">
</picture>

### And the rest

- **Keeps up for hours.** Add Space to the key and talk for as long as you like. When you stop, the text goes where you started. Voice memos, podcasts and videos work too.
- **Hands-free.** Double-tap the key and put your hands down. Tap once more to finish.
- **Edit by voice.** Select some text, hold Shift and the key, and say "make this shorter". It needs a general language model, such as one from Ollama.
  [Editing](docs/editing.md)
- **Snippets.** Say "my calendar link" and get the link.
- **Light and dark**, following your system.
- **From the command line.** `sotto toggle`, `record`, `paste`, `transcribe FILE.wav` and more, for your own shortcuts and scripts. `sotto help` lists them.
- **Quiet sounds.** A soft note when it starts and stops listening: felt piano, water drop, wood, or none.

## Models

LibreWispr uses two: one hears you, the other tidies up. Press **Download** next to each and they run on your computer, without a graphics card.
You can also use Ollama, LM Studio, your own server or an API key. [Choosing models](docs/models.md)

| Speech model | Languages | Word errors |
| --- | --- | --- |
| Cohere Transcribe | 14 | **5.7%** |
| Ribbon 1 | 25 European | 6.3% |
| Parakeet Unified | English | 6.4% |
| Parakeet small, for older computers | English | 8.7% |

| Clean-up model | Tricky dictations it got right | Time |
| --- | --- | --- |
| Text Edit 2B | 28 of 30 | 0.6 s on built-in graphics, 0.9 s on the processor |
| Text Edit 0.8B | 29 of 30 | 0.5 s on the processor |

Speech was measured on 240 real recordings from public test sets, and everything ran on a Framework 13 laptop with no separate graphics card. We also tried 48
sentences full of names and jargon, read by computer voices: the speech model alone (Parakeet Unified) spelled 16 of the names right, and 42 once LibreWispr had learned
them. On the 240 ordinary recordings, that learning changed nothing it shouldn't have.

## LibreWispr and Wispr Flow

[Wispr Flow](https://wisprflow.ai) does the same job with models in the cloud. It does more, on more devices. LibreWispr is free and works on your own computer.

| | LibreWispr | Wispr Flow |
| --- | --- | --- |
| Price | Free, all of it | Free with a weekly word limit, or $15 a month ($12 if you pay yearly) |
| Your voice is processed | On your computer, or on a server or service you choose | In Wispr's cloud |
| Without internet | Works, once the models are downloaded | Keeps the recording so you can retry later |
| Account | None | Needed |
| Source code | Open | Closed |
| Computers | Windows, macOS, Linux (Wayland is new) | Windows, macOS, Linux |
| Coding agents | Can ask you by voice, search what you've said, and pick up a closed session | Can read your meetings |
| Phones | None | **iPhone and Android** |
| Meetings | The text and written notes, made on your computer. No speaker names. Both sides of a call on Linux only | **Both sides, with speaker names and a summary** |
| Teams | Nothing for them | **Shared words, single sign-on, admin controls** |
| Audio and video files | Turns them into text | Not supported |

Checked on 23 December 2026. [The details, with sources](docs/comparison.md). LibreWispr is an independent project and has nothing to do with Wispr.

## Privacy

No account, no analytics, and no server of ours. With the built-in models, nothing you say leaves your computer. If you choose an API key instead, your audio or text
goes to that company, and to nobody else. Your history stays on your computer, and you decide how long to keep it. [Exactly what is kept, and where](docs/privacy.md)

## What it can't do yet

- **Wayland on every desktop.** Support is new. It's tested on Sway, and experimental on GNOME 48+ and KDE Plasma 6. [How to set it up](docs/install.md#wayland)
- **The other side of a call** on Windows and macOS. There, long recordings hear only your microphone.
- **Phones.** There are no apps for them.
- **A long track record.** Every release is tested automatically on all three systems, but few people have used it every day on Windows and macOS. If something is off,
  [tell us](https://github.com/buck3y/librewispr/issues/new/choose).

## This is free software, baby

Free as in freedom, not only as in price. I believe your voice should belong to you, and so should the program that listens to it. The GNU Project calls these the [four essential freedoms](https://www.gnu.org/philosophy/free-sw.html), and it counts them from zero:

- **0. Run it** for anything you like, on as many computers as you like.
- **1. Study it, and change it.** You do not have to take my word for what it does with your voice, you can read it.
- **2. Share it** with your friends, your class or your whole company.
- **3. Improve it, and pass your version on,** so that everybody gets something out of it.

LibreWispr's code is under the [GNU General Public License](LICENSE), version 3 or later. Whoever passes it on has to pass these freedoms on too.

## Build it yourself

With [uv](https://docs.astral.sh/uv/) installed:

```sh
git clone https://github.com/buck3y/librewispr && cd librewispr
uv sync
uv run sotto
```

## Contributing

Bug reports, ideas and pull requests are all welcome, and "it worked fine on my Mac" is useful too. [CONTRIBUTING.md](CONTRIBUTING.md) explains how the code is laid out
and how to test it. Found a security problem? [Report it privately](SECURITY.md).

## Credits

LibreWispr stands on other people's work. It doesn't belong to, or work with, any of these projects.

- **Speech:** [Cohere Transcribe](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) (Apache-2.0), NVIDIA
  [Parakeet](https://huggingface.co/nvidia/parakeet-unified-en-0.6b) (NVIDIA Open Model License, CC BY 4.0) and
  [Ribbon 1](https://huggingface.co/OpenWhispr/ribbon-1) by OpenWhispr (AGPL-3.0), run with [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache-2.0)
- **Clean-up:** [Text Edit](https://huggingface.co/OpenWhispr/openwhispr-text-edit-2b-GGUF) by OpenWhispr (AGPL-3.0), run with
  [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT)
- **Words, letters and shapes:** [wordfreq](https://github.com/rspeer/wordfreq) (CC BY-SA 4.0), Figtree and EB Garamond (SIL OFL), icons after
  [Lucide](https://lucide.dev) (ISC)
- **Interface:** Qt for Python (LGPL)

## Licence

[GPL-3.0-or-later](LICENSE): use it, change it and share it, and pass on the same freedom.
