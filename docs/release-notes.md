# 0.10

This version was tested by programs that dictate at random, with slow disks, busy computers, damaged files and programs that stand still. 126 mistakes were found that way, and nearly all of them are corrected here.

## New

- **The best model for each computer.** LibreWispr looks at the processor, the memory and the graphics chip, and picks the speech and clean-up models that suit them. It then measures how long they take, and says so if another one would be clearly faster. While a larger model is being downloaded, you can already dictate with a small one.
- **Your name and your words.** After the first dictation, LibreWispr asks for your name and a few words that you use often. Say them once, and it knows how it mishears them. The same can be done later on the Dictionary page.
- **The keys of other programs.** Caps Lock and Ctrl + Win (Ctrl + Super) can be chosen as the dictation key on Windows and GNU/Linux with X11. On a Mac, Fn no longer opens the emoji window.
- **New versions.** If you want, LibreWispr looks once a day whether there is a new version, and says so. Nothing about you is sent.
- **Mute other sounds while you dictate.** A new switch in Settings. Music and videos are silent until you've finished, which also helps the speech model if you use speakers. Calls are never muted. It is off at first.
- **Notes of a call end with the call,** also in a browser. Until now they went on until the window was closed, with whatever was opened next. They pause first, and one click goes on. What you dictate during a call is no longer in its notes. After the first call, LibreWispr asks once whether to offer notes for every call.
- **A cancelled dictation can come back.** The keys for pasting the last one again bring it back until you dictate something else, also when the message with **Undo** is gone. It is only kept in memory.
- **The search on Home also looks in recordings,** and opens them at the place where the words were said.
- **Undo after deleting** a dictation, a word or a snippet. The dictionary has a search field, and entries can be changed.

## The text is there sooner

- **The first word is complete.** After a dictation the microphone stays open for a while: two minutes on GNU/Linux, half a minute on macOS and Windows, and not at all if it is a wireless one. The next dictation then has the sound from the moment the key goes down, and a little from before it. Until now, up to a seventh of a second was missing. It can be turned off in Settings.
- **Less to wait for.** The speech model starts at the shortest pause, and as soon as the key goes up. What is out of date is broken off. Sentences that are right already are typed as they are, without the clean-up model, and so are those that only had an "um" in them. In the recordings that were tested, that was three of four pieces, and fewer words were wrong than before. For little things, such as a comma, nobody waits longer than a moment. A change of mind ("no wait, Thursday") is always worked out.
- **Long dictations end as quickly as short ones.** What you say is heard and cleaned up in shorter pieces while you go on talking, so only the last few words are left when you let go.
- **A fan or a noisy room no longer holds you up.** LibreWispr couldn't tell the end of a sentence from the hum of a computer, so it listened to nearly every dictation twice. Now it goes by the range in which voices are, and by how much the room itself goes up and down.
- **Several dictations in a row come out evenly.** Each is typed as soon as the key is up, in the order in which they were said. Until now, the first of several quick ones could wait for ten seconds, and a short one could overtake a long one.
- **A busy computer holds you up less.** LibreWispr knows how quick the large speech model is at the moment. If it wouldn't be done in time, the small one hears the end of a dictation. A slow disk, a clean-up server that sleeps and a large project no longer hold anything up.
- **The first dictations after a start are as quick as the others.** The clean-up model practises for a quarter of a minute when it's loaded, as long as nobody is talking. If the graphics chip failed once, it's tried again later.

## The right words

- **You can change your mind.** "Let's order pizza. You know what? Let's order tacos." is typed as "Let's order tacos." Until now, LibreWispr understood "no wait" and "scratch that". Now it also understands "you know what", "on second thought", "forget that", "I changed my mind" and similar words, also after a pause. A sentence that you didn't take back stays. This needs a clean-up model.
- **The clean-up can't exchange words.** If it puts a word in the place of another one that sounds different, LibreWispr keeps what was heard. Half a text, or an answer to it, is never typed.
- **No made-up words at the end or in the middle.** A silent end of a dictation is no longer given to the speech model.
- **The dictionary changes only what it should.** With "Noé" in it, "no" stays "no", and with "C++", a C stays a C. A word that is used every day no longer swallows its neighbours, and every word is there once. Lists from Excel and Notepad keep their letters.
- **The dictionary asks when it makes sense:** wherever the word stands and however it is corrected, but not when you only changed your mind. On macOS and Windows, too, you can now double-click the wrong word and type the right one, in programs that show their text.
- **Commands and code stay as they are.** The end of one sentence and the beginning of the next no longer become a file name, packages get the names they have in a terminal, and everyday words such as "is valid" are left alone in projects that have an `is_valid`.
- **Text needs less fixing.** Spoken addresses, file names and prices are written as such. "You know" and "like" between commas are left out. Emails get their greeting and closing on lines of their own, and long texts get paragraphs.
- **Two short dictations read as two sentences.** In chats and terminals the full stop between them was missing. If you delete the first one and say it again, there's nothing in front. And if the first one broke off in the middle of a sentence, the second one goes on there, without a capital.
- **Words fit into a sentence that is there already (macOS and Windows).** In the middle of a sentence they get no capital and no full stop of their own, and the spaces are right. LibreWispr looks at the text around the cursor for that, in programs that show it, such as TextEdit and Notepad. Browsers, and programs that are built like them, don't. The text is neither saved nor sent, and this can be turned off. [What it looks at](https://github.com/librewispr-org/librewispr-app/blob/main/docs/privacy.md)
- **Names from the title of the window**, such as the person you are writing to, are spelled right in that dictation.
- **Other languages.** German "er" and "um" are no longer taken for hesitation, and the checks of the clean-up also work for Japanese, Chinese, Korean, Arabic, Greek and Russian.

