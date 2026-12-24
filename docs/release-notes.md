Hold a key, talk, let go, and clean text lands in whatever app you're using. Sotto is free, runs on your own computer, and this is its first release with
installers for Windows, macOS and Linux.

## Which file?

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `Sotto-0.3.1-setup.exe` |
| Mac, Apple silicon, macOS 14+ | `Sotto-0.3.1-apple-silicon.dmg` |
| Mac, Intel, macOS 14+ | `Sotto-0.3.1-intel.dmg` |
| Ubuntu, Debian, Mint | `sotto_0.3.1_amd64.deb` |
| Other Linux (X11) | `Sotto-0.3.1-x86_64.AppImage` |

**These files aren't signed with a paid certificate**, so Windows and macOS will ask you to confirm. The
[install guide](https://github.com/buck3y/sotto/blob/main/docs/install.md) shows how.

## What it does

- **Dictate in any app**, with speech recognition built in. Nothing you say has to leave your computer.
- **Types what you meant:** no ums, corrections applied, lists formatted. Use Ollama, LM Studio, your own server or an API key for this part.
- **Learns your names and jargon** from your corrections and the way you talk.
- **Records for hours** and saves the text as you go.
- **Edit by voice.** "Make this shorter", "turn this into bullets", "reply that Thursday works". [How it works](https://github.com/buck3y/sotto/blob/main/docs/editing.md)
- **Transcribe files.** Voice memos, Zoom recordings, podcasts and videos.
- **Record both sides of a call** on Linux.
- **Nothing gets lost.** If a dictation fails, the microphone drops out or the computer crashes, what you said is kept, with a button to try again.
- **A warning when it can't hear you**, instead of finding out at the end.
- **Paste your last dictation again** from the tray, or with `sotto paste`.
- **Your own instructions** for each kind of app, on the Style page.
- **Say "press enter"** to send a message. Off until you turn it on.

## Known limits

- Linux needs an X11 session. Wayland isn't supported yet.
- Windows and macOS were tested by automated runs on real machines: key presses, speech, pasting and installing. They haven't had
  much everyday use, so please [report](https://github.com/buck3y/sotto/issues) what's off.
- On Windows and macOS, long recordings hear your microphone but not the other side of a call.
