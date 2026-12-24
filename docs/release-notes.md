One important fix. If you use Sotto's built-in clean-up, please update.

## Which file?

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `LibreWispr-0.6.1-setup.exe` |
| Mac, Apple silicon, macOS 14+ | `LibreWispr-0.6.1-apple-silicon.dmg` |
| Mac, Intel, macOS 14+ | `LibreWispr-0.6.1-intel.dmg` |
| Ubuntu, Debian, Mint | `librewispr_0.6.1_amd64.deb` |
| Other Linux | `LibreWispr-0.6.1-x86_64.AppImage` |

**These files aren't signed with a paid certificate**, so Windows and macOS will ask you to confirm. The
[install guide](https://github.com/buck3y/sotto/blob/main/docs/install.md) shows how.

## Fixed

- **Sotto could slowly fill the computer's memory.** The engine behind the built-in clean-up kept the prompts of earlier dictations, up to 8 GB of them: about 5 GB after 150 dictations. Now it's 256 MB at most
- **Amounts could change.** If you had corrected "1GB" to "1 GB" once, "8GB" became "1 GB" from then on. Amounts are never learned as words any more, and nothing with other digits is put in their place
- Without a clean-up model, some words were taken for a stutter or an "um" and went missing: one of the ones in "nine one one", the "ER" in "taken to the ER", a word in "if we don't end war, war will end us"

Everything new in 0.6 is described [here](https://github.com/buck3y/sotto/releases/tag/v0.6.0). New to Sotto? [Here's everything it does](https://github.com/buck3y/sotto#readme).

## Known limits

- Wayland on GNOME and KDE is experimental. Project names in terminals work on Linux with X11 only.
- Windows and macOS were tested by automated runs on real machines: key presses, speech, pasting and installing. They haven't had
  much everyday use, so please [report](https://github.com/buck3y/sotto/issues) what's off.
- On Windows and macOS, long recordings hear your microphone but not the other side of a call.
