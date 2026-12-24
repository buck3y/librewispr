Lectures and meetings that write their own notes, on your own computer.

## Which file?

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `Sotto-0.6.0-setup.exe` |
| Mac, Apple silicon, macOS 14+ | `Sotto-0.6.0-apple-silicon.dmg` |
| Mac, Intel, macOS 14+ | `Sotto-0.6.0-intel.dmg` |
| Ubuntu, Debian, Mint | `sotto_0.6.0_amd64.deb` |
| Other Linux | `Sotto-0.6.0-x86_64.AppImage` |

**These files aren't signed with a paid certificate**, so Windows and macOS will ask you to confirm. The
[install guide](https://github.com/buck3y/sotto/blob/main/docs/install.md) shows how.

## New

- **Written notes.** Record a lecture, a meeting or a long thought, and get a summary, a to-do list with the deadlines, and the topics with their key terms. A 3.4 GB model does it on your own computer, without internet, or you can use your own server.
- **Into a file, live.** Choose a folder, or run `sotto record --to notes.md`, and a Markdown file fills up while people talk. Type your own remarks in it meanwhile: they stay, and the notes follow them.
- **Slides.** Choose the window they're shown in, and each new slide is kept with its time, picture and text. Nothing else on your screen is looked at.
- **Long recordings are typed where you started them.** Stop, and the text is in your chat or terminal, like any dictation. If you've moved to another window, Sotto asks first.
- **Edit by voice without a server**, using the same new model.

[How it all works](https://github.com/buck3y/sotto/blob/main/docs/recordings.md)

## Fixed

- After a crash, the clean-up model could stay behind and keep using memory
- In a terminal, long recordings now spell your project's names right, as dictation already did

New to Sotto? [Here's everything it does](https://github.com/buck3y/sotto#readme).

## Known limits

- Wayland on GNOME and KDE is experimental. Project names in terminals work on Linux with X11 only.
- Windows and macOS were tested by automated runs on real machines: key presses, speech, pasting and installing. They haven't had
  much everyday use, so please [report](https://github.com/buck3y/sotto/issues) what's off.
- On Windows and macOS, long recordings hear your microphone but not the other side of a call.
