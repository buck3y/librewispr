# Long recordings

For lectures, meetings, interviews, or thinking out loud. Press the dictation key **plus Space** (Right Ctrl + Space, or
Right Option + Space on a Mac) to start, and the same again to stop. You can also use the Recordings page, the tray icon,
or `sotto record`.

While it runs, the pill at the bottom of the screen shows the sound level and the time, with buttons to pause and stop.

When you stop, the text is typed into the window you started in, just like a normal dictation, and it's saved on the Recordings page too. If another window is in front by then,
the recording ran for more than half an hour, or it's being written to a file, nothing is typed by itself: press **Paste it** on the pill if you want it where your cursor is.
You can turn this off in Settings. On Wayland, Sotto can't tell which window is in front, so there it always asks.

- **It keeps up as you go.** Speech is cut at natural pauses and turned into text a few seconds later, with the time next to each
  paragraph. There is no length limit.
- **Real times, if you want them.** Turn on **Options > Show the time of day** and it says 2:05 PM instead of 0:47, pauses included. Useful for logs, incidents and minutes.
- **It's hard to lose.** Each piece of audio is saved to disk before it is transcribed. If Sotto or the computer
  stops, or your speech server goes away, the rest is transcribed next time.
- **You can keep working.** Close the window, or dictate into other apps while it runs.
- **The computer won't fall asleep by itself** while recording. Closing a laptop's lid still suspends it.
- **Audio is deleted** once it's text, unless you turn on "Keep the sound of long recordings" (about 115 MB an hour).

## Written notes

Sotto can turn a recording into notes: a short summary, what there is to do with its deadlines, and the topics with their key terms, each with the time it came up. Choose **Lecture**, **Meeting** or
**Voice memo** on the Recordings page before you start. Most of the writing happens during the recording, so the notes are ready soon after you stop.

This needs a general language model. Download **Qwen 3.5 4B** on the Models page (3.4 GB) and everything stays on this computer, or use a larger model on your own server or an API.

**Check what matters.** In our tests with a lecture and a meeting, the notes had 36 of the 39 facts we looked for with the small model, and all 39 with a large one. A small model can still leave something out, or draw a conclusion that nobody drew. Every topic shows its time, so you can look it up in the transcript.

## Who said what

When several people talk, Sotto can tell them apart. Press **Download** next to **Tell speakers apart** under **Options** on the Recordings page (121 MB). From then on, a conversation is split up by speaker:

> **Speaker 1** Can you send the budget by Thursday?
>
> **Speaker 2** Yes, first thing in the morning.

- **Give them names.** Click "Speaker 2" at the top of a recording and type who it is. The name changes everywhere: in the text, in the written notes, and in the Markdown file if there is one. Two speakers who are really one person can have the same name.
- **Sotto may guess a name** when somebody is called by it, as in "Thanks, Priya". It asks, and you say yes or no. It never fills one in by itself.
- **To-dos get their owner.** The written notes know who said "I'll do it", also when no name was mentioned.
- **One voice, no labels.** In a lecture or a voice memo nothing changes.
- **It works for up to eight people**, for files as well as live recordings. In recordings of four real meetings, 95 out of 100 words were put with the right person.
  Most of the others were said while two people talked at once: then the words go to whoever had the floor. Voices that are much alike get mixed up now and then.
- **Nobody is recognised.** Sotto tells voices apart within one recording and then forgets them. It doesn't store voice prints, and it can't know that Speaker 2 today is Speaker 1 of last week. See [privacy](privacy.md).

It isn't available on Intel Macs.

## Into a file, while you listen

On the Recordings page, open **Options** and choose a folder. Each recording becomes a Markdown file there that fills up as people talk, so you can keep it open in Obsidian, SilverBullet or any editor.
Type your own remarks above the transcript: they stay, and the written notes pay more attention to what they point at. The notes are added above the transcript at the end.

Or start one from a terminal:

```sh
sotto record --to notes.md --lecture     # or --meeting, --memo; a folder works too
sotto record --stop
```

## Slides

While it records, choose a window under **Keep the slides** on the Recordings page, such as the Zoom call or the browser. Sotto then looks at that window, keeps a picture of each new slide with its time,
and reads its text with the same model that writes the notes. Bullets that appear one by one count as one slide, and a speaker's camera in the corner is ignored.

- **Only that window, only during that recording.** Nothing else on your screen is looked at, and it's off again next time.
- With a file, the pictures go into a folder next to it. From a terminal: `sotto record --to notes.md --slides Zoom`.
- It works on Windows, macOS and Linux with X11. On Wayland it can't see other windows. macOS asks for the Screen Recording permission.

## Calls and online lectures

On Linux, turn on **Also record what this computer plays** on the Recordings page, and Sotto hears both you and the other side, in Zoom, a browser or
any other app. It doesn't join the call. On Windows and macOS it records only the microphone for now, so use speakers rather than
headphones if you want the others in the text.

**Ask before you record other people.** Nobody on the call is told by Sotto, and in many places the law requires everyone's consent.

## Files

**Transcribe a file** turns a voice memo, a Zoom recording, a podcast or a video into the same kind of text. It reads almost any format, including MP3, M4A, MP4
and WebM, and works through an hour in a few minutes. Your file isn't changed or copied.

From a terminal, `sotto transcribe interview.mp4` prints the text as it's ready, and `--times` adds when it was said.

### A folder that does it by itself

Open **Options** on the Recordings page and choose a folder under **Transcribe what lands in a folder**. Every new sound or video file in it becomes a recording, with notes if you've turned those on. What's in the
folder already is left alone, and your files aren't changed or moved.

It's an easy way to bring your phone along: record a voice memo while you walk, let iCloud Drive, Google Drive, Syncthing or whatever you use bring the file to that folder, and the text is waiting when you sit down. It also suits the folder where
Zoom or OBS save what they record.
