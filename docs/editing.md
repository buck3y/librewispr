# Editing by voice

Select some text in any app, hold **Shift and the dictation key** (Shift + Right Ctrl, or Shift + Right Option on a Mac), and say what you want done
with it. When you let go, the result replaces the selection.

> "Make this shorter." "Turn this into bullet points." "Translate this to Spanish." "Rename x to total."
> "Reply saying Thursday works, but not before two."

With nothing selected, it writes at the cursor: "Write a short thank-you note to the team."

- It needs a general language model: one of the two under **Notes** on the Models page, Ollama, LM Studio, your own server or an API key. The small [clean-up models](models.md#clean-up) built into Sotto only know how to tidy dictation.
- You can press the two keys in either order. The pill shows a pen while you're talking.
- Didn't like it? The app's own undo (Ctrl+Z) brings your text back.
- In a terminal the result is typed at the prompt, because a terminal can't replace what's on the screen.
- If you select more than about 4,000 words, Sotto asks you to choose less.

Unlike dictation, editing gives the model a free hand, so read the result before you send it.

## Say "press enter"

Turn this on in Settings and end a dictation with "press enter" to send it: "Sounds good, see you there, press enter." It's off to begin with,
because it can send something you'd have liked to read first.

## When a window takes no paste

Remote desktops, the consoles of virtual machines and some login windows ignore a paste. Right-click the pill and choose **Type it out, key by key**, or run `sotto type`: Sotto then presses a key for every character of your last dictation, about 60 a
second. Escape stops it. A line break becomes the Enter key, so take care in a terminal.
