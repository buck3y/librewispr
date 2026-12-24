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

1. **Your corrections.** On the Home page, point at a dictation and choose the pen. Fix the word and press Enter. One correction is usually
   enough. If you undo something LibreWispr changed, it learns that too.
2. **How you talk.** An unusual word that turns up in three dictations is added by itself.
3. **Your notes**, if you want. On the Dictionary page, choose a folder of your own writing, and LibreWispr picks out names and terms. It
   reads Markdown and text files, skips code blocks, links and hidden folders, and keeps only the words.
4. **Words you add yourself** on the Dictionary page.

## What it doesn't do

It never reads your keyboard, your screen or what's in other apps. (In a terminal it does look at the names of files and functions in the open folder, only for the dictation at hand. See [terminals](agents.md).) Everything it learns is in one file on your computer (see
[privacy](privacy.md)). If you use a cloud clean-up model, up to 40 of your words are sent along with each dictation so it can spell them.
You can delete any word, turn learning off, or make it forget everything in Settings.
