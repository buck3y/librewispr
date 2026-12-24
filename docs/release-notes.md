Clean-up is now one click. Sotto downloads a small model made for tidying dictation and runs it on your computer: no Ollama, no server, no API key, no graphics card needed.

## Which file?

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `Sotto-0.4.0-setup.exe` |
| Mac, Apple silicon, macOS 14+ | `Sotto-0.4.0-apple-silicon.dmg` |
| Mac, Intel, macOS 14+ | `Sotto-0.4.0-intel.dmg` |
| Ubuntu, Debian, Mint | `sotto_0.4.0_amd64.deb` |
| Other Linux (X11) | `Sotto-0.4.0-x86_64.AppImage` |

**These files aren't signed with a paid certificate**, so Windows and macOS will ask you to confirm. The
[install guide](https://github.com/buck3y/sotto/blob/main/docs/install.md) shows how.

## New

- **One-click clean-up.** Ums gone, corrections applied and punctuation fixed in about half a second, on an ordinary laptop. The models are by [OpenWhispr](https://github.com/OpenWhispr/openwhispr).
- **A stand-in for your server.** If you use your own server and it's away, this computer cleans up until it's back.
- **Dark mode** that follows your system, with a switch at the top of the window.
- **Ribbon 1**, a more accurate speech model for 25 European languages. It makes about 17% fewer mistakes than the Parakeet v3 it replaces.

## Fixed

- Text you had clicked on kept a faint coloured shadow
- Changing a setting could jump back to the Home page
- The faintest text was hard to read, in light and dark

New to Sotto? [Here's everything it does](https://github.com/buck3y/sotto#readme).

## Known limits

- Linux needs an X11 session. Wayland isn't supported yet.
- Windows and macOS were tested by automated runs on real machines: key presses, speech, pasting and installing. They haven't had
  much everyday use, so please [report](https://github.com/buck3y/sotto/issues) what's off.
- On Windows and macOS, long recordings hear your microphone but not the other side of a call.
