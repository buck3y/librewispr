# Editing by voice

Select some text in any app, hold **Shift and the dictation key** (Shift + Right Ctrl, or Shift + Right Option on a Mac), and say what you want done
with it. When you let go, the result replaces the selection.

> "Make this shorter." "Turn this into bullet points." "Translate this to Spanish." "Rename x to total."
> "Reply saying Thursday works, but not before two."

With nothing selected, it writes at the cursor: "Write a short thank-you note to the team."

- It needs a general language model: one of the two under **Notes** on the Models page, Ollama, LM Studio, your own server or an API key. The small [clean-up models](models.md#clean-up) built into LibreWispr only know how to tidy dictation.
- You can press the two keys in either order. The pill shows a pen while you're talking.
- Didn't like it? The app's own undo (Ctrl+Z) brings your text back.
- In a terminal the result is typed at the prompt, because a terminal can't replace what's on the screen.
- If you select more than about 4,000 words, LibreWispr asks you to choose less.

Unlike dictation, editing gives the model a free hand, so read the result before you send it.

## Put the last one right

One word is wrong in what LibreWispr just typed? **Hold the dictation key and press J** (Right Ctrl + J, or Right Option + J on a Mac). A small card opens with the text, and the cursor at its end. Put the word right and press
Enter. Your history has the right version now, and LibreWispr has [learned from it](learning.md).

- **Tab** goes to the words LibreWispr wasn't sure of: unusual ones it hasn't learned yet, and names. Then just type, or hold the dictation key and say it.
- **Enter** saves, **Escape** closes. Shift + Enter makes a new line.
- **Without the key:** right-click the pill, or the icon in the panel, and choose *Fix*. On Wayland, put `librewispr fix` on a key of your choice.
- **Another letter** instead of J: Settings, *Key for fixing the last one*.

**What happens to the text you were typing in?** On Linux with X11, LibreWispr puts it right there as well, but only if nothing else can happen: the same window is in front, you haven't typed or clicked since, and what stands
before the cursor is exactly what LibreWispr typed. It replaces the text from the wrong word on. In every other case it leaves your document alone, puts the right version on the clipboard and says so. That's always the case

- in terminals, code editors, spreadsheets, LibreOffice and remote desktops
- when a line break comes after the wrong word
- in text that runs from right to left, and for more than 500 characters
- on Windows, macOS and Wayland, for now

Why J? A shortcut with the right Ctrl key is lost to other apps, so it has to be one nobody misses there. Ctrl + J opens the downloads in a browser and a panel in some editors, and the left Ctrl key still does that. J has a
bump you can feel, and one hand can press both keys. M for "mistake" would be nicer to remember, but it's next to N, and a slip there would start taking notes of the window you're in.
E, F, B, K and L are used all the time, W closes a tab, and Backspace deletes a word.

## Say "press enter"

Turn this on in Settings and end a dictation with "press enter" to send it: "Sounds good, see you there, press enter." It's off to begin with,
because it can send something you'd have liked to read first.

## When a window takes no paste

Remote desktops, the consoles of virtual machines and some login windows ignore a paste. Right-click the pill and choose **Type it out, key by key**, or run `librewispr type`: LibreWispr then presses a key for every character of your last dictation, about 60 a
second. Escape stops it. A line break becomes the Enter key, so take care in a terminal.
