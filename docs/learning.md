# How LibreWispr learns your words

Speech models know everyday language. They don't know your sister's name, your company's products or the tools you use, so they
write down whatever sounds closest. LibreWispr fixes that after the fact, the way a phone keyboard fixes typing.

For each short stretch of what was heard, it compares the sound with every word it knows you use, and weighs up:

- how alike they sound ("Quen" and "Qwen" are the same sound, "Cooper Netties" is close to "Kubernetes")
- how often you say that word, and which words you usually say near it
- whether you've corrected this mistake before
- how ordinary the words are as they stand. "Silver bullet" is normal English, so it takes more evidence to turn it into
  "SilverBullet" than to turn "Ghosty" into "Ghostty"

If it's sure, it fixes the word. If it's only likely, it passes the idea to the clean-up model, which can tell from the
sentence whether it fits.

## Where it learns from

1. **Your corrections.** Hold the dictation key and press J to [put the last one right](editing.md#put-the-last-one-right). For older ones, point at a dictation on the Home page and choose the pen. Fix the word and press Enter.
   One correction is usually enough. If you undo something LibreWispr changed, it learns that too.
   You can also correct the word where it was typed, in any app, and LibreWispr asks whether to add it to your dictionary. More on that [below](#when-it-asks).
2. **How you talk.** An unusual word that turns up in three dictations is added by itself. Only in English: LibreWispr has a list of everyday English words, and in other languages it couldn't tell a name
   from a word that everybody uses.
3. **Your notes**, if you want. On the Dictionary page, choose a folder of your own writing, and LibreWispr picks out names and terms. It
   reads Markdown and text files, skips code blocks, links and hidden folders, and keeps only the words. From files that aren't in English, it takes only words written like no other, such as "SilverBullet".
4. **Words you add yourself** on the Dictionary page.

## When it asks

Change "kira" to "Kyra" right after a dictation, and the pill asks: "Add “Kyra” to your dictionary?" It doesn't matter where in the text the word is, whether you use Backspace, highlight the word with Shift and the arrow
keys and type over it, or type the new one in front of it, and whether you've dictated more since. On Linux with X11, you can also highlight the word with the mouse.

- **Add** puts the word into your dictionary, and "kira" becomes "Kyra" from then on. If what was heard is a name or word that others may mean, the question says so: "From then on, every “Sarah” becomes “Sara”."
- **Closing the question** is a no. LibreWispr doesn't ask about these two words again. If you say nothing, it asks up to three times until it's started again.
- **It doesn't ask when you only changed your mind.** Monday to Tuesday, Mark to Mike, "report" to "reports", a typing mistake, and everyday words in general are left alone. From one common name to another, it asks only if
  both sound the same, such as Mark and Marc.
- **Everyday words stay what they are.** After a yes to "Marc" for "Mark", you can still "mark it as done". After "Claude" for "cloud", "ask cloud to fix it" is put right, and "in the cloud" isn't. Where it can't be told, the
  clean-up model decides.
- **In other languages** it asks only about names that sound almost the same.

This works on Windows, macOS and Linux with X11. On Wayland, no app can follow keys.

## Names in the title of a chat

When you dictate into a chat or an email, LibreWispr looks at the title of that window. If it says "Priya Raghunathan | Microsoft Teams", then "pria" becomes "Priya" in this one dictation, and so does your own name from the
settings. This needs an unusual name and an English sentence.

These names are never stored. They aren't sent anywhere either: if your clean-up model is a server on the internet, LibreWispr puts them right after the text has come back. Titles of private browser windows, and of windows
that ask for a password, are left alone. Chrome, Brave, Safari and other browsers don't say which windows are private, so in those no title is used at all: it works in Firefox, in Edge, and in the apps
of Slack, Teams, Outlook and others. Wayland shows no titles.

## How you like things written (early version)

Words are half of it. The other half is habits: you say "blood pressure" and always make it "BP", or you want "2.8 mm", "the Claimant" and "back & sides".
Turn on **Settings > Learn overnight** and LibreWispr goes over your corrections while the computer is plugged in and nobody has touched it for ten minutes. It takes a minute at most, and
stops at once when you come back.

- **What it learns** are small replacements, seen in at least two of your corrections. Numbers stand for any number, so "number 42" to "#42" teaches it "#7" as well.
- **Where it uses them:** only in the kinds of text you corrected. "Patient" can become "pt" in your notes and stay "patient" in your email.
- **What it never learns:** leaving out something you said, or changing a number.
- **It has to prove itself.** Before anything is used, LibreWispr tries it on corrected dictations it hasn't learned from. If that doesn't save you work compared with the day before, it's thrown away.
- **You can see it and take it back.** The Home page lists what was learned, with a way to delete one line or undo the whole night. All of it is on the Dictionary page too. LibreWispr doesn't
  learn again what you've deleted.

In the same night LibreWispr tries something else: it lets your clean-up model tidy up to twenty of your corrected dictations again, and shows it how you corrected the three most similar ones
before. If that brings it closer to what you wanted, it goes on doing so. This takes about half a minute, and happens only with a model on this computer or in your home network. A number or
an unusual word that comes from an earlier dictation and not from this one is refused.

If you [sync](sync.md), habits go to your other devices like the words in your dictionary, and so does what you deleted. Each device goes over its own corrections. Recordings are never learned from this way, and
private ones don't even teach it words.

It learns from your corrections, so the more you put right, the more it helps. How well it works, and how that was measured, is in [research/overnight](../research/overnight/README.md).

## What it doesn't do

To learn words, it never reads your screen or what's in other apps, apart from the title of the window ([on macOS and Windows it looks at the text at the cursor](privacy.md) for another reason), and it looks at what you type in one case only: when you change something right after a dictation, it follows those keys on its own copy of the
dictated text. It begins with a key such as Backspace or an arrow, and ends with the first key that means anything else, with Enter, with a click, or once you've typed five words in a row. What was typed is compared with what was dictated and
then forgotten, and nothing is kept unless you say yes. On Linux with X11, where every app can see what is highlighted, it also looks at what you highlight with the mouse in that window for up to ten minutes after a dictation, and goes on only if
it's a word of the dictated text. You can switch this off with **Settings > Notice words I put right**. (In a terminal it does look at the names of files and functions in the open folder, only for the dictation at hand. See [terminals](agents.md).) Everything it learns is in one file on your computer (see
[privacy](privacy.md)). If you use a cloud clean-up model, up to 40 of your words are sent along with each dictation so it can spell them.
What was learned overnight stays on your computer or in your home network. You can delete any word, turn learning off, or make it forget everything in Settings.
