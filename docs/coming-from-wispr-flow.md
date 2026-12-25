# Coming from Wispr Flow

You already know how this works: hold a key, talk, let go. This page is for the first ten minutes, so that nothing you're used to is missing.

## The first ten minutes

1. **[Install LibreWispr](install.md)** and open it. There's no account.
2. On the **Models** page, press **Download** next to the suggested speech model and the suggested clean-up model. This is the part Flow does in the cloud, and it's why
   LibreWispr works without internet afterwards.
3. **Set your key.** On a Mac, Flow uses Fn and LibreWispr starts with Right Option. To keep Fn, choose it under **Settings > Dictation key**, and in the Mac's own settings set
   **Keyboard > Press 🌐 key to** to **Do Nothing**. On Windows and Linux, LibreWispr uses Right Ctrl.
4. **Bring your words.** Open **Dictionary**, press **Bring a list** at the bottom, and paste them in or choose a CSV. Any layout works: one word per line, `btw -> by the way`, or two
   columns. Words go to the dictionary, and longer replacements become snippets. Flow has no export of its own, so if you no longer have the file you started from, copy the
   list from its window.
5. Quit Flow while you try LibreWispr. Two apps listening to the same key get in each other's way.

## Where everything is

| In Flow | In LibreWispr |
| --- | --- |
| Hold the key to talk | The same |
| Double-tap for hands-free | The same. Tap once to finish |
| Esc cancels, and Undo brings it back | The same |
| Flow Bar | The pill at the bottom of the screen. To see it only while you talk, hold the dictation key and press H. One tap on the key gets it back |
| Paste last transcript | The same keys: Control + Command + V on a Mac, Alt + Shift + Z on Windows and Linux. If the last dictation failed, it is tried again first. On Wayland, put `librewispr paste` on a key of your choice |
| Command Mode | [Editing by voice](editing.md): hold Shift and the key. It needs a general model, which LibreWispr can download |
| "Press enter" | Turn it on in Settings |
| Styles | **Style**, for chats, work, email, agents and everything else, with your own instructions |
| Dictionary | **Dictionary**. Delete a wrong word right after dictating and type it as it should be, and LibreWispr [offers to add it](learning.md). [Put the last one right](editing.md#put-the-last-one-right) with the key and J does the same by voice |
| Snippets | **Snippets** |
| Notetaker | [Long recordings](recordings.md): the key and Space. You get a summary, decisions, to-dos and the whole text |
| History | **Home**. A dictation that failed waits there with its sound, to be tried again |
| Dictating up to 20 minutes | 20 minutes as well. Long recordings have no limit |

## What will feel different

- **Your voice stays with you.** The speech and clean-up models run on your computer. [What is stored, and where](privacy.md)
- **There's no weekly limit** and nothing to pay for.
- **The first dictation after a break takes a moment longer**, because the models leave memory after half an hour and come back while you start talking.
- **LibreWispr isn't on phones yet**, and has nothing for teams. If you depend on one of those, keep Flow for it. [The two side by side](comparison.md)

## If something isn't as good as you're used to

- **Words come out wrong:** on a Mac with Apple silicon, or a computer with a graphics chip and 16 GB of memory, choose **Cohere Transcribe, full size** on the Models page.
  It's a larger download and [clearly more accurate](models.md#speech). For names and jargon, correct the word once, right where you typed it or in the history.
- **The text needs too much fixing:** check that a clean-up model is downloaded and in use. The dot at the bottom left of the window says "with clean-up".
- **Anything else:** [tell us](https://github.com/librewispr-org/librewispr-app/issues). A daily Flow user who couldn't switch is the most useful report we can get.
