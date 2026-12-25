# Terminals and coding agents

## Dictate into a terminal

Hold the dictation key and talk, as anywhere else. Two things are different in a terminal:

- **Names come out the way your project spells them.** Say "open engine dot py and fix the read selection function" and you get
  `open engine.py and fix the read_selection function`. LibreWispr looks at which folder the terminal is in and reads the file names there, and the names of functions and classes in recently changed files.
  That stays on your computer and nothing is stored. A function's name needs a word such as "function", "method" or "class" next to it, or at least three words, so that
  ordinary sentences are left alone. You can turn this off in Settings. On Linux with X11 it works in any terminal. On Wayland, Windows and macOS, and over SSH, a [connected agent](connect.md) tells LibreWispr the folder.
- **Tools are spelled right from the first day.** "Cube control" becomes `kubectl`, "engine x" becomes nginx, and "git hub" becomes GitHub. LibreWispr knows about 200 names, and only changes what can't mean anything else: "cores headers" becomes CORS headers,
  but a computer with eight cores keeps them. It works in terminals, editors and AI chats, in English, and can be turned off in Settings. In our test with sentences it hadn't seen, 55% of the names came out exactly right instead of 30%.
- **Long dictations are pasted in short parts**, so that agents such as Claude Code show your words instead of "[Pasted text]". In the terminal of an editor such as VS Code, a long text may still be shortened.
- **A copied screenshot is still there after you dictate.** LibreWispr uses the clipboard to paste your words, and puts the picture back afterwards. Paste it before or after your words, wherever you want it.
  If you prefer, LibreWispr pastes a new screenshot before your words by itself: turn on **Paste a new screenshot before my words** in Settings. This works in Claude Code, OpenCode, Pi and other agents that take pictures from the clipboard, also inside herdr and tmux, once for each picture and only within three minutes. It does not work on Wayland, where programs cannot see which window is in front.

## Answer your agents from any window

