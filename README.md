<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.webp">
    <img src="docs/images/banner-light.webp" width="100%" alt="LibreWispr. Clear transcription at the press of a key. Free dictation for Windows, macOS and Linux.">
  </picture>
</p>

<p align="center">
  <b>LibreWispr is free software for dictation.</b><br>
  Hold a key and speak, and your words are typed into the application you are using. Speech is recognized on your own computer.
</p>

<p align="center">
  <a href="https://github.com/librewispr-org/librewispr-app/releases/latest"><img src="docs/images/download-windows.webp" width="180" alt="Download for Windows"></a>
  <a href="https://github.com/librewispr-org/librewispr-app/releases/latest"><img src="docs/images/download-macos.webp" width="180" alt="Download for macOS"></a>
  <a href="https://github.com/librewispr-org/librewispr-app/releases/latest"><img src="docs/images/download-linux.webp" width="180" alt="Download for Linux"></a>
</p>

<p align="center">
  <a href="https://github.com/librewispr-org/librewispr-app/releases/latest"><img src="https://img.shields.io/github/v/release/librewispr-org/librewispr-app?style=flat-square&label=latest&labelColor=1A1A1A&color=0F4A43" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-0F4A43?style=flat-square&labelColor=1A1A1A" alt="License: GPL-3.0-or-later"></a>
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
> **LibreWispr was called Sotto until December 24, 2026.** An update replaces Sotto and keeps your settings, history and models. The command `sotto` still works.

## Download

