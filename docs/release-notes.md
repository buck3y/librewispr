Answer your coding agents out loud, a calmer and faster Sotto, and better text without a server.

## Which file?

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `Sotto-0.7.0-setup.exe` |
| Mac, Apple silicon, macOS 14+ | `Sotto-0.7.0-apple-silicon.dmg` |
| Mac, Intel, macOS 14+ | `Sotto-0.7.0-intel.dmg` |
| Ubuntu, Debian, Mint | `sotto_0.7.0_amd64.deb` |
| Other Linux | `Sotto-0.7.0-x86_64.AppImage` |

**These files aren't signed with a paid certificate**, so Windows and macOS will ask you to confirm. The
[install guide](https://github.com/buck3y/sotto/blob/main/docs/install.md) shows how.

## New

- **Answer your agents from any window.** When Claude Code or Codex has a question or needs a yes, a small card comes up wherever you are. Hold Alt and your key (Command on a Mac), say it, and get back to work. You can also start: "api, run the tests again".
  Whatever deletes, publishes or spends always takes a key press.
- **`sotto connect`** plugs Sotto into Claude Code, Codex, Antigravity, OpenCode, Pi and more, with a small mark in each while you dictate. `sotto disconnect` takes it out again.
- **Coming from Wispr Flow?** Bring your words and snippets with you: paste a list or choose a CSV on the Dictionary page. There's [a page for the first ten minutes](https://github.com/buck3y/sotto/blob/main/docs/coming-from-wispr-flow.md).
- **The full-size Cohere Transcribe**, for Macs with Apple silicon and computers with a graphics chip. Out of 151 spoken messages 40 had a word wrong, with the smaller one 59.
- **Your models for everything else.** `sotto serve` lets other programs, and your other computers, use the models on this one.
- **Any recording into text:** `sotto transcribe talk.mp4`, for any length and nearly any format. Or choose a folder, and whatever lands in it becomes text by itself.

## Better

- **Text:** amounts, times, dates and phone numbers are written the way you'd type them, also with the small clean-up models or none. Common names of tools, such as kubectl and nginx, are spelled right more often in terminals, editors and AI chats. A number that nobody said is never typed.
- **Meeting notes** are half as long. What was decided, who does what by when, and what's still open come first.
- **Paste the last one again** from any app: Control + Command + V on a Mac, Alt + Shift + Z on Windows and Linux. If the last dictation failed, Sotto tries it again first.
- **The pill** answers in a few hundredths of a second and stays out of the way. Right-click it to paste the last dictation again, change the microphone or hide it for an hour.
- **The first run** is one download and a box to try it in.
- **Home** puts what you said first, and shows what was left out.
- **Wayland:** GNOME and KDE Plasma 6 are now tested from beginning to end, with their own permission windows.
- Recordings can show the time of day, and `sotto type` types your last dictation key by key for windows that take no paste.

## Fixed

- **Sotto could slowly fill the computer's memory.** The engine behind clean-up kept earlier dictations' prompts, up to 8 GB of them. Now it's 256 MB at most
- With a full disk, dictations weren't typed any more, and a long recording ended without a word. Now the text still arrives, and a recording stops with a message and keeps everything until then
- With a proxy set up on the computer, as many companies have, the built-in models didn't start
- Opening written notes could load a picture from the internet, if a model had put a link to one in there. Now Sotto's window loads nothing
- Written notes broke off after a tag such as `<br>`
- What was still being worked out for a recording that you had deleted could show up in the next one
- If you started a recording right after another, the first one's last slides were missing from its file
- "Nine one one" and other numbers said twice lost one, when no clean-up model was in use
- Sotto could freeze for up to 35 seconds after pasting, when the app you had copied something from was slow to answer
- On KDE with Wayland, what you had copied was lost after each dictation, and closing the shortcut window left Sotto without a key
- Sotto could crash while it was doing several things at once
- On KDE with Wayland, the button on a message, such as **Paste for me**, sometimes didn't take a click
- Now and then a dictation came out without clean-up, because the engine had dropped its connection
- Amounts could change: if you had corrected "1GB" to "1 GB" once, "8GB" became "1 GB" from then on
- What you copied soon after a paste could be replaced by what was on the clipboard before
- In xterm, the text you had highlighted last was pasted instead of the dictation
- Quitting while a large model was loading could take a minute
- A file that called itself a recording, but was really a playlist, could make Sotto open other files
- Pages were cut off in small windows

New to Sotto? [Here's everything it does](https://github.com/buck3y/sotto#readme).

## Known limits

- Cards for agents appear on Wayland, but the reply key doesn't work there: click **Answer**.
- The cards are new on Windows and macOS. Try them on something unimportant first.
- Windows and macOS were tested by automated runs on real machines: key presses, speech, pasting and installing. They haven't had
  much everyday use, so please [report](https://github.com/buck3y/sotto/issues) what's off.
- On Windows and macOS, long recordings hear your microphone but not the other side of a call.
