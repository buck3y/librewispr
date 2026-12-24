# Your folder

Everything that's yours in Sotto is in one folder, `~/.sotto`, as files that you can open, change, copy and back up without Sotto. It's the same with Sotto Desktop and Sotto CLI, on Linux, macOS and Windows.

```
~/.sotto/
  words.txt                       names and terms, one on each line
  snippets/my address.md          what is typed when you say "my address"
  styles/email.md                 your own wishes for emails
  config.toml                     the settings
  history/2026-12-23.md           what you said that day
  recordings/2026-12-23 Weekly call/
    notes.md  transcript.md  slides/  sound/
  AGENTS.md                       tells coding agents what is where, and what to leave alone
  .kept/                          what only the program needs
```

In a terminal, `sotto folder` says where it is, and `sotto folder open` shows it. In the app, it's under Settings.

## Changing things by hand

Save a file, and Sotto has noticed within a second or two. Changes made in Sotto go into the files the same way, and leave your remarks, your order and your own lines as they are.

**words.txt.** After a colon comes what a word is misheard as. The headings say where a word came from.

```
# Added by you
Cloudflare: cloud flare, cloud flair
Kubernetes
```

**Snippets.** The name of the file is what you say, the text is what is typed. If a name can't be a file name, the file begins with it, between two lines of dashes: `say: what's my "work" address?`

**Settings.** `config.toml` lists all of them. A line with `#` in front shows what you get if you leave it alone. Your microphone, and other things that belong to one computer, aren't in there: `sotto config mic`.

**History.** Correct a word, and Sotto learns from it as it does in the app. Delete an entry, or a whole day.

**Recordings.** Change the notes, correct the transcript, or rename the folder: that's the title. Replace "Speaker 2" with a name everywhere, and that's who it is, in the notes too. Your own files can go in there too. Sotto writes a recording into the folder when it has ended, and its notes when they're ready.

**A mistake in a file?** Then Sotto leaves that file alone, goes on with what it knows, and says which line it is: in the app, with a notification, and in `sotto doctor`.

## Deleting

What you delete in Sotto goes from the files, and what you delete in the files goes from Sotto, for good. "Keep for 30 days" works on the files too.

If a lot is gone at once, more than what's left, that's rather a drive or a sync tool than you. So Sotto deletes nothing, tells you, and you say what it was: `sotto folder keep` puts everything back, `sotto folder forget` lets it go. In the app there are
two buttons for that.

## Keeping something from agents

Coding agents may look things up in here if you let them. What an agent reads goes to the company behind it, unless its model runs on your own computer.

To keep a recording or a day to yourself, mark it as private: with the switch in the app, with `sotto private "Weekly call"` or `sotto private today`, or with these three lines at the top of the file:

```
---
private: true
---
```

No agent gets it through Sotto then, and `AGENTS.md` asks agents that open files by themselves to leave it alone. **That's a sign, not a lock.** An agent that may read all of your files can still open this one.

## Somewhere else

```sh
sotto folder move ~/Documents/Sotto
```

moves everything, and compares every file before it lets go of the old ones. An external drive is fine: while it isn't connected, Sotto goes on with its own copy, and catches up later. The variable `SOTTO_HOME` does the same for one program.

**Backups** are a copy of the folder. To go back to one, put it where the folder is, while Sotto is closed.

**Syncthing, Dropbox and the like** work. If two computers change the same file at once, Sotto puts both versions of words, snippets and days together. For everything else, the second version goes to `.kept/aside`, and Sotto tells you. For the
same words and history on all your devices, [sync](sync.md) is made for it, and locks everything before it leaves the computer.

## What isn't in the folder

- **The index.** Sotto finds things quickly with a database, in its own folder on this computer. It's only a copy: `sotto folder index` makes a new one from the files. It isn't in the folder because a database breaks when a sync tool copies it while
  it's in use, and because Sotto stays quick this way when your folder is on a slow drive.
- **Models**, which are large and can be downloaded again.
- **Sound that isn't text yet**, and the recording that is running.
- **Keys and settings of this one computer**, such as the ones for sync.

## From an earlier version

At the first start, Sotto copies everything into the folder, in the background, while you go on working. It takes a few seconds, or a minute if you have years of history. The old files stay exactly as they were, and aren't used any more. When everything is in the
folder, `sotto folder` says which ones you can delete. Until you do, what you delete in Sotto is still in there.

If you go back to that earlier version, it goes on where it stopped, with its own files. It doesn't know this folder.
