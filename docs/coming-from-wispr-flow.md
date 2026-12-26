# Coming from Wispr Flow

You already know how this works: hold a key, talk, let go. This page is for the first ten minutes, so that nothing you're used to is missing.

## The first ten minutes

1. **[Install LibreWispr](install.md)** and open it. There's no account.
2. Choose the language you speak and press **Download**. This is the part Flow does in the cloud, and it's why LibreWispr works without internet afterwards.
3. **Set your key.** On a Mac, Flow uses Fn and LibreWispr starts with Right Option. To keep Fn, choose it under **Settings > Dictation key**, and in the Mac's own settings set
   **Keyboard > Press 🌐 key to** to **Do Nothing**. On Windows and Linux, LibreWispr uses Right Ctrl.
4. **Say one sentence, and then your own words.** Type your name and a few words you use often, and say them once. LibreWispr compares what it heard with what you typed. If it heard "kira", it writes "Kyra" from then on.
   This doesn't train the speech model, for which a few sentences are far too little. It fills your dictionary.
5. **Bring your words.** Open **Dictionary**, press **Bring a list** at the bottom, and paste them in or choose a file. The two files that Flow imports work as they are: the CSV for the dictionary, and the JSON for snippets.
   So do other layouts: one word per line, `btw -> by the way`, or a table. Words go to the dictionary, and longer replacements become snippets.
   If you no longer have those files: in Flow, **Settings > Data and Privacy > Request a copy** gives you [a ZIP file with your words and snippets](https://docs.wisprflow.ai/articles/8254696706-data-requests-get-a-copy-of-your-data-or-ask-us-to-delete-it).
   We haven't seen one yet, so you may have to unpack it and copy the lists out of it.
6. Quit Flow while you try LibreWispr. Two apps listening to the same key get in each other's way. The first page reminds you while Flow is running.

## Where everything is

| In Flow | In LibreWispr |
| --- | --- |
| Hold the key to talk | The same |
| Double-tap for hands-free | The same. Tap once to finish |
| Esc cancels, and Undo brings it back | The same |
| Flow Bar | The pill at the bottom of the screen. To see it only while you talk, hold the dictation key and press H. One tap on the key gets it back |
| Paste last transcript | The same keys: Control + Command + V on a Mac, Alt + Shift + Z on Windows and Linux. If the last dictation failed or was cancelled, it is brought back first. On Wayland, put `librewispr paste` on a key of your choice |
| Command Mode | [Editing by voice](editing.md): hold Shift and the key. It needs a general model, which LibreWispr can download |
| "Press enter" | Turn it on in Settings |
| Muting music while you talk | Turn on **Mute other sounds while I dictate** in Settings |
| Styles | **Style**, for chats, work, email, agents and everything else, with your own instructions |
| Dictionary | **Dictionary**. **Say it once** there teaches it how a word sounds from you. Delete a wrong word right after dictating and type it as it should be, and LibreWispr [offers to add it](learning.md). [Put the last one right](editing.md#put-the-last-one-right) with the key and J does the same by voice |
| Snippets | **Snippets** |
| Notetaker | [Notes of a window](recordings.md): the key and N, during a call. You get a summary, decisions, to-dos and the whole text, with who said what. The key and Space record without a window |
| History | **Home**. A dictation that failed waits there with its sound, to be tried again |
| Dictating up to 20 minutes | 20 minutes as well. Long recordings have no limit |

## What will feel different

- **Your voice stays with you.** The speech and clean-up models run on your computer. [What is stored, and where](privacy.md)
- **There's no weekly limit** and nothing to pay for.
- **New versions don't install themselves.** LibreWispr can [tell you about them](install.md#new-versions), if you want.
- **The first dictation after a break takes a moment longer**, because the models leave memory after half an hour and come back while you start talking.
- **In the middle of a sentence,** LibreWispr leaves out the capital and the full stop on macOS and Windows, but not in browsers, Slack and programs that are built like them. On Windows, Chrome and Edge became 8 to 27% slower when they were asked what stands at the cursor, and they told more of the page than that.
  On a Mac they don't tell. After a dictation of your own that broke off, the next one always goes on in the same sentence.
- **LibreWispr isn't on phones yet**, and has nothing for teams. If you depend on one of those, keep Flow for it. [The two side by side](comparison.md)

## If something isn't as good as you're used to

- **Words come out wrong:** on a Mac with Apple silicon, or a computer with a graphics chip and 16 GB of memory, choose **Cohere Transcribe, full size** on the Models page.
  It's a larger download and [clearly more accurate](models.md#speech). For names and jargon, correct the word once, right where you typed it or in the history.
- **The text needs too much fixing:** check that a clean-up model is downloaded and in use. The dot at the bottom left of the window says "with clean-up".
- **Anything else:** [tell us](https://github.com/librewispr-org/librewispr-app/issues). A daily Flow user who couldn't switch is the most useful report we can get.
