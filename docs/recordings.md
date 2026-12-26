# Long recordings

For lectures, meetings, interviews, or thinking out loud. Press the dictation key **plus Space** (Right Ctrl + Space, or
Right Option + Space on a Mac) to start, and the same again to stop. You can also use the Recordings page, the tray icon,
or `librewispr record`.

While it runs, the pill at the bottom of the screen shows the sound level and the time, with buttons to pause and stop.

When you stop, the text is typed into the window you started in, just like a normal dictation, and it's saved on the Recordings page too. If another window is in front by then,
the recording ran for more than half an hour, or it's being written to a file, nothing is typed by itself: press **Paste it** on the pill if you want it where your cursor is.
You can turn this off in Settings. On Wayland, LibreWispr can't tell which window is in front, so there it always asks.

- **It keeps up as you go.** Speech is cut at natural pauses and turned into text a few seconds later, with the time next to each
  paragraph. There is no length limit.
- **Real times, if you want them.** Turn on **Options > Show the time of day** and it says 2:05 PM instead of 0:47, pauses included. Useful for logs, incidents and minutes.
- **It's hard to lose.** Each piece of audio is saved to disk before it is transcribed. If LibreWispr or the computer
  stops, or your speech server goes away, the rest is transcribed next time. If the disk fills up, the recording ends there and LibreWispr says so, and what was said until then is safe.
- **You can keep working.** Close the window, or dictate into other apps while it runs.
- **The computer won't fall asleep by itself** while recording. Closing a laptop's lid still suspends it.
- **Audio is deleted** once it's text, unless you turn on "Keep the sound of long recordings" (about 115 MB an hour).

## Take notes of a window

A lecture video, a Zoom call, a webinar: one move turns it into a transcript and notes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/capture-dark.webp">
  <img src="images/capture-light.webp" width="100%" alt="A call in Jitsi Meet in which a slide is shared, with a thin gold outline around the window. A label at its top edge says that LibreWispr is taking notes, and for how long. Next to it is a button: Change.">
</picture>

