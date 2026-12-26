# Privacy

LibreWispr has no account, no analytics and no server of its own. What leaves your computer depends only on the models you choose, on whether you use [sync](#sync), and on whether you let it [look for new versions](#new-versions).

| You choose | What is sent, and where |
| --- | --- |
| Built-in speech and clean-up models | Nothing |
| Ollama or LM Studio | Nothing |
| Your own server | Audio or text, to that address only |
| An API key (OpenAI, Groq, Anthropic, OpenRouter) | Speech: your audio. Clean-up: the transcript, the kind of app you're typing in (such as "an email"), and up to 40 words from your dictionary |

The built-in models, and the engine for clean-up, are downloaded once, from Hugging Face and GitHub.

LibreWispr's own window fetches nothing from the internet. If written notes or a title contain a link to a picture, for example because it was on a slide that somebody shared, the picture isn't loaded.

**On your computer** LibreWispr keeps your settings (with any API keys) and one database with your history, recordings, dictionary and snippets.
If that database was ever damaged, the old file is kept beside the new one until you delete your history.
With **Learn overnight** on, that database also holds the replacements learned from your corrections, and with each dictation the clean-up model may see how you corrected three earlier ones. That only happens with a model on this computer or in your home network, never with an API key. Both can be read only by your user account. They aren't encrypted, so use disk encryption if others can get at the computer. API
keys can be kept elsewhere: enter `$VARIABLE` or `!command` instead of the key.

| | Settings | Database |
| --- | --- | --- |
| Linux | `~/.config/sotto` | `~/.local/share/sotto` |
| macOS | `~/Library/Application Support/LibreWispr` | the same folder |
| Windows | `%APPDATA%\LibreWispr` | `%LOCALAPPDATA%\LibreWispr` |

**Coding agents.** If you add LibreWispr to an agent, that agent can read your dictations and recordings and passes what it reads to its own model. Nothing is shared until you add one. An agent connected with `librewispr connect`
also tells LibreWispr which folder it works in, so that names from the project are spelled right. That stays in memory. Its questions come to LibreWispr on your computer, and only your answer goes back. LibreWispr never reads an agent's
screen. To see when you've answered in the terminal, it looks for the result in the session's log. What LibreWispr is doing (ready, listening or tidying up), and nothing about what you say, is in one small file in its cache folder,
for the mark in your terminal. See [terminals and agents](agents.md).

**Asking what you've said.** For this, LibreWispr keeps an index of the words in your history and recordings, in the same database. Searching it happens on your computer. To write an answer, your question and up to ten passages at a time go to the general model you
use: the one on this computer, your own server, or the service whose API key you entered. LibreWispr says which, next to every answer and in Settings, and there's a switch to do without. Three more switches keep dictations, recordings or work with agents out of the index.
What you delete can be got back for six seconds, in case it was a slip. After that, or when you close the window, it's gone from the index and overwritten in the file. Questions aren't stored. An agent that asks gets an answer and the passages behind it. See [Ask what you've said](memory.md).

**The keyboard.** To notice your dictation key, LibreWispr gets told about every key press, as any app with a global shortcut does. It checks whether
the key is the dictation key, Space, Escape, or the key for asking or for taking notes, and otherwise notes only that *something* was pressed. Which key it was is never
stored, logged or sent. The code is in [`sotto/desktop`](../sotto/desktop).
There is one case in which it follows what you type: when you delete and retype something right after a dictation, it does the same on a copy of the text it has just typed, in memory, to see which word you put right and offer it for your
dictionary. It begins only with a key that moves in that text or deletes, and ends with the first key that means anything else, with Enter, with a click, or once you've typed five words in a row. On Linux with X11 it also sees which word of that text you highlight with the mouse. The code is in [`sotto/retouch.py`](../sotto/retouch.py), and
**Settings > Notice words I put right** switches it off.

**Sound.** While you talk, a copy of the sound is kept next to the database, and deleted the moment it has become text. If a dictation fails, or the computer
stops halfway, that copy stays so you can try again from the history, until you do or delete it. With history off, dictations are never written to disk. Long recordings are saved piece by piece and each piece is deleted once it's text, unless you choose to keep them.

**The microphone** is opened when you press the dictation key. It stays open for two minutes after a dictation on GNU/Linux, and for half a minute on macOS and Windows, so that the next one starts at once and its first word is complete. Your system shows it as in use during that time. In between, LibreWispr keeps only the last second of sound in memory, overwrites it all the time, and uses a fifth of a second of it when you press the key again. It isn't saved, recognized or sent. To close the microphone after every dictation, turn off **Keep the microphone ready** in Settings. With Bluetooth headphones it is always closed at once.

**The programs that run.** While the welcome page is open, LibreWispr looks at the names of the running programs to see whether Wispr Flow is one of them, and asks you to quit it. The list isn't kept.

**Your own words, said once.** In the first run, or on the Dictionary page, you can say your name and a few words. LibreWispr compares what the speech model wrote with what you typed, and keeps only that: the word, and what was heard for it. The sound is deleted
as soon as it has become text, and doesn't go into your history. The name is suggested from the account on your computer, and isn't kept unless you go on with it.

**The text at the cursor.** On macOS and Windows, LibreWispr looks at up to 200 characters before the cursor and 80 after it when you let go of the dictation key, so that the words fit into a sentence that is there already. This happens in memory, on this computer. The text isn't saved, and it isn't sent
to anybody, not even to a clean-up server that you have set up. It looks once more when you mark a word soon after a dictation, to see whether it's one of the words it typed there. If you then type the right one, it can offer that for the dictionary. Password fields are left out, and so are terminals and browsers. To turn it off, use **Fit my words into the text** in Settings. The code is in `around()` in [`sotto/desktop`](../sotto/desktop).

**The text it typed.** When you [put the last one right](editing.md#put-the-last-one-right), LibreWispr highlights its own words again, compares them with what it typed, and replaces them. It reads nothing else there: if the last character isn't its own, it stops.

**Other windows.** LibreWispr looks at another window only while you take notes of it or keep its slides, and only at that one. A gold outline is around it for that time, on every system, and the pill shows that notes are being taken, also while you're on another workspace. Pictures of slides are kept with the recording and
go only to the model that writes your notes. Nothing starts by itself. If you turn on the offer for calls, LibreWispr checks the titles of your windows every few seconds for a call; it doesn't keep them or look inside.
When you dictate into a chat or an email, unusual names in the title of that window are used to spell them right in this one dictation. They are neither kept nor sent, see [names in the title of a chat](learning.md#names-in-the-title-of-a-chat).

**Voices.** To [tell speakers apart](recordings.md#who-said-what) in a recording, LibreWispr compares the voices in it with each other, on this computer. What it needs for that stays in memory while the recording runs, and is gone afterwards.
It never stores a voice print and never recognises anyone from one recording to the next: that would be biometric data about people who didn't ask for it. What is kept is only the text, "Speaker 1", and the names you type in. They belong to that recording and are deleted with it. If you sync recordings, they go along to your other devices, encrypted like everything else.

**The clipboard.** LibreWispr pastes your text through the clipboard, then puts back what you had there. The entry is marked so that clipboard
managers skip it.

If you turn on **Paste a new screenshot before my words**, a picture that you have just copied is pasted before your words when you dictate to a coding agent in a terminal. It goes nowhere else, nothing is sent until you press Enter, and it happens only once for each picture. For as long as a new picture is on the clipboard, LibreWispr notices when you press Ctrl+V, so that it doesn't paste the picture a second time. This is off unless you turn it on.

## New versions

In the first run, **Tell me about new versions** is a switch that is on, and nothing is asked before you've gone past it. If you had LibreWispr before there was this switch, it asks you once, and until you say yes, it doesn't look.
Then it asks GitHub once a day which version is the newest, at
[this address](https://api.github.com/repos/librewispr-org/librewispr-app/releases/latest). The question contains the name "LibreWispr", and neither your version nor anything about you or your computer. GitHub sees your internet address, as every website does.
Without internet, nothing happens. You can change your answer under **Settings > Look for a new version once a day**.

If there is a new version, the pill says so once, and Home shows what is new. Nothing is downloaded until you click **Update now**. Then LibreWispr fetches three files of that release from GitHub: the one for your system, the list of
checksums, and its signature. From the names of these files GitHub can tell which system you use, as with a download in the browser. Nothing else is sent. The files are kept in LibreWispr's cache folder until the update is done, and then deleted.
The code is in [`sotto/updates.py`](../sotto/updates.py). [How an update is checked](install.md#new-versions)

## Sync

Sync is off until you set it up, with a server that you or someone you know runs. Then this is true:

- **Your devices lock everything before it's sent**, each word, snippet and dictation by itself. Only your devices have the key. It's made on your first device and never goes to the server.
- **What is sent:** your dictionary and what LibreWispr learned, snippets, styles and your wishes for them, and the names of your devices. History, and the text and notes of recordings, only if you switch them on. Sound, pictures of slides, API keys and other settings are
  never sent.
- **What the server can see:** that an account exists, how many devices it has, when each one syncs and from which network address, how many things are stored, when they change, and their size, rounded up. The server program doesn't write down addresses or times, but whoever runs it could.
- **On each device** the keys are in `sync.json`, next to the database, readable only by your user account and not encrypted, like the database itself. The recovery phrase is shown once and not stored.
- **Deleting** something deletes it on all your devices and on the server. A backup of the server keeps the sealed copy until the backup is thrown away.

This is new and hasn't been independently audited. [How it works, and what it doesn't protect](sync-protocol.md)