## Nothing gets lost

- **Each dictation arrives once, in its own window,** also when a program stands still, the window changes or something is copied at that moment. If a text can't be typed, it's copied, and LibreWispr says so. What you had copied before comes back.
- **Nothing is typed twice because two copies are running.** Starting LibreWispr again, however quickly, only opens its window.
- **If something fails while you talk,** the error is shown when you have finished, and what you said waits in the history. So does a dictation that was not understood. The last of the 20 minutes is announced.
- **Damaged files no longer stop LibreWispr.** Settings come from their second copy, and of a damaged history everything that can still be read is kept. If LibreWispr can't start, it says why.
- **Deleting for good needs a clear yes.** A shorter time to keep things first says what would go. What is deleted is also gone from the database's files.
- **Space and the letters never stop working.** On GNU/Linux with X11 they could, if the dictation key was let go of a moment before the key pressed with it.
- **Microphones.** One that is connected later is found without a restart. If a microphone is silent, wakes up late or stops in the middle, LibreWispr says so and names it. A capture goes on when the sound system hiccups.

## Systems and agents

- **Coding agents** show long dictations in more terminals, also on Windows and macOS. Cards always say who asks and for what. A silent program can no longer hold up the dictation key.
- **Windows:** the dictation key works again after the computer was asleep, and keys such as Menu and F13 no longer do anything in the program in front. Commands and agents get every letter right.
- **macOS:** dictated text no longer fills the history of clipboard programs, the keys for asking and notes follow the keyboard layout, and the explanation of the permission fits macOS 27. `librewispr serve` no longer takes up to half a minute to start.
- **Models never outlive LibreWispr.** If the program is ended by force, its models are removed from memory too.

# 0.9.4

- **Texts could get lost or mixed up when the computer was busy.** The next text went on the clipboard before the program in front had fetched the one before. LibreWispr now waits until it has, also with a long text that is pasted in parts. A program that doesn't answer at all gets nothing, and the words stay copied.
- **Chrome and programs like it dropped dictations that came right after one another.** They need a moment to put a text in, and now get it. "Press enter" waits for that as well.
- **Words that nobody said.** Pressing or holding the dictation key without speaking could write "Oh", "Yeah" or "Woo". LibreWispr now checks whether there is a voice in the recording at all. Quiet and whispered speech is still recognized.
- **What had been copied before could be pasted instead of the words.** This happened in programs that take longer than 0.8 seconds to paste, for example because they are busy, in versions 0.9.1 to 0.9.3. It is corrected.
- **A copied screenshot stays yours to paste.** LibreWispr no longer pastes a new screenshot before your words by itself. The picture is still on the clipboard after a dictation, and you paste it where you want it.
- Those who prefer the behaviour of 0.9.3 can turn on **Paste a new screenshot before my words** in Settings.

# 0.9.3

This version corrects errors in 0.9.1 and adds three features. Everybody who uses 0.9.1 should update. There is no public version 0.9.2.

## Corrected

- **Words of one dictation could appear at the beginning of the next.** This happened with the larger speech model, mostly with several short dictations in a row.
- **A word could be written twice** in a long dictation with that model.
- **The space between two dictations was missing** after scrolling with the mouse wheel or clicking into a terminal, or after a pause of more than two minutes.
- **macOS: dictated words did not arrive in Terminal** and possibly in other programs by Apple. This is corrected.
- **Copied pictures on Windows and macOS** are put back after a dictation in every form that they had. Before, some programs could no longer paste them.

## New in 0.9.3