When an agent has a question or needs your permission, a card appears above the pill. It opens no microphone and takes no focus, so carry on until you're ready. Then **hold Alt and the dictation key**
(on a Mac, Command and the dictation key), say your answer and let go. It goes to that agent, and the next card appears. A normal dictation, without Alt, still goes to the app you're in, cards or not.
The agent has to tell LibreWispr when it needs you, through [hooks in its settings](#the-hooks-behind-it).

- **Later:** hold the two keys and press Esc before you've said anything, or click the ×. The question is still open in the agent's own terminal, and as long as it is, the resting pill shows a small gold bar.
- **In the terminal:** Claude Code's own prompt stays there too. Answer it there and the card goes away by itself. Codex shows its own once you've set the card aside, or after two minutes.
- **Choices** are numbered: hold the two keys and press 1 for the first. You can also click one, read it out loud, or answer with something else altogether.
- **Can't hold two keys?** Click **Answer** and talk, then press the pill's stop button.
- **Too late?** If the agent has moved on while you were talking, your words go nowhere, and a button copies them.

What you said is kept in your history, like any dictation, with the question you were answering.

### Permission is harder to give than an answer

| The agent wants to | What it takes |
| --- | --- |
| Read files of the project, run its tests or build it, with a plain command | A clear "yes", or the key press below |
| Anything else: delete, install, push, publish, fetch, edit, or any command that LibreWispr doesn't know to be harmless | Hold the two keys and press Enter |
| Something too long to show on the card | Only the terminal |

"Okay", "sure" and "go ahead" decide nothing. "No" refuses, and so does anything longer, such as "use yarn instead": the agent is told what you said. The card shows the exact command, not the agent's description of it.
Characters that can't be seen are written out, and ↵ marks a line break that could pass for a wrapped line. The digits only pick answers, they never allow anything. There's no "always allow". The list of harmless commands is short on purpose, and it's in [`sotto/consent.py`](../sotto/consent.py).
It knows whole commands, not just their first word: `make test` is on it, `make test deploy` isn't. A test or a build runs whatever the project's own scripts say, and may fetch the packages the project lists, so say yes only
in projects you trust.

## Say who

With no card waiting, hold the same two keys and start with a name: "api, run the tests again". The card shows "→ api" and your words for a second and a half, and Esc stops it. Then it's sent, with Enter, and you never left your window.
Without a name it goes to the agent you spoke to last, shown the same way. If the name could be two agents, or none, LibreWispr asks: click one, or hold the keys again and say it.

An agent is called what you named it in Herdr, or its tmux window, or else its project's folder. Agents are found in:

| | |
| --- | --- |
| [Herdr](https://herdr.dev), the terminal version | Herdr refuses text for an agent that has a question open |
| tmux, the server you get by typing `tmux` | tmux can't tell whether a question is open, so LibreWispr goes by the agent's hooks. When it hasn't heard from an agent yet, it asks before it sends |

## What doesn't work yet

- **Wayland:** cards appear, but the reply key doesn't work there, because a Wayland desktop lets no app keep a key from the others. Click **Answer** on the card and talk. What needs a key press has to be allowed in the terminal, and "say who" isn't available.
- **Windows and macOS:** the cards and the reply key are there but new. Try them on something unimportant first.
- **Agents:** Claude Code asks questions and permission through cards. Codex only asks permission, and since it mostly asks to leave its sandbox, that always takes the key press. Other agents can use the `ask_by_voice` tool below.
  One prompt of Claude Code never reaches its hooks: the one for a sandboxed command that wants to use the network.
- **Terminals:** other terminals, tmux servers with a name of their own and Herdr's new app aren't searched for agents. Their questions still come through.
- **Yes and no** are understood in English. In other languages use the key.
- `claude -p`, which scripts use, puts up no cards: there may be nobody to answer them.

## Speak into any command

`librewispr listen` records until you press Enter, then prints the text:

```sh
claude "$(librewispr listen)"
librewispr listen >> notes.md
```

## Pick up a session that closed

Closed the wrong terminal, or did it crash? LibreWispr remembers which project each dictation was for. In the project's folder:

```sh
claude "$(librewispr recap)"
```

That starts a new session with everything you said in the last one, in order, and asks the agent to check what's been done already. `librewispr recap 2` goes one session further back. A session ends after an hour and a half
without dictating. You can also open **Home > By project** and press **Copy for a new session**, or just tell an agent that has LibreWispr to pick up where you left off.

If you [sync your history](sync.md), it also finds the last session that you had on another computer, in a folder with the same name.

It covers what you dictated, not what you typed or what the agent answered. It needs history to be on, and LibreWispr has to know the project: on Linux with X11 it always does, on Windows and macOS while an [agent is connected](connect.md). On Wayland
LibreWispr can't tell which window your words went to, so it doesn't file them under a project.

## From a call to work

A recorded call ends with notes, decisions and a to-do list. Give all of it to an agent and it can start:

```sh
claude "$(librewispr handoff)"
```

That's the newest recording; `librewispr handoff 2` is the one before. In the window, open a recording and press **Start working on this**: it lists the agents that are running in tmux or Herdr, or copies the words for any other. The agent gets a file with the notes and the full text. It's asked to say what it would start with, to do the to-dos it can do from there, and to ask before anything that can't be undone.

**What an agent reads goes to the company behind it**, unless its model runs on your own hardware. If a call has to stay with you, turn on **Private** on its page: no agent gets it through LibreWispr, by this or any other way, and a file that one got before is taken away again. That's a promise about LibreWispr, not a lock:
a program that may read all of your files can still find it.

## Let agents use LibreWispr

```sh
librewispr connect
```

plugs LibreWispr into Claude Code, Codex, Antigravity, OpenCode, Pi and other agents on this computer, shows a small mark in each while you dictate, and can be undone. [How it works, and what it changes](connect.md).

By hand, any agent that speaks [MCP](https://modelcontextprotocol.io) can start `librewispr mcp`. This is what they get:

| Tool | What it does |
| --- | --- |
| `ask_by_voice` | Puts a question on a card, and gets what you answer. Agents with [hooks](#the-hooks-behind-it) don't need it: their own questions come through |
| `ask_memory` | Asks what you said or decided, in anything you've dictated or recorded, and gets a short answer with its sources. [How it works](memory.md) |
| `recall_session` | Gets back what you said in this project's last session |
| `search_dictations` | Searches what you've dictated |
| `list_recordings`, `read_recording` | Finds and reads your long recordings |
| `add_words` | Teaches LibreWispr how to spell names from the project |

An agent you add can read everything you've dictated and recorded, and sends what it reads to its own model. Add only agents you trust with that. The microphone never starts without the pill showing.

## The hooks behind it

Agents tell LibreWispr what they need by running `librewispr hook AGENT` from their own hooks. It reads the hook's input, passes it on to the running app and prints your answer the way that agent expects it.
It takes a few hundredths of a second, and prints nothing and exits with 0 if LibreWispr isn't running or anything is wrong. Only while you have a card to answer does it wait.

**Claude Code**, `hooks` in `~/.claude/settings.json`. The command is `librewispr`, or whatever starts your copy, with `hook` and `claude-code` as its arguments:

| Event | Matcher | Timeout | For |
| --- | --- | --- | --- |
| `PermissionRequest` | none, so every tool | 14400 | Questions and approvals |
| `PostToolUse` | `AskUserQuestion` | 10 | Taking the card away when you answered in the terminal |
| `Stop` | none | 10 | "Finished" |
| `SessionStart` | `startup\|resume` | 10 | Knowing which agent is in which terminal |

```json
{"type": "command", "command": "sotto", "args": ["hook", "claude-code"], "timeout": 14400}
```

Don't use `PreToolUse` for questions: Claude Code hides its own question for as long as such a hook waits. With `PermissionRequest` the question stays in the terminal as well, and whoever answers first decides.

**Codex**, `~/.codex/hooks.json`, with the command `librewispr hook codex`:

| Event | Matcher | Timeout | For |
| --- | --- | --- | --- |
| `PermissionRequest` | none | 120 | Approvals |
| `Stop` | none | 10 | "Finished" |
| `SessionStart` | `startup\|resume` | 10 | Knowing which agent is in which terminal |

Codex only runs hooks that you have looked at and trusted, with `/hooks`. Its own prompt only appears once the hook has given up. So LibreWispr lets go after 110 seconds, and at once if you typed in that terminal
in the last 20 seconds (Linux). Codex has no hook for questions.

Tried with Claude Code 2.1.356 and Codex 0.180.

## Where the command is

| Installed with | Use |
| --- | --- |
| `.deb` | `librewispr` |
| AppImage | the AppImage file itself, such as `~/LibreWispr.AppImage listen` |
| macOS | `/Applications/LibreWispr.app/Contents/MacOS/LibreWispr` |
| Windows | `%LOCALAPPDATA%\Programs\LibreWispr\sotto-cli.exe` |
| Source | `uv run librewispr` |

LibreWispr has to be running.
