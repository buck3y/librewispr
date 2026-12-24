Hold a key, talk, let go, and clean text lands in whatever app you're using. This is the first version with installers, and the first for
Windows and macOS.

## Which file?

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `Sotto-0.2.0-setup.exe` |
| Mac, Apple silicon | `Sotto-0.2.0-apple-silicon.dmg` |
| Mac, Intel | `Sotto-0.2.0-intel.dmg` |
| Ubuntu, Debian, Mint | `sotto_0.2.0_amd64.deb` |
| Other Linux (X11) | `Sotto-0.2.0-x86_64.AppImage` |

**These files aren't signed with a paid certificate**, so Windows and macOS will ask you to confirm. The
[install guide](https://github.com/buck3y/sotto/blob/main/docs/install.md) shows how.

## New

- **Works without a server.** Speech recognition is built in. Choose Cohere Transcribe for accuracy or Parakeet for speed.
- **Learns your words** from your corrections, the way you talk, and your notes if you want.
- **Long recordings.** Press the dictation key plus Space, talk for hours, and keep the text.
- **Windows and macOS**, with the same features as Linux.
- **A Models page** that helps you set up Ollama, LM Studio, your own server or an API key.
- **History for as long as you want**, from one day to forever.

## Fixed

- Pasting into Ghostty and other GTK apps
- Two quick dictations could overwrite each other

## Known limits

- Linux needs an X11 session. Wayland isn't supported yet.
- Windows and macOS were tested by automated runs on real machines: key presses, speech, pasting and installing. They haven't had
  much everyday use, so please [report](https://github.com/buck3y/sotto/issues) what's off.
- Long recordings hear your microphone, not the other side of a call.
