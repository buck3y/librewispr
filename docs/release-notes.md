Dictation that knows your project, and agents you can talk to. Clean-up is now one click, too.

## Which file?

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `Sotto-0.5.0-setup.exe` |
| Mac, Apple silicon, macOS 14+ | `Sotto-0.5.0-apple-silicon.dmg` |
| Mac, Intel, macOS 14+ | `Sotto-0.5.0-intel.dmg` |
| Ubuntu, Debian, Mint | `sotto_0.5.0_amd64.deb` |
| Other Linux (X11) | `Sotto-0.5.0-x86_64.AppImage` |

**These files aren't signed with a paid certificate**, so Windows and macOS will ask you to confirm. The
[install guide](https://github.com/buck3y/sotto/blob/main/docs/install.md) shows how.

## New

- **Made for terminals and coding agents.** In a terminal, "engine dot py" comes out as `engine.py` and "the read selection function" as `read_selection`, because Sotto knows the open project's names. Agents such as Claude Code can
  ask you a question that you answer out loud, and `claude "$(sotto listen)"` turns speech into any command's input. [How it works](https://github.com/buck3y/sotto/blob/main/docs/agents.md)
- **Pick up where you left off.** If a terminal closes or crashes, `claude "$(sotto recap)"` starts a new session with everything you said in the old one.
- **One-click clean-up.** A small model tidies your dictation on your own computer in about half a second: no Ollama, server, API key or graphics card. By [OpenWhispr](https://github.com/OpenWhispr/openwhispr).
- **Softer sounds**, made to be heard hundreds of times a day, with three to choose from.
- **Dark mode** that follows your system, with a switch at the top of the window.
- **A better pill for long recordings**, with the sound level, time, pause and stop. When you stop, it can paste all of the text.
- **Wayland**, tested on Sway and experimental on GNOME and KDE.
- **Ribbon 1**, a more accurate speech model for 25 European languages.
- **A stand-in for your server.** If it's away, this computer cleans up until it's back.

## Fixed

- Trying a failed dictation again, or undoing a cancel, could lose most of it if it was several minutes long
- Basic clean-up removed real words in languages other than English
- On Windows, choosing a microphone could fail
- Text you had clicked on kept a faint coloured shadow, and changing a setting could jump back to the Home page
- Faint text is easier to read, in light and dark

New to Sotto? [Here's everything it does](https://github.com/buck3y/sotto#readme).

## Known limits

- Wayland on GNOME and KDE is experimental. Project names in terminals work on Linux with X11 only.
- Windows and macOS were tested by automated runs on real machines: key presses, speech, pasting and installing. They haven't had
  much everyday use, so please [report](https://github.com/buck3y/sotto/issues) what's off.
- On Windows and macOS, long recordings hear your microphone but not the other side of a call.
