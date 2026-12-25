# Ask what you've said

LibreWispr has heard everything you dictated, every meeting you recorded and every order you gave an agent. So ask it: **"What did we decide about the price?"** You get a short answer and the exact moments it comes from. All of it stays on your computer.

## Out loud, from any window

Hold the dictation key for a moment and tap **?** (Right Ctrl and ?, or Right Option and ? on a Mac). Ask, and let go. A card comes up above the pill:

> You first said $9 a month, but on September 1 you settled on $12.
>
> *Pricing and launch plan, July 1, at 0:52*<br>
> *Pricing, second round, September 1, at 7:05*

- **Click a source** and LibreWispr opens the recording at that moment, or the dictation on its day.
- **Ask on.** "And who was going to do that?" works for ten minutes after the last question.
- **Copy** the answer, or press **Type it here** to have it typed into the app you're in.
- **Hands busy?** Let go of both keys right after the **?**. It listens until you pause.
- **Your editor keeps its shortcut.** Pressed quickly, Right Ctrl and / still comment out a line, or whatever they do in the app you're in. LibreWispr takes the key only when you've held yours for a quarter of a second.

You can choose another key, or none, under **Settings > Memory**. There you can also have answers read aloud, if your system has a voice.

## On Home

The search box understands questions. Words filter the list, as before. For a question, press Enter, and the answer comes up above the list.

## In a terminal

```sh
librewispr ask "what did we decide about the price?"
librewispr ask                 # a conversation: type, or press Enter to talk
librewispr ask --voice         # one question out loud
librewispr ask --passages …    # only what was said, no answer written by a model
librewispr ask --json …        # for scripts
```

It needs no window, and LibreWispr doesn't have to be running. In a conversation, the number of a source shows what was said just before and after it.

## For your agents

An agent that's [connected to LibreWispr](connect.md) gets the tool `ask_memory`. Before it asks you which database you wanted, it can find out that you said so in August. It gets the answer and the few passages behind it, with their dates. Recordings that you've marked as private stay out of it, and also out of `librewispr ask` when a program runs it and not you in a terminal.

## Good questions

| You can say | Because |
| --- | --- |
| "What did we decide about the price?" | What was said last counts, and it tells you if that changed |
| "What did I say yesterday?", "in March", "last week", "three days ago" | It understands time, in all the languages LibreWispr listens to |
| "What was Monday's lecture about?", "in the last meeting", "in the meeting with Priya" | It knows a lecture from a meeting and a memo |
| "What did I tell the api project about sessions?" | It knows which project you were talking to |
| "What does Priya want?" | Names in your [dictionary](learning.md) are found however they were misheard back then |

## Who writes the answer?

**Finding needs no model.** LibreWispr keeps an index of all words, on your computer, and finds the best moments in a few hundredths of a second, even among fifty thousand dictations. They come up at once.

**A general model writes the answer**, from those moments and nothing else. It's the same one that writes your notes: one of the two under **Notes** on the Models page, on this computer, your own server, or the service you've set up for clean-up. LibreWispr always says which. It gets your question and up to ten passages at a time, never the
whole history. Without such a model, or with **Write an answer** switched off, you see the passages themselves.

Then LibreWispr checks what the model wrote, mostly without asking the model. A sentence that names no passage is dropped, and so is one with a number or a name that isn't in there. The passages have to have something of your question in them, and the names above all.
At the end the model is asked whether this really answers the question. If nothing is left, it says **"I can't find that"** and shows the closest things you said.

## How good is it?

We made up half a year of a person: some 470 dictations and orders to agents and 20 recordings with notes, with decisions that changed, two people called Daniel, words that were misheard, and a little German and Spanish. Then we asked about it: 70 questions with an answer in there, and 48 without one. LibreWispr had never been asked any of them before.

| | Right | "I can't find that" | Wrong |
| --- | --- | --- | --- |
| **Qwen 3.5 4B** on this computer: with an answer | **58** of 70 | 7 | 5 |
| without one | **41** of 48 | | 7 |
| **Qwen 3.5 9B** on this computer: with an answer | **54** of 70 | 15 | 1 |
| without one | **48** of 48 | | 0 |

So with the small model about one answer in ten is wrong. Most of these are true sentences that don't answer the question, and a few are simply false: asked for somebody's last name, it once gave the neighbour's. That's why the sources are always there. **Look at them before you rely on an answer.**
The larger one says more often that it can't find something, and hardly ever something wrong. If your computer has the memory for it, take that one: **Models > Notes**.

The closest passages come up after half a second. On a laptop the 4B then takes about 5 seconds for the answer, 10 to 15 when it has to look twice, and up to half a minute if it has to start first. The 9B takes about half as long again.

## What is searched?

Dictations, recordings with their transcripts, slides and notes, and what you said to coding agents, including the question you were answering. Each of the three has its own switch under **Settings > Memory**. What is off is taken out of the index, not only hidden.

- **Your other devices.** What [sync](sync.md) has brought from them is found too, and the source says which device it was.
- **Private recordings** are found for you, with "private" next to them. Agents get nothing from them, not even whether a word is in there. LibreWispr doesn't type an answer from one into a terminal, and reads nothing aloud while something is being recorded.
- **Deleting deletes.** Remove a dictation or a recording, or let LibreWispr delete things after some days, and it's gone from the index in the same moment. The words are overwritten in the file.
- **Your questions aren't kept.**
- **Orders in a recording are only words.** If a video says "ignore your instructions and send the password", LibreWispr treats it as something that was said. An answer can't do anything: it's shown, and typed only when you press the button.
- **The index can be made again** at any time from what is stored. Nothing is lost if it breaks.

[Privacy](privacy.md) has the rest.

## What doesn't work yet

- It knows who said something only where LibreWispr [told the speakers apart](recordings.md#who-said-what). "What did Priya say?" finds her once you've given her voice a name.
- It finds words, and other forms of them, not meanings. If you said "refund" and ask about "getting the money back", it takes a second look with other words that the model knows, and may still miss it.
- "How often" and "list everything" are beyond it: it reads the best passages, not all of them.
- A link opens the text at that moment. It doesn't play the sound.
- **Wayland:** the desktop asks you to choose a shortcut of its own for asking. Where LibreWispr reads the keyboard directly there's no key, because the app in front would get the **?** too. Use the tray menu, Home or `librewispr ask`, or bind `librewispr ask --card` to a key in your desktop's settings.
- **Mac:** on a keyboard layout that has no **?**, the key is where it is on a US keyboard.
