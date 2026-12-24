# 0.9

The first version under the new name. Ask LibreWispr what you've said, and get the answer with the moment it comes from.

## Sotto is now LibreWispr

Only the name has changed, and the color of the pill. An update takes the place of Sotto. Your settings, history, models, connected agents and starting at login stay as they are, and the command `sotto` goes on working next to `librewispr`.
On a Mac, delete `Sotto` from the Applications folder after the update, unless you use the install script, which does that for you.

## New

- **"Who has the spare key?"** Hold your key for a moment, tap **?**, and ask. A small card answers from everything you've dictated, recorded or told your agents, with the exact moment below it. Click it, and LibreWispr opens that dictation, or the recording at that minute. If you changed your mind along the way, it says so.
  "And who does that?" works too: a question can lean on the one before.
- **Also without the key.** The search box on Home understands questions, and `librewispr ask` answers in a terminal, by typing or out loud, even when the app isn't running.
- **For your agents:** the tool `ask_memory`. An agent can find out that you settled on Postgres in August before it asks you again. It gets the answer and the few passages behind it, never your whole history, and nothing from private recordings.
- **It stays with you.** Searching happens on your computer, and so does the answer with one of the notes models from the Models page. LibreWispr says who wrote it, next to every answer. What you delete is gone from the index at once.

- **A wrong word? Hold your key and press J.** What you said last opens on a small card. Put the word right, press Enter, and LibreWispr [has learned it](https://github.com/librewispr-org/librewispr-app/blob/main/docs/editing.md#put-the-last-one-right). On Linux
  with X11 it's also put right where you were typing, if nothing else can have happened to that text since. Everywhere else the right version is on the clipboard.
- **It learns how you like things written.** You say "blood pressure" and always make it "BP"? Turn on **Settings > Learn overnight**, and LibreWispr [goes over your corrections](https://github.com/librewispr-org/librewispr-app/blob/main/docs/learning.md#how-you-like-things-written-early-version)
  while nobody needs the computer. New habits are only kept if they help, and the Home page shows them to you. This is an early version.

## How good is it?

We asked 118 questions about half a year of a made-up person. Qwen 3.5 4B got about one in ten wrong. Qwen 3.5 9B got one wrong, and said "I can't find that" more often. So take the larger one if your computer has the memory for it, and look at the source before you rely on an answer. [All the numbers](https://github.com/librewispr-org/librewispr-app/blob/main/docs/memory.md#how-good-is-it)

## Better

- **The words are there when you let go.** With a speech model on your computer, LibreWispr now listens along at every short pause while you're still speaking, so only the end is left when you let go. On a laptop with the larger Cohere model,
  412 words were in the terminal 0.45 seconds after the key went up, the first of them after 0.08. A dictation of 3 to 18 seconds takes about 0.6 seconds instead of 1. Your words still never leave the computer for this
- **The pill in your terminal.** In Claude Code it stands in the middle under the prompt, as large as the one on your screen, and moves with your voice. Ghostty and kitty show it as a picture, other terminals as text. In the other agents, the bars in the status line move
- **Long dictations in a terminal** begin to appear the moment you let go, while the last sentence is still being heard
- **Notes of a window keep each slide once.** Subtitles, a player's buttons and a speaker in front of the slide don't make it a new one, and of a web page only the video is kept
- **Calls in Jitsi Meet:** only the shared slide is kept, without the faces beside it. In every recording, a slide now stands with the topic whose words are on it
- **Charts don't hold up the notes.** The notes model could get stuck on drawing a chart, which cost a minute and the text of that slide
- **All sound, or only this app's:** a choice on the card for taking notes, remembered for lectures and for meetings. The pictures always come from the one window you chose
- What you delete on one computer is now also overwritten in the files of your others, not only taken out
- Something you copy in LibreWispr soon after a dictation stays on the clipboard
- xterm gets the dictation, not whatever was highlighted last
- No stray space in front of a dictation in another window, or after "press enter"
- Only one card at a time stands above the pill. If an agent waits while you read an answer, a line on it says so

## Known limits

- It finds words, and other forms of them, more than meanings. A question in another language than the answer often finds nothing.
- "How often" and "list everything" are beyond it.
- A link opens the text at that moment. It doesn't play the sound.
- **On Wayland** you ask with a shortcut that your desktop lets you choose, or from the tray, Home or a terminal.
- **On a Mac,** the key is where **?** is on a US keyboard.

# 0.8

Notes of any window, who said what, and the same LibreWispr on all your computers.

## Which file?

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `LibreWispr-0.8.0-setup.exe` |
| Mac, Apple silicon, macOS 14+ | `LibreWispr-0.8.0-apple-silicon.dmg` |
| Mac, Intel, macOS 14+ | `LibreWispr-0.8.0-intel.dmg` |
| Ubuntu, Debian, Mint | `librewispr_0.8.0_amd64.deb` |
| Other Linux | `LibreWispr-0.8.0-x86_64.AppImage` |

**These files aren't signed with a paid certificate**, so Windows and macOS will ask you to confirm. The
[install guide](https://github.com/librewispr-org/librewispr-app/blob/main/docs/install.md) shows how.

## New

- **Take notes of a window.** Hold your key and press N, and LibreWispr writes down the lecture, webinar or call in front of you: what is said, the slides, and in calls your own voice too. A gold outline shows what it's looking at, for as long as it does.
  With Shift you choose a window, a screen or an area, like in a screenshot tool. LibreWispr doesn't join the call, so [tell the others](https://github.com/librewispr-org/librewispr-app/blob/main/docs/recordings.md#the-others-arent-told).
- **Who said what.** Conversations are split up by speaker, on your own computer. Click "Speaker 2" and type a name, and it's right in the transcript, the notes and the file. LibreWispr forgets the voices afterwards and recognises nobody.
- **From a call to work.** Open a recording and press **Start working on this**: your coding agent gets the notes and the full text, says what it would start with, and asks before anything that can't be undone.
- **Private recordings.** One switch, and LibreWispr never hands it to an agent, whatever you ask.
- **The same LibreWispr on all your computers.** Words, snippets, styles and, if you want, your history, through [a server you run yourself](https://github.com/librewispr-org/librewispr-app/blob/main/docs/self-hosting.md). It takes about five minutes, and the server can't read any of it.
  This is new, and nobody outside the project has audited it yet.

## Better

- To-dos have the right name next to them far more often, now that LibreWispr knows who was talking
- **Notes without a server** are clearly better with a second model on the Models page, Qwen 3.5 9B, for computers with 16 GB of memory or more
- Long recordings can hear both sides of a call on Windows and macOS too, not only on Linux
- The documentation says what every part does with your data, and how to check it

New to LibreWispr? [Here's everything it does](https://github.com/librewispr-org/librewispr-app#readme).

## Known limits

- **Speakers:** voices that sound alike can end up as one, and very short answers sometimes go to the wrong person.
- **Taking notes of a window on Wayland:** only the sound. Apps can't see other windows there.
- **Sync has no phone app yet,** and an older LibreWispr on one of your computers won't show speaker names until you update it.
- Cards for agents appear on Wayland, but the reply key doesn't work there: click **Answer**.
- Windows and macOS were tested by automated runs on real machines: key presses, speech, pasting, installing and capturing. They haven't had
  much everyday use, so please [report](https://github.com/librewispr-org/librewispr-app/issues) what's off.