The installers are on the **[latest release](https://github.com/librewispr-org/librewispr-app/releases/latest)** page.

| Your computer | Choose |
| --- | --- |
| Windows 10 or 11 | `LibreWispr-…-setup.exe` |
| Mac with Apple silicon, macOS 14 or later | `LibreWispr-…-apple-silicon.dmg` |
| Mac with an Intel processor, macOS 14 or later | `LibreWispr-…-intel.dmg` |
| Ubuntu, Debian, Linux Mint, Pop!_OS | `librewispr_…_amd64.deb` |
| Other GNU/Linux systems | `LibreWispr-…-x86_64.AppImage` |

Windows and macOS show a warning at first launch, because the installers are not signed with a commercial certificate. The
[installation guide](docs/install.md) explains how to proceed and how to verify your download. [Code signing policy](docs/code-signing.md)

On GNU/Linux and macOS, the terminal can be used instead. [The script](packaging/install.sh) downloads the right file, verifies it and installs it in your home folder:

```sh
curl -fsSL https://raw.githubusercontent.com/librewispr-org/librewispr-app/main/packaging/install.sh | sh
```

After installation, open the application, download the two suggested models, and hold **Right Ctrl** (**Right Option** on a Mac) to dictate. If you are using Wispr Flow, [this page](docs/coming-from-wispr-flow.md) describes how to switch and take your words with you.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-dark.webp">
  <img src="docs/images/home-light.webp" width="100%" alt="LibreWispr's Home page. A green panel reads: Hold Right Ctrl and say it. Below it is a searchable list of today's dictations.">
</picture>

## What is free software?

Free software respects the freedom of the people who use it. It is a matter of liberty, not price. As a user of LibreWispr, you have the [four essential freedoms](https://www.gnu.org/philosophy/free-sw.html), as defined by the GNU Project:

- **Freedom 0:** Run the program as you wish, for any purpose.
- **Freedom 1:** Study how the program works, and change it to suit your needs.
- **Freedom 2:** Redistribute copies, so that you can help others.
- **Freedom 3:** Distribute your modified versions, so that the whole community can benefit.

A dictation program hears what you say. With a proprietary service, you have to trust the company that runs it. With free software, anyone can read the source code and verify what the program does with your voice.

LibreWispr is released under the [GNU General Public License](LICENSE), version 3 or later. The speech and language models are separate downloads with [licenses of their own](#credits).

## Features

### Dictation

LibreWispr removes filler words, applies the corrections you make while speaking, and formats times, numbers and file paths.

| Spoken | Written |
| --- | --- |
| um can you uh send me the draft by friday no wait thursday | Can you send me the draft by Thursday? |
| So the meeting is at two thirty, no, scratch that, three o'clock, in the small room. | So the meeting is at 3:00 in the small room. |
| Open slash etc slash hosts, and, um, add a line for the new server. | Open /etc/hosts and add a line for the new server |

### Notes from calls and lectures

Hold the dictation key and press N, and LibreWispr takes notes of the window in front of you: it transcribes what is said, keeps the slides that are shown, and writes a summary with the decisions, the tasks and the open questions. A colored outline marks the window for as long as notes are being taken. The speakers are told apart, and you assign their names. The summary is written by a model on your own computer.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/capture-dark.webp">
  <img src="docs/images/capture-light.webp" width="100%" alt="A call in Jitsi Meet in which a slide is shared, with a gold outline around the window. A label at its top edge says that LibreWispr is taking notes.">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/notes-dark.webp">
  <img src="docs/images/notes-light.webp" width="100%" alt="The notes of that call: a title, a summary, what was decided, what there is to do, and what is still open.">
</picture>
<sub>A real call in Jitsi Meet, staged for these pictures. [How they were made, and credits](https://librewispr.org/credits.html)</sub>

LibreWispr does not join the call, and the other participants are not informed. Ask them first: in many places the law requires it. [Documentation: recordings](docs/recordings.md)

### Questions about your own words

You can ask about anything you have dictated or recorded. The answer is shown with the passage it is based on. The search runs on your computer. Answers can be wrong: in our test, that was one in ten with the smaller model, and one in a hundred with the larger one. [Documentation: memory](docs/memory.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/answer-dark.webp">
  <img src="docs/images/answer-light.webp" width="100%" alt="A small dark card above the pill. The question: Who has the spare key? The answer: Mrs. Halloran has the spare key. Below it is the source, a WhatsApp message dictated on Thursday, July 23, at 8:40 AM, and the buttons Copy and Type it here.">
</picture>

### Terminals and coding agents

In a terminal, LibreWispr recognizes the names of files and functions in your project: "open engine dot py" is written as `open engine.py`. When a coding agent has a question or needs permission, a card appears in whatever application you are using, and you answer by voice. Anything that deletes, publishes or spends must be allowed by hand.

```sh
librewispr connect                  # connect Claude Code, Codex, Antigravity, OpenCode, Pi and others
claude "$(librewispr listen)"       # dictate a prompt
claude "$(librewispr recap)"        # continue an earlier session with what you said in it
```

`librewispr connect` shows every change before it is made, and `librewispr disconnect` takes them back. [Documentation: agents](docs/agents.md)

### Personal vocabulary

Names and technical terms are usually recognized after a single correction: hold the key, press J, and correct the word. LibreWispr also learns unusual words that you use often and, with your permission, words from a folder of your notes. [How learning works](docs/learning.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dictionary-dark.webp">
  <img src="docs/images/dictionary-light.webp" width="100%" alt="The Dictionary page, listing words added by you, learned from your corrections, learned from how you talk, and learned from your notes.">
</picture>

### Writing styles

You can choose a style for each kind of application, for example formal in email and casual in chat.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/style-dark.webp">
  <img src="docs/images/style-light.webp" width="100%" alt="The Style page, showing the same message as Formal, Casual and very casual for personal chat apps.">
</picture>

### Several computers

Vocabulary, snippets, styles and, if you want, the history can be kept the same on all of your computers through [a server that you run yourself](docs/self-hosting.md). The data is encrypted before it leaves your computer, and the server cannot read it. [Documentation: synchronization](docs/sync.md)

### Reliability

If a dictation fails, the microphone is disconnected or the computer crashes, the recording is kept and can be transcribed again. A small indicator at the bottom of the screen shows the current state.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/pill-dark.webp">
  <img src="docs/images/pill-light.webp" width="100%" alt="The pill in five states: listening, hands-free with cancel and stop buttons, tidying up, Cancelled with an Undo button, and a warning that reads: I can't hear you. Is the microphone on?">
</picture>

### Further features

- **Long recordings.** Press Space together with the key to record for as long as you like. Voice memos, podcasts and videos can be transcribed as well.
- **Hands-free dictation.** Tap the key twice to start and once to stop.
- **Putting the indicator away.** Hold the key and press H, and it drops out of sight until you dictate. One tap on the key gets it back.
- **Editing by voice.** Select text, hold Shift and the key, and say what should be changed. This requires a general language model, which can be downloaded in the application. [Editing](docs/editing.md)
- **Snippets.** A short phrase such as "my calendar link" is replaced by a text of your choice.
- **Light and dark themes** that follow the system setting.
- **Command line.** `librewispr toggle`, `record`, `paste`, `transcribe FILE` and others. `librewispr help` lists all commands.
- **Sounds.** Optional sounds mark the start and the end of a dictation.

## Models

LibreWispr uses two models: one for speech recognition and one for clean-up. Both run on your computer and do not require a graphics card.
Ollama, LM Studio, your own server or an API key can be used instead. [Choosing models](docs/models.md)

| Speech model | Languages | Word errors |
| --- | --- | --- |
| Cohere Transcribe, full size | 14 | **5.3%** |
| Cohere Transcribe | 14 | 5.7% |
| Ribbon 1 | 25 European | 6.3% |
| Parakeet Unified | English | 6.4% |
| Parakeet small, for older computers | English | 8.7% |

| Clean-up model | Tricky dictations it got right | Time |
| --- | --- | --- |
| Text Edit 2B | 28 of 30 | 0.6 s on built-in graphics, 0.9 s on the processor |
| Text Edit 0.8B | 29 of 30 | 0.5 s on the processor |

Speech was measured on 240 real recordings from public test sets, and everything ran on a Framework 13 laptop with no separate graphics card. We also tried 48
sentences full of names and jargon, read by computer voices: the speech model alone (Parakeet Unified) spelled 16 of the names right, and 42 once LibreWispr had learned
them. On the 240 ordinary recordings, learning caused no wrong changes.

## Comparison with Wispr Flow

[Wispr Flow](https://wisprflow.ai) is a proprietary service that processes speech in the cloud. It has more features, and applications for mobile devices. LibreWispr is free software that runs on your own computer.

| | LibreWispr | Wispr Flow |
| --- | --- | --- |
| License | Free software, GNU GPL | Proprietary |
| Price | No charge | No charge up to a weekly word limit, then $15 a month, or $12 when paid yearly |
| Your voice is processed | On your computer, or on a server or service you choose | In Wispr's cloud |
| Without internet | Works, once the models are downloaded | Keeps the recording so you can retry later |
| Account | None | Needed |
| Computers | Windows, macOS, Linux (Wayland is new) | Windows, macOS, Linux |
| Coding agents | You answer them by voice from any window. They can search what you have said, and pick up a closed session | Can read your meetings |
| Phones | None | **iPhone and Android** |
| Meetings | The text and written notes, made on your computer. Both sides of a call, with the speakers told apart and names that you confirm | **Both sides, with speaker names and a summary** |
| Several computers | Words, snippets, styles and history, through your own server, which cannot read any of it | Words and snippets |
| Teams | Nothing for them | **Shared words, single sign-on, admin controls** |
| Audio and video files | Turns them into text | Not supported |

Checked on 23 December 2026. [The details, with sources](docs/comparison.md). LibreWispr is an independent project. It is not affiliated with Wispr, the company behind Wispr Flow, or with the GNU Project.

## Privacy

LibreWispr has no accounts, no analytics and no servers of its own. With the built-in models, nothing you say leaves your computer. If you use an API key instead, your audio or
text is sent to the provider you choose, and to no one else. The history is stored on your computer, and you decide how long it is kept. [What is stored, and where](docs/privacy.md)

## Current limitations

- **Wayland.** Support is new. It is tested on GNOME, KDE Plasma 6 and Sway. Other desktops may need additional configuration. [Configuration](docs/install.md#wayland)
- **Speaker names.** LibreWispr distinguishes the speakers in a recording. You assign their names yourself.
- **Synchronization.** It is new, and nobody outside the project has reviewed the encryption yet. [The design is documented](docs/sync-protocol.md)
- **Mobile devices.** There are no applications for phones or tablets.
- **Maturity.** Releases are tested automatically on all three systems, but there is little experience yet with daily use on Windows and macOS. Please
  [report problems](https://github.com/librewispr-org/librewispr-app/issues/new/choose).

## Building from source

With [uv](https://docs.astral.sh/uv/) installed:

```sh
git clone https://github.com/librewispr-org/librewispr-app && cd librewispr-app
uv sync
uv run librewispr
```

## Contributing

Bug reports, suggestions and pull requests are welcome, as are reports of successful use on Windows and macOS. [CONTRIBUTING.md](CONTRIBUTING.md) describes the structure of
the code and how to test it. Please [report security problems privately](SECURITY.md).

## Credits

LibreWispr is built on the work of others. It is not affiliated with any of these projects.

- **Speech:** [Cohere Transcribe](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) (Apache-2.0), NVIDIA
  [Parakeet](https://huggingface.co/nvidia/parakeet-unified-en-0.6b) (NVIDIA Open Model License, CC BY 4.0) and
  [Ribbon 1](https://huggingface.co/OpenWhispr/ribbon-1) by OpenWhispr (AGPL-3.0), run with [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache-2.0)
- **Distinguishing speakers:** NVIDIA [Nemotron 3 Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization) (OpenMDW 1.1), in the
  [ONNX version](https://huggingface.co/onnx-community/Nemotron-3-Diarization-ONNX) by the ONNX community
- **Clean-up:** [Text Edit](https://huggingface.co/OpenWhispr/openwhispr-text-edit-2b-GGUF) by OpenWhispr (AGPL-3.0), run with
  [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT)
- **Words, letters and shapes:** [wordfreq](https://github.com/rspeer/wordfreq) (CC BY-SA 4.0), Figtree and EB Garamond (SIL OFL), icons after
  [Lucide](https://lucide.dev) (ISC)
- **Synchronization:** [libsodium](https://doc.libsodium.org) (ISC) through [PyNaCl](https://pynacl.readthedocs.io) (Apache-2.0), [Segno](https://segno.readthedocs.io) (BSD) for QR codes, and the word list of
  [BIP 39](https://github.com/bitcoin/bips/blob/master/bip-0039.mediawiki) (MIT)
- **Interface:** Qt for Python (LGPL)

## License

LibreWispr is free software: you can redistribute it and/or modify it under the terms of the [GNU General Public License](LICENSE) as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.
