# LibreWispr and Wispr Flow

Checked on **25 December 2026**. The facts about Flow come from Wispr's own pages, linked below, and may have changed since. We haven't tested the two side by
side, so this page says nothing about which one hears you better. LibreWispr is an independent project. It isn't affiliated with Wispr or endorsed by it.

## Which one should I use?

**Choose Flow** if you want dictation on your phone, one of the many languages that LibreWispr's models don't know, or words shared across a team. LibreWispr has none of those.

**Choose LibreWispr** if you want your voice to stay on your own computer, to dictate without internet, to pay nothing, or to be able to read and change the code.

## Side by side

| | LibreWispr | Wispr Flow |
| --- | --- | --- |
| Price | Free, all of it | Free with a [weekly word limit](https://docs.wisprflow.ai/articles/4760791189-free-tier-weekly-word-cap-and-bonus-words-remove-desktop-trial-experiment). Pro is [$15 a month, or $12 a month paid yearly](https://wisprflow.ai/pricing) |
| Where speech is processed | On your computer. Or on your own server or an API, if you choose | [In the cloud](https://docs.wisprflow.ai/articles/4048537120-what-to-expect-from-flow-accuracy-and-known-limitations) |
| Without internet | Works, once the models are downloaded | [Saves the recording, so you can retry when you're back online](https://docs.wisprflow.ai/articles/4048537120-what-to-expect-from-flow-accuracy-and-known-limitations) |
| Account | None | [Needed to set it up](https://docs.wisprflow.ai/articles/6059562140-install-wispr-flow-on-linux) |
| Source code | [Open](https://github.com/librewispr-org/librewispr-app), GPL-3.0-or-later | [Closed](https://wisprflow.ai/terms-of-service) |
| Windows | 10 and 11 | [10 and 11](https://docs.wisprflow.ai/articles/1036674442-supported-devices-and-system-requirements) |
| macOS | 14 or later | [12 or later](https://docs.wisprflow.ai/articles/1036674442-supported-devices-and-system-requirements) |
| Linux | X11, and Wayland (new: tested on GNOME, KDE Plasma 6 and Sway), as a .deb or AppImage | [X11 and Wayland, as an AppImage](https://docs.wisprflow.ai/articles/6059562140-install-wispr-flow-on-linux) |
| Languages | [30 on your computer](models.md#speech): 14 with the recommended model, and 16 more European ones with another | [Over 100](https://docs.wisprflow.ai/articles/3191899797-use-flow-with-multiple-languages), by its own account |
| Taking your words with you | One file for every spreadsheet, at any time | [A copy of your data, on request](https://docs.wisprflow.ai/articles/8254696706-data-requests-get-a-copy-of-your-data-or-ask-us-to-delete-it) |
| New versions | [It tells you](install.md#new-versions), if you want. You install them | [Installed by itself](https://docs.wisprflow.ai/articles/2363354003-why-wispr-flow-waits-to-install-updates-while-you-re-using-it) |
| Phones and tablets | No | [iPhone, iPad and Android](https://docs.wisprflow.ai/articles/1036674442-supported-devices-and-system-requirements) |
| Learns your words | From your name and words as you say them once, from corrections in its history or right where you typed, from how you talk, and from a folder of notes if you allow it | [From the spelling fixes you make in the text box](https://wisprflow.ai/data-controls) |
| Style for each kind of app | Yes, and your own instructions with a general language model | [Yes, from a set of styles](https://docs.wisprflow.ai/articles/2368263928-how-to-setup-flow-styles) |
| Editing by voice | Yes, with a general language model | [Yes, on Mac and Windows with a paid plan or trial](https://docs.wisprflow.ai/articles/4816967992-how-to-use-command-mode) |
| Meetings | A transcript with times, and [written notes](recordings.md#written-notes) with a summary and to-dos, made on your computer. Both sides of a call. [Speakers told apart](recordings.md#who-said-what), with names that you confirm | [Both sides](https://wisprflow.ai/notetaker), [speaker names](https://docs.wisprflow.ai/articles/4091106439-the-live-transcript-in-notetaker-beta) and [a summary](https://docs.wisprflow.ai/articles/1422535682-flow-summaries-in-notetaker-beta) |
| Audio and video files | Turned into text | [Not supported](https://docs.wisprflow.ai/articles/7689167034-can-i-upload-audio-files-to-wispr-flow-for-transcription) |
| Coding agents | [They can ask you by voice, search your dictations and recordings, and pick up a closed session](agents.md) | [They can read your meetings, but not your dictations](https://docs.wisprflow.ai/articles/9551372685-connect-an-mcp-client-to-wispr-flow-remote-mcp-server) |
| Several devices | [Words, snippets, styles and, if you want, history](sync.md), through a server you run yourself. It can't read them. New, and not audited yet | [Dictionary and snippets are shared between your devices](https://docs.wisprflow.ai/articles/5284722493-sync-flow-across-your-devices) |
| Teams | No | [Shared words, single sign-on and admin controls](https://wisprflow.ai/pricing) |

Spotted something wrong or out of date? [Open an issue](https://github.com/librewispr-org/librewispr-app/issues/new/choose) and we'll fix it.
