<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.webp">
    <img src="docs/images/banner-light.webp" width="100%" alt="LibreWispr. Clear transcription at the press of a key. Free dictation for Windows, macOS and Linux.">
  </picture>
</p>

<p align="center">
  <b>Hold a key, talk, and clean text lands in whatever app you are using.</b><br>
  The free and open source alternative to Wispr Flow, and it can run completely on your own computer.
</p>

<p align="center">
  <a href="https://github.com/librewispr-org/librewispr-app/releases/latest"><img src="docs/images/download-windows.webp" width="180" alt="Download for Windows"></a>
  <a href="https://github.com/librewispr-org/librewispr-app/releases/latest"><img src="docs/images/download-macos.webp" width="180" alt="Download for macOS"></a>
  <a href="https://github.com/librewispr-org/librewispr-app/releases/latest"><img src="docs/images/download-linux.webp" width="180" alt="Download for Linux"></a>
</p>

<p align="center">
  <a href="https://github.com/librewispr-org/librewispr-app/releases/latest"><img src="https://img.shields.io/github/v/release/librewispr-org/librewispr-app?style=flat-square&label=latest&labelColor=1A1A1A&color=0F4A43" alt="Latest release"></a>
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

## What is LibreWispr?

LibreWispr is a free and open source alternative to Wispr Flow. It is a voice app that turns what you say into clean text, in any app, on Windows, macOS and Linux. You hold a key, talk, and let go. The ums are gone, your corrections are applied, and the text is typed wherever your cursor is.

I built LibreWispr because I believe your voice should belong to you. Most of the popular dictation apps send what you say to a company's servers. To better understand why that matters, imagine handing your diary to a stranger so they can type it up
for you. They may be fast, and they may be fantastic at it. However, they have still read your diary. With LibreWispr, the typing happens in your own room.

There is no account, no subscription, and no server of mine that hears you.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-dark.webp">
  <img src="docs/images/home-light.webp" width="100%" alt="LibreWispr's Home page. A green panel reads: Hold Right Ctrl and say it. Below it is a searchable list of today's dictations.">
</picture>

## How do I get it?