<sub>A real call in Jitsi Meet, staged for this picture. [How it was made, and credits](https://librewispr.org/credits.html)</sub>

**Hold the dictation key and press N** (Right Ctrl + N, or Right Option + N on a Mac). LibreWispr starts at once with the window in front: what it plays, the slides it shows, and in calls your
own voice too. The same again, or the pill's stop button, ends it. A minute or two later the notes are there: a summary, what was decided and what there is to do, or the key terms and what
will be on the exam, and then the topics with their times and the slides beside them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/notes-dark.webp">
  <img src="images/notes-light.webp" width="100%" alt="The finished notes of that call: a title, a summary, what was decided, what there is to do, and what is still open.">
</picture>

**To choose what to capture,** press Shift as well, or use the small button that appears when the mouse is on the pill, the tray icon, or **Take notes of a window** on the Recordings page.
Then point at it like in a screenshot tool and click. At the bottom you can switch between **Screen**, **Window** and **Selection**, where you drag a rectangle, for example around a video in a web page.
Tab goes through the windows and Enter chooses, 1, 2 and 3 switch, Escape leaves.

**The gold outline** is around whatever LibreWispr is looking at, for as long as it does. It follows the window, turns grey while you pause, and goes when you stop or close the window, which
ends the notes too. There is no way to capture a window without it.

**It stays with the window you chose,** whatever you do meanwhile. Switch to another app, cover the window or move it: the pictures come from that window alone, and nothing that lies on top of it gets in.
On Linux, slides are also kept while you're on another workspace, if your desktop goes on drawing windows there, as Cinnamon and GNOME do. The outline is then where the window is, and the pill still shows
that LibreWispr is taking notes. While the window is minimised, and on Windows and macOS also while it's on another desktop, only the sound is captured until it's back.

- **Pressed it by mistake?** Escape in the first 5 seconds throws everything away. A file of your own that you had chosen with `--to` stays, with exactly what was in it before.
- **The first time,** a small card asks what to take in and where to save. Your choices are remembered for lectures and for meetings, the window never is. **Change** on the outline or the pill opens the card again.
- **Files** go to `Documents/LibreWispr`, one for each capture, with the pictures in a folder next to it. You can choose another folder, or keep everything only in LibreWispr.
- **Another letter** instead of N: Settings, *Key for taking notes*.
- **From a terminal:** `librewispr capture Zoom --to notes.md`, and `librewispr capture --stop`. With `--lecture` or `--meeting` you decide what it is.
- **An offer when a call starts:** switch it on under Options on the Recordings page, and the pill asks once for each call. It never starts by itself. After your first call with notes, LibreWispr asks once whether you want this.
- **The notes end with the call,** also in a browser, where the window stays. When its title no longer looks like a call and no other program has used the microphone for 20 seconds, the notes pause, and the pill says that the call seems to be over. Press **Keep going** if it isn't.
  Otherwise they end 15 seconds later. If no microphone was in use during the call, because you only listened, LibreWispr asks and ends nothing by itself. On Wayland, which shows no windows, end the notes yourself.
- **What you dictate during a call isn't in its notes.** Your microphone is left out while you hold the dictation key.

### The others aren't told

**Ask them first: in many places the law requires it.** LibreWispr doesn't join the call and nobody on it is told. The card has a sentence to paste into the chat.

### Whose sound

LibreWispr listens to the app you chose, not to your music or your messages. To take in everything the computer plays instead, choose **All sound** on the card, or **All sound, not only this app** at the bottom when you choose
a window. The slides still come from the one window only. LibreWispr remembers the choice for lectures and for meetings, and **Change** switches it at any time.

Until the app you chose has made a sound, it records everything the computer plays, so that nothing is lost if a call's sound comes from an unexpected place.
If the app can't be told apart, it stays that way, and the outline says "all sound". Browsers count as one app: other tabs that play something are heard as well.

In calls, your microphone is kept apart from the rest, so the transcript can say **You** and **Call**, or [tell the others apart](#who-said-what) too. Use headphones if you can: with speakers, your
microphone hears the call too. LibreWispr leaves out what is only an echo, but not always all of it.

**Watching at a higher speed?** Up to 1.5x, the text is nearly as good as at normal speed. At 2x, a speech model on your computer gets about one and a half times as many words wrong. LibreWispr notices this and draws the
sound out again before it listens, which brings back about half of what was lost. If every word matters, stay at 1.5x. The times in the notes are those of the recording, so at 2x they are half of the video's.

### Which pictures

In a call, only the shared screen or document is kept, and on a page with a video only the video. Faces, the chat and the buttons around it are left out where LibreWispr can tell them apart. Each slide is kept once: subtitles, a player's buttons
and a speaker who moves in front of it don't make it a new one. Its words also help to spell names and terms in the text.

| | Linux with X11 | Windows | macOS | Linux with Wayland |
| --- | --- | --- | --- | --- |
| Only the app's own sound | Yes, with PulseAudio or PipeWire | Yes on Windows 11. Windows 10 may give everything the computer plays | Yes | No, everything the computer plays |
| Slides | Yes | Yes | Yes | No |
| Outline | Yes | Yes | Yes | No |

**On a Mac,** the first capture asks for *Screen & System Audio Recording*. macOS uses this one permission both for the picture of a window and for the sound of an app. LibreWispr uses it only for the window inside the outline.

**On Wayland,** apps can't see other windows, draw around them, or keep a key from the app in front. So only the sound is captured, and there's no N key: use the pill, the tray icon, or give `librewispr capture` a key in your desktop's settings.

## Written notes

LibreWispr can turn a recording into notes: a short summary, what there is to do with its deadlines, and the topics with their key terms, each with the time it came up. Choose **Lecture**, **Meeting** or
**Voice memo** on the Recordings page before you start. Most of the writing happens during the recording, so the notes are ready soon after you stop.

This needs a general language model. Download one on the Models page and everything stays on this computer, or use a larger model on your own server or an API.

How good they are depends on the model. We look for 103 facts in the notes of a lecture, two meetings and a client call, and at whose name is next to each of 13 to-dos, once the speakers are [told apart](#who-said-what):

| Model | Facts | To-dos with the right person | Time for a 6-minute call |
| --- | --- | --- | --- |
| Qwen 3.5 4B on this computer | 83 | 8 of 13 | about 1 minute |
| Qwen 3.5 9B on this computer | 92 | 12 of 13 | about 2 minutes |
| Qwen 4 35B-A3B on a server with a graphics card | 101 | 13 of 13 | 10 seconds |

**Check what matters.** Any model can leave something out, or draw a conclusion that nobody drew. Every topic shows its time, so you can look it up in the transcript.

## Who said what

When several people talk, LibreWispr can tell them apart. Press **Download** next to **Tell speakers apart** under **Options** on the Recordings page (83 MB). From then on, a conversation is split up by speaker:

> **Speaker 1** Can you send the budget by Thursday?
>
> **Speaker 2** Yes, first thing in the morning.

- **Give them names.** Click "Speaker 2" in the transcript and type who it is. The name changes everywhere: in the text, in the written notes, and in the Markdown file if there is one. Two speakers who are really one person can have the same name.
- **LibreWispr may guess a name** when somebody is called by it, as in "Thanks, Priya". It asks, and you say yes or no. It never fills one in by itself.
- **To-dos get their owner.** The written notes know who said "I'll do it", also when no name was mentioned.
- **In a call that you [take notes of](#take-notes-of-a-window),** your microphone is a sound of its own, so what you say is always **You**. The others are told apart as speakers. Without the download, they are all **Call**.
- **One voice, no labels.** In a lecture or a voice memo nothing changes.
- **It works for up to eight people**, for files as well as live recordings. In recordings of four real meetings, 95 out of 100 words were put with the right person.
  Most of the others were said while two people talked at once: then the words go to whoever had the floor. Voices that are much alike get mixed up now and then.
- **Nobody is recognised.** LibreWispr tells voices apart within one recording and then forgets them. It doesn't store voice prints, and it can't know that Speaker 2 today is Speaker 1 of last week. See [privacy](privacy.md).

It isn't available on Intel Macs.

## Into a file, while you listen

On the Recordings page, open **Options** and choose a folder. Each recording becomes a Markdown file there that fills up as people talk, so you can keep it open in Obsidian, SilverBullet or any editor.
Type your own remarks above the transcript: they stay, and the written notes pay more attention to what they point at. The notes are added above the transcript at the end.

Or start one from a terminal:

```sh
librewispr record --to notes.md --lecture     # or --meeting, --memo; a folder works too
librewispr record --stop
```

## Slides

[Take notes of a window](#take-notes-of-a-window) does this by itself. You can also add a window to a recording that is already running: choose it under **Keep the slides** on the Recordings page, such as the Zoom call or the browser. LibreWispr then looks at that window, keeps a picture of each new slide with its time,
and reads its text with the same model that writes the notes. Bullets that appear one by one count as one slide, and a speaker in the corner or in front of the slide is ignored.

- **Only that window, only during that recording,** with the gold outline around it. Nothing else on your screen is looked at, and it's off again next time.
- With a file, the pictures go into a folder next to it. From a terminal: `librewispr record --to notes.md --slides Zoom`.
- It works on Windows, macOS and Linux with X11. On Wayland it can't see other windows. macOS asks for the Screen Recording permission.

## A recording that also hears the computer

Turn on **Also record what this computer plays** under Options, and an ordinary long recording hears both you and everything the computer plays, on Linux, Windows and macOS.
**Ask before you record other people.** Nobody on a call is told by LibreWispr, and in many places the law requires everyone's consent.

## Files

**Transcribe a file** turns a voice memo, a Zoom recording, a podcast or a video into the same kind of text. It reads almost any format, including MP3, M4A, MP4
and WebM, and works through an hour in a few minutes. Your file isn't changed or copied.

From a terminal, `librewispr transcribe interview.mp4` prints the text as it's ready, and `--times` adds when it was said.

### A folder that does it by itself

Open **Options** on the Recordings page and choose a folder under **Transcribe what lands in a folder**. Every new sound or video file in it becomes a recording, with notes if you've turned those on. What's in the
folder already is left alone, and your files aren't changed or moved.

It's an easy way to bring your phone along: record a voice memo while you walk, let iCloud Drive, Google Drive, Syncthing or whatever you use bring the file to that folder, and the text is waiting when you sit down. It also suits the folder where
Zoom or OBS save what they record.