- **The dictionary learns while you type.** When LibreWispr writes "kira" and you change it to "Kyra", it asks whether to add the word. This works in every program. It follows the keys only while you change its own last text, and stores nothing unless you confirm. [Learning](https://github.com/librewispr-org/librewispr-app/blob/main/docs/learning.md)
- **A new screenshot is pasted before your words** when a coding agent is in front, and is on the clipboard again afterwards. [Terminals and agents](https://github.com/librewispr-org/librewispr-app/blob/main/docs/agents.md#dictate-into-a-terminal)
- **The pill can be put away.** Hold the dictation key and press H, and the pill drops out of sight until you dictate. One tap on the key gets it back.

# 0.9

The first version of LibreWispr under its new name. It takes notes of calls and lectures, answers questions about your own words, keeps several computers in step, and is faster than before.

## Download

| Your computer | File |
| --- | --- |
| Windows 10 or 11 | `LibreWispr-0.9.3-setup.exe` |
| Mac with Apple silicon, macOS 14 or later | `LibreWispr-0.9.3-apple-silicon.dmg` |
| Mac with an Intel processor, macOS 14 or later | `LibreWispr-0.9.3-intel.dmg` |
| Ubuntu, Debian, Linux Mint, Pop!_OS | `librewispr_0.9.3_amd64.deb` |
| Other GNU/Linux systems | `LibreWispr-0.9.3-x86_64.AppImage` |

Windows and macOS show a warning at first launch, because the installers are not signed with a commercial certificate. The [installation guide](https://github.com/librewispr-org/librewispr-app/blob/main/docs/install.md) explains how to proceed and how to verify your download.

## Updating from Sotto

LibreWispr was called Sotto until version 0.6. An update replaces it. Your settings, history, vocabulary and models are kept, and the command `sotto` still works.

- **macOS:** delete `Sotto` from the Applications folder after the update. macOS may ask again for the Accessibility and microphone permissions.
- **AppImage:** [the install script](https://github.com/librewispr-org/librewispr-app/blob/main/docs/install.md#linux-and-macos-from-the-terminal) replaces the old file. Otherwise, delete it yourself.

## New

- **Notes of a window.** Hold the dictation key and press N during a call, a lecture or a video. LibreWispr transcribes the sound, keeps each slide once, and writes a summary with the decisions, tasks and open questions. An outline marks the window for as long as notes are being taken. [Recordings](https://github.com/librewispr-org/librewispr-app/blob/main/docs/recordings.md)
- **Speakers are told apart.** You assign their names once in each recording. Voices are not stored.
- **Questions about your own words.** Hold the key, press **?**, and ask. The answer is shown with the passage it is based on. The search runs on your computer. [Memory](https://github.com/librewispr-org/librewispr-app/blob/main/docs/memory.md)
- **Coding agents.** `librewispr connect` connects Claude Code, Codex, OpenCode, Pi and others. You answer their questions by voice from any window, and in Claude Code the pill is shown under the prompt. `librewispr disconnect` restores your settings. [Agents](https://github.com/librewispr-org/librewispr-app/blob/main/docs/agents.md)
- **Several computers.** Vocabulary, snippets, styles and, if you want, the history are synchronized through a server that you run yourself. The server cannot read them. [Synchronization](https://github.com/librewispr-org/librewispr-app/blob/main/docs/sync.md)
- **Correcting the last dictation.** Hold the key and press J. LibreWispr learns the corrected word.
- **Private recordings** are never given to an agent.

## Improved

- **Speed.** Speech is transcribed while you talk. In our test on a laptop with integrated graphics, the text of a dictation of 412 words was complete 0.45 seconds after the key was released.
- **A larger speech model,** Cohere Transcribe in its full size, with 5.3% word errors instead of 5.7%.
- **Notes** are more complete with the larger of the two notes models, Qwen 3.5 9B, for computers with 16 GB of memory or more.
- **Long recordings** contain both sides of a call on Windows and macOS as well.
- **Clean-up** keeps words that are said twice on purpose, and no longer changes amounts because of an earlier correction.
- **Memory.** The clean-up engine no longer keeps earlier texts in memory.

## Known limitations

- **Wayland:** LibreWispr can hear a window there but not see it, so notes contain no slides. The key for answering agents does not work; use the button on the card.
- **Answers can be wrong.** In a test with 118 questions, that was about one in ten with the smaller model, and one with the larger model. Check the passage that is shown.
- **Synchronization is new,** and nobody outside the project has reviewed the encryption yet. [The design is documented](https://github.com/librewispr-org/librewispr-app/blob/main/docs/sync-protocol.md)
- **Windows and macOS** are tested automatically for each release, but there is little experience yet with daily use. Please [report problems](https://github.com/librewispr-org/librewispr-app/issues).
- There are no applications for phones or tablets.