First off, download the file for your computer from the **[latest release](https://github.com/librewispr-org/librewispr-app/releases/latest)**:

| Your computer | Choose |
| --- | --- |
| Windows 10 or 11 | `LibreWispr-…-setup.exe` |
| Mac with Apple silicon, macOS 14 or later | `LibreWispr-…-apple-silicon.dmg` |
| Mac with an Intel processor, macOS 14 or later | `LibreWispr-…-intel.dmg` |
| Ubuntu, Debian, Linux Mint, Pop!_OS | `librewispr_…_amd64.deb` |
| Any other Linux | `LibreWispr-…-x86_64.AppImage` |

Second, open LibreWispr and press **Download**. Lastly, hold **Right Ctrl** (**Right Option** on a Mac) and say something.

Are you using Wispr Flow right now? Here is [how to switch in ten minutes](docs/coming-from-wispr-flow.md), and you can bring your words with you.

**Windows and macOS will show you a warning the first time.** The only reason is that the installers are not signed with a paid certificate. The [install guide](docs/install.md) shows you what to press, and how to check that your download is the real one.

## What can it do?

### It types what you meant

People do not talk the way they write, we change our minds halfway through a sentence. LibreWispr writes down where you ended up. Times, numbers and paths come out the way you would type them.

| You say | You get |
| --- | --- |
| um can you uh send me the draft by friday no wait thursday | Can you send me the draft by Thursday? |
| So the meeting is at two thirty, no, scratch that, three o'clock, in the small room. | So the meeting is at 3:00 in the small room. |
| Open slash etc slash hosts, and, um, add a line for the new server. | Open /etc/hosts and add a line for the new server |

### It works with your coding agents

If you live in the terminal, this part is for you. LibreWispr knows the names in the project you have open, so when you say "open engine dot py", you get `engine.py`. When an agent has a question or needs a yes, a small card comes up in whatever app you are in. Hold two keys, say your answer, and get back to what you were doing. One command connects them all:

```sh
librewispr connect                       # plug LibreWispr into Claude Code, Codex, Antigravity, OpenCode, Pi and more
claude "$(librewispr listen)"            # talk instead of typing the prompt
claude "$(librewispr recap)"             # closed the wrong terminal? start again with everything you said in it
```

Anything that deletes, publishes or spends still needs you to press a key, your voice alone is never enough. [Terminals and coding agents](docs/agents.md) explains all of it.

### It writes your notes for you

Record a lecture, a meeting, or a long thought, for hours if you need to. LibreWispr will write a summary, a to-do list with the deadlines, and the topics with their key terms. It can fill a Markdown file while people are still talking.
A larger model that you can download in the app does all of it on your own computer, without internet.

Is it a video, a webinar or a call? Hold the dictation key and press N. LibreWispr takes notes of that window, with its sound and its slides, and draws a gold outline around it for as long as it does.

```sh
librewispr capture Zoom --to notes.md
```

When the call is over, press **Start working on this**. LibreWispr hands the notes to the coding agent you already have open, and it tells you what it would start with. If a call should stay between you and the other person, mark it as private, and
LibreWispr will never hand it to an agent. [Long recordings and notes](docs/recordings.md) shows you how.

### It answers from what you have said

Think of a friend who sat next to you for months and remembers all of it. Hold the key for a moment, tap **?**, and ask "who has the spare key?" A small card gives you a short answer, and right below it is the exact moment it comes from. Click on it, and LibreWispr opens
that dictation, or the recording at that minute. If you changed your mind at some point, it tells you that too.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/answer-dark.webp">
  <img src="docs/images/answer-light.webp" width="100%" alt="A small dark card above the pill. The question: Who has the spare key? The answer: Mrs. Halloran has the spare key. Below it is the source, a WhatsApp message dictated on Thursday, July 23, at 8:40 AM, and the buttons Copy and Type it here.">
</picture>

All of it is searched on your own computer. If the answer is not in there, LibreWispr tells you that instead of guessing. However, it can still be wrong. With the smaller model that happened in about one out of ten questions, so have a look at the source before you rely on it.
[Ask what you've said](docs/memory.md) has all of the numbers, and shows how your agents can ask as well.

### It learns your words

Think of a new coworker who spells your name wrong once, and never again after you correct them. LibreWispr works the same way: hold the key, press J, put the word right, press Enter. Names, products and jargon usually come out right after one correction. It also picks up on unusual words you keep using, and it
can learn them from a folder of your notes if you let it. Here is [how it learns](docs/learning.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dictionary-dark.webp">
  <img src="docs/images/dictionary-light.webp" width="100%" alt="The Dictionary page, listing words added by you, learned from your corrections, learned from how you talk, and learned from your notes.">
</picture>

### It fits the app you are in

You do not talk to your boss the way you talk to your friends. LibreWispr writes full sentences in an email, keeps it relaxed in a chat, and stays exact in a terminal. You choose the style for each one.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/style-dark.webp">
  <img src="docs/images/style-light.webp" width="100%" alt="The Style page, showing the same message as Formal, Casual and very casual for personal chat apps.">
</picture>

### It follows you to your other computers

Talk to your laptop on the couch, and pick up right where you were at your desk. Your words, snippets and styles stay the same on every computer, and your history does too if you want it to. All of it goes through a small server that you run yourself, on an old
computer or a Raspberry Pi. Think of it as a storage unit where only you have the key. The landlord can see that you rented one, but not what is inside. Here is [how sync works](docs/sync.md), and [how to set up your own server](docs/self-hosting.md) in about five minutes.

### It holds on to what you said

If a dictation fails, the microphone drops out, or the computer crashes, the sound is kept so that you can try again. A small pill at the bottom of the screen tells you what is going on the entire time. Right-click it to paste your last dictation again, change the microphone, or hide it for an hour.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/pill-dark.webp">
  <img src="docs/images/pill-light.webp" width="100%" alt="The pill in five states: listening, hands-free with cancel and stop buttons, tidying up, Cancelled with an Undo button, and a warning that reads: I can't hear you. Is the microphone on?">
</picture>

### What else is in there?

- **Hands-free.** Double-tap the key and put your hands down. Tap once more to finish.
- **Long recordings.** Add Space to the key and talk for as long as you like. When you stop, the text goes where you started. Voice memos, podcasts and videos work too.
- **Editing by voice.** Select some text, hold Shift and the key, and say "make this shorter". This needs a general language model, which you can download in the app. [Editing](docs/editing.md)
- **Snippets.** Say "my calendar link" and get the link.
- **Any recording into text.** `librewispr transcribe talk.mp4` reads audio and video of any length, and it never leaves your computer.
- **Commands.** `librewispr toggle`, `record`, `paste`, `words` and more, for your own shortcuts and scripts. `librewispr help` lists them.
- **Light and dark**, following your system, and soft sounds that you can change or turn off.

## Which models does it use?

LibreWispr uses two models. The first one hears you, and the second one cleans up what it heard. Press **Download** next to each one and they run on your own computer, you do not need a graphics card. If you already have a setup that you love, Ollama, LM Studio,
your own server and API keys all work. [Choosing models](docs/models.md)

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

**Where do these numbers come from?** Speech was measured on 240 real recordings from public test sets, and everything ran on a Framework 13 laptop without a separate graphics card. I also tried 48 sentences full of names and jargon, read by computer voices.
The speech model alone (Parakeet Unified) spelled 16 of the names right, and 42 once LibreWispr had learned them. On the 240 ordinary recordings, that learning did not change anything it should have left alone.

## How does it compare to Wispr Flow?

[Wispr Flow](https://wisprflow.ai) does the same job with models in the cloud. In fairness, it is a very good app, and it does more, on more devices. LibreWispr is free, open, and works on your own computer.

| | LibreWispr | Wispr Flow |
| --- | --- | --- |
| Price | Free, all of it | Free with a weekly word limit, or $15 a month ($12 if you pay yearly) |
| Your voice is processed | On your computer, or on a server or service you choose | In Wispr's cloud |
| Without internet | Works, once the models are downloaded | Keeps the recording so you can retry later |
| Account | None | Needed |
| Source code | Open | Closed |
| Computers | Windows, macOS, Linux (Wayland is new) | Windows, macOS, Linux |
| Coding agents | You answer them by voice from any window. They can search what you have said, and pick up a closed session | Can read your meetings |
| Phones | None | **iPhone and Android** |
| Meetings | The text and written notes, made on your computer. Both sides of a call, with the speakers told apart and names that you confirm | **Both sides, with speaker names and a summary** |
| Your other computers | Words, snippets, styles and history, through your own server, which cannot read any of it | Words and snippets |
| Teams | Nothing for them | **Shared words, single sign-on, admin controls** |
| Audio and video files | Turns them into text | Not supported |

Checked on 23 December 2026. You can read [the details, with sources](docs/comparison.md). LibreWispr is an independent project and has nothing to do with Wispr.

## What happens to what I say?

With the built-in models, nothing you say leaves your computer. There are no analytics, and there is nothing to sign up for. If you choose an API key instead, your audio or text goes to that company and to nobody else. Your history stays on your computer,
and you decide how long to keep it. Here is [exactly what is kept, and where](docs/privacy.md).

You do not have to take my word for it either. All of the code is right here, so anyone can check.

## What can it not do yet?

I would rather tell you now than have you find out later:

- **Wayland on every desktop.** Support is new. It is tested on GNOME, KDE Plasma 6 and Sway. If you use something else, please tell me how it goes. [How to set it up](docs/install.md#wayland)
- **Know who somebody is.** LibreWispr tells the people in a call apart, but you say once in each recording who is who. It never recognizes anyone by their voice, and that is on purpose.
- **Phones.** There are no apps for them yet.
- **A second pair of eyes on sync.** It is new, and nobody outside of the project has checked the encryption yet. The whole design is [written down](docs/sync-protocol.md) so that anyone can.
- **A long track record.** Every release is tested automatically on all three systems. However, not many people have used it every day on Windows and macOS. If something is off, please [let me know](https://github.com/librewispr-org/librewispr-app/issues/new/choose).

## How do I build it myself?

You need [uv](https://docs.astral.sh/uv/), and then three commands:

```sh
git clone https://github.com/librewispr-org/librewispr-app && cd librewispr-app
uv sync
uv run librewispr
```

## How can I help?

Bug reports, ideas and pull requests are all welcome, and "it worked fine on my Mac" helps a ton too. [CONTRIBUTING.md](CONTRIBUTING.md) explains how the code is laid out and how to test it. If you find a security problem, please
[report it privately](SECURITY.md).

## Who made this possible?

LibreWispr stands on the work of other people, and I am very grateful for it. It does not belong to, or work with, any of these projects.

- **Speech:** [Cohere Transcribe](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano) (Apache-2.0), NVIDIA
  [Parakeet](https://huggingface.co/nvidia/parakeet-unified-en-0.6b) (NVIDIA Open Model License, CC BY 4.0) and
  [Ribbon 1](https://huggingface.co/OpenWhispr/ribbon-1) by OpenWhispr (AGPL-3.0), run with [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache-2.0)
- **Telling speakers apart:** NVIDIA [Nemotron 3 Diarization](https://huggingface.co/nvidia/Nemotron-3-Diarization) (OpenMDW 1.1), in the
  [ONNX version](https://huggingface.co/onnx-community/Nemotron-3-Diarization-ONNX) by the ONNX community
- **Clean-up:** [Text Edit](https://huggingface.co/OpenWhispr/openwhispr-text-edit-2b-GGUF) by OpenWhispr (AGPL-3.0), run with
  [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT)
- **Words, letters and shapes:** [wordfreq](https://github.com/rspeer/wordfreq) (CC BY-SA 4.0), Figtree and EB Garamond (SIL OFL), icons after
  [Lucide](https://lucide.dev) (ISC)
- **Sync:** [libsodium](https://doc.libsodium.org) (ISC) through [PyNaCl](https://pynacl.readthedocs.io) (Apache-2.0), [Segno](https://segno.readthedocs.io) (BSD) for QR codes, and the word list of
  [BIP 39](https://github.com/bitcoin/bips/blob/master/bip-0039.mediawiki) (MIT)
- **Interface:** Qt for Python (LGPL)

## What is the license?

[GPL-3.0-or-later](LICENSE). You can use it, change it and share it, as long as you pass on the same freedom.
