Notes of any window, who said what, and the same Sotto on all your computers.

## Which file?

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `Sotto-0.8.0-setup.exe` |
| Mac, Apple silicon, macOS 14+ | `Sotto-0.8.0-apple-silicon.dmg` |
| Mac, Intel, macOS 14+ | `Sotto-0.8.0-intel.dmg` |
| Ubuntu, Debian, Mint | `sotto_0.8.0_amd64.deb` |
| Other Linux | `Sotto-0.8.0-x86_64.AppImage` |

**These files aren't signed with a paid certificate**, so Windows and macOS will ask you to confirm. The
[install guide](https://github.com/buck3y/sotto/blob/main/docs/install.md) shows how.

## New

- **Take notes of a window.** Hold your key and press N, and Sotto writes down the lecture, webinar or call in front of you: what is said, the slides, and in calls your own voice too. A lavender outline shows what it's looking at, for as long as it does.
  With Shift you choose a window, a screen or an area, like in a screenshot tool. Sotto doesn't join the call, so [tell the others](https://github.com/buck3y/sotto/blob/main/docs/recordings.md#the-others-arent-told).
- **Who said what.** Conversations are split up by speaker, on your own computer. Click "Speaker 2" and type a name, and it's right in the transcript, the notes and the file. Sotto forgets the voices afterwards and recognises nobody.
- **From a call to work.** Open a recording and press **Start working on this**: your coding agent gets the notes and the full text, says what it would start with, and asks before anything that can't be undone.
- **Private recordings.** One switch, and Sotto never hands it to an agent, whatever you ask.
- **The same Sotto on all your computers.** Words, snippets, styles and, if you want, your history, through [a server you run yourself](https://github.com/buck3y/sotto/blob/main/docs/self-hosting.md). It takes about five minutes, and the server can't read any of it.
  This is new, and nobody outside the project has audited it yet.

## Better

- To-dos have the right name next to them far more often, now that Sotto knows who was talking
- **Notes without a server** are clearly better with a second model on the Models page, Qwen 3.5 9B, for computers with 16 GB of memory or more
- Long recordings can hear both sides of a call on Windows and macOS too, not only on Linux
- The documentation says what every part does with your data, and how to check it

New to Sotto? [Here's everything it does](https://github.com/buck3y/sotto#readme).

## Known limits

- **Speakers:** voices that sound alike can end up as one, and very short answers sometimes go to the wrong person.
- **Taking notes of a window on Wayland:** only the sound. Apps can't see other windows there.
- **Sync has no phone app yet,** and an older Sotto on one of your computers won't show speaker names until you update it.
- Cards for agents appear on Wayland, but the reply key doesn't work there: click **Answer**.
- Windows and macOS were tested by automated runs on real machines: key presses, speech, pasting, installing and capturing. They haven't had
  much everyday use, so please [report](https://github.com/buck3y/sotto/issues) what's off.
