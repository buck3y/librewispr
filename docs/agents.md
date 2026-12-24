# Terminals and coding agents

## Dictate into a terminal

Hold the dictation key and talk, as anywhere else. Two things are different in a terminal:

- **Names come out the way your project spells them.** Say "open engine dot py and fix the read selection function" and you get
  `open engine.py and fix the read_selection function`. Sotto looks at which folder the terminal is in and reads the file names there, and the names of functions and classes in recently changed files.
  That stays on your computer and nothing is stored. A function's name needs a word such as "function", "method" or "class" next to it, or at least three words, so that
  ordinary sentences are left alone. You can turn this off in Settings. On Linux with X11 it works in any terminal. On Wayland, Windows and macOS, and over SSH, a [connected agent](https://github.com/buck3y/sotto-cli/blob/main/docs/connect.md) tells Sotto the folder.
- **Tools are spelled right from the first day.** "Cube control" becomes `kubectl`, "engine x" becomes nginx, and "git hub" becomes GitHub. Sotto knows about 200 names, and only changes what can't mean anything else: "cores headers" becomes CORS headers,
  but a computer with eight cores keeps them. It works in terminals, editors and AI chats, in English, and can be turned off in Settings. In our test with sentences it hadn't seen, 55% of the names came out exactly right instead of 30%.
- **Long dictations are pasted in short parts**, so that agents such as Claude Code show your words instead of "[Pasted text]".

## Answer your agents from any window

When an agent has a question or needs your permission, a card appears above the pill. It opens no microphone and takes no focus, so carry on until you're ready. Then **hold Alt and the dictation key**
(on a Mac, Command and the dictation key), say your answer and let go. It goes to that agent, and the next card appears. A normal dictation, without Alt, still goes to the app you're in, cards or not.
The agent has to tell Sotto when it needs you, through [hooks in its settings](https://github.com/buck3y/sotto-cli/blob/main/docs/agents.md#the-hooks-behind-it), which `sotto connect` puts there.

- **Later:** hold the two keys and press Esc before you've said anything, or click the ×. The question is still open in the agent's own terminal, and as long as it is, the resting pill shows a small lavender bar.
- **In the terminal:** Claude Code's own prompt stays there too. Answer it there and the card goes away by itself. Codex shows its own once you've set the card aside, or after two minutes.
- **Choices** are numbered: hold the two keys and press 1 for the first. You can also click one, read it out loud, or answer with something else altogether.
- **Can't hold two keys?** Click **Answer** and talk, then press the pill's stop button.
- **Too late?** If the agent has moved on while you were talking, your words go nowhere, and a button copies them.

What you said is kept in your history, like any dictation.

### Permission is harder to give than an answer

| The agent wants to | What it takes |
| --- | --- |
| Read files of the project, run its tests or build it, with a plain command | A clear "yes", or the key press below |
| Anything else: delete, install, push, publish, fetch, edit, or any command that Sotto doesn't know to be harmless | Hold the two keys and press Enter |
| Something too long to show on the card | Only the terminal |

"Okay", "sure" and "go ahead" decide nothing. "No" refuses, and so does anything longer, such as "use yarn instead": the agent is told what you said. The card shows the exact command, not the agent's description of it.
Characters that can't be seen are written out, and ↵ marks a line break that could pass for a wrapped line. The digits only pick answers, they never allow anything. There's no "always allow". The list of harmless commands is short on purpose, and it's in [`sotto/consent.py`](../sotto/consent.py).
It knows whole commands, not just their first word: `make test` is on it, `make test deploy` isn't. A test or a build runs whatever the project's own scripts say, and may fetch the packages the project lists, so say yes only
in projects you trust.

## Say who

With no card waiting, hold the same two keys and start with a name: "api, run the tests again". The card shows "→ api" and your words for a second and a half, and Esc stops it. Then it's sent, with Enter, and you never left your window.
Without a name it goes to the agent you spoke to last, shown the same way. If the name could be two agents, or none, Sotto asks: click one, or hold the keys again and say it.

An agent is called what you named it in Herdr, or its tmux window, or else its project's folder. Agents are found in:

| | |
| --- | --- |
| [Herdr](https://herdr.dev), the terminal version | Herdr refuses text for an agent that has a question open |
| tmux, the server you get by typing `tmux` | tmux can't tell whether a question is open, so Sotto goes by the agent's hooks. When it hasn't heard from an agent yet, it asks before it sends |

## What doesn't work yet

- **Wayland:** cards appear, but the reply key doesn't work there, because a Wayland desktop lets no app keep a key from the others. Click **Answer** on the card and talk. What needs a key press has to be allowed in the terminal, and "say who" isn't available.
- **Windows and macOS:** the cards and the reply key are there but new. Try them on something unimportant first.
- **Agents:** Claude Code asks questions and permission through cards. Codex only asks permission, and since it mostly asks to leave its sandbox, that always takes the key press. Other agents can use the [`ask_by_voice` tool](https://github.com/buck3y/sotto-cli/blob/main/docs/agents.md#what-agents-can-read).
  One prompt of Claude Code never reaches its hooks: the one for a sandboxed command that wants to use the network.
- **Terminals:** other terminals, tmux servers with a name of their own and Herdr's new app aren't searched for agents. Their questions still come through.
- **Yes and no** are understood in English. In other languages use the key.
- `claude -p`, which scripts use, puts up no cards: there may be nobody to answer them.

## The `sotto` command

Sotto Desktop brings a command along. `sotto connect` plugs Sotto into Claude Code, Codex, Antigravity, OpenCode, Pi and other agents on this computer, shows a small mark in each while you dictate, and can be undone. `sotto listen` prints what
you say, and `sotto recap` starts a closed session again with everything you said in it:

```sh
sotto connect
claude "$(sotto listen)"
claude "$(sotto recap)"
```

It is a project of its own, [Sotto CLI](https://github.com/buck3y/sotto-cli), and everything about it is explained there: [what agents can read](https://github.com/buck3y/sotto-cli/blob/main/docs/agents.md#what-agents-can-read), [what `connect` changes](https://github.com/buck3y/sotto-cli/blob/main/docs/connect.md), and how it works over SSH.
If you live in the terminal and don't want a window at all, you can use it without this app.

| Installed with | The command |
| --- | --- |
| `.deb` | `sotto` |
| The installer script | `sotto`, in `~/.local/bin` |
| AppImage | the AppImage file itself, such as `~/Sotto.AppImage listen` |
| macOS | `/Applications/Sotto.app/Contents/MacOS/Sotto` |
| Windows | `%LOCALAPPDATA%\Programs\Sotto\sotto-cli.exe` |
| Source | `uv run sotto` |

If you have Sotto CLI as well, installed by itself, both work with this app, whatever their age. `sotto --version` shows which one you are using, and which app is running.

When the window in front is a terminal with a connected agent, the resting pill makes room, because the mark there shows the same.
