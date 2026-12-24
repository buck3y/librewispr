# Privacy

Sotto has no account, no analytics and no server of its own. What leaves your computer depends only on the models you choose.

| You choose | What is sent, and where |
| --- | --- |
| Built-in speech and clean-up models | Nothing |
| Ollama or LM Studio | Nothing |
| Your own server | Audio or text, to that address only |
| An API key (OpenAI, Groq, Anthropic, OpenRouter) | Speech: your audio. Clean-up: the transcript, the kind of app you're typing in (such as "an email"), and up to 40 words from your dictionary |

The built-in models, and the engine for clean-up, are downloaded once, from Hugging Face and GitHub.

**On your computer** Sotto keeps your settings (with any API keys) and one database with your history, recordings, dictionary and snippets.
Both can be read only by your user account. They aren't encrypted, so use disk encryption if others can get at the computer. API
keys can be kept elsewhere: enter `$VARIABLE` or `!command` instead of the key.

| | Settings | Database |
| --- | --- | --- |
| Linux | `~/.config/sotto` | `~/.local/share/sotto` |
| macOS | `~/Library/Application Support/Sotto` | the same folder |
| Windows | `%APPDATA%\Sotto` | `%LOCALAPPDATA%\Sotto` |

**Coding agents.** If you add Sotto to an agent, that agent can read your dictations and recordings and passes what it reads to its own model. Nothing is shared until you add one. An agent connected with `sotto connect`
also tells Sotto which folder it works in, so that names from the project are spelled right. That stays in memory. Its questions come to Sotto on your computer, and only your answer goes back. Sotto never reads an agent's
screen. To see when you've answered in the terminal, it looks for the result in the session's log. What Sotto is doing (ready, listening or tidying up), and nothing about what you say, is in one small file in its cache folder,
for the mark in your terminal. See [terminals and agents](agents.md).

**Asking what you've said.** For this, Sotto keeps an index of the words in your history and recordings, in the same database. Searching it happens on your computer. To write an answer, your question and up to ten passages at a time go to the general model you
use: the one on this computer, your own server, or the service whose API key you entered. Sotto says which, next to every answer and in Settings, and there's a switch to do without. Three more switches keep dictations, recordings or work with agents out of the index.
What you delete is gone from the index at once, and overwritten in the file. Questions aren't stored. An agent that asks gets an answer and the passages behind it. See [Ask what you've said](memory.md).

**The keyboard.** To notice your dictation key, Sotto gets told about every key press, as any app with a global shortcut does. It checks whether
the key is the dictation key, Space, Escape or the key for asking, and otherwise notes only that *something* was pressed. Which key it was is never
stored, logged or sent. The code is in [`sotto/desktop`](../sotto/desktop).

**Sound.** While you talk, a copy of the sound is kept next to the database, and deleted the moment it has become text. If a dictation fails, or the computer
stops halfway, that copy stays so you can try again from the history, until you do or delete it. With history off, dictations are never written to disk. Long recordings are saved piece by piece and each piece is deleted once it's text, unless you choose to keep them.

**The clipboard.** Sotto pastes your text through the clipboard, then puts back what you had there. The entry is marked so that clipboard
managers skip it.
