# Terminals and coding agents

## Dictate into a terminal

Hold the dictation key and talk, as anywhere else. Two things are different in a terminal:

- **Names come out the way your project spells them.** Say "open engine dot py and fix the read selection function" and you get
  `open engine.py and fix the read_selection function`. Sotto looks at which folder the terminal is in and reads the file names there, and the names of functions and classes in recently changed files.
  That stays on your computer and nothing is stored. A function's name needs a word such as "function", "method" or "class" next to it, or at least three words, so that
  ordinary sentences are left alone. You can turn this off in Settings. On Linux with X11 it works in any terminal. On Wayland, Windows and macOS, and over SSH, a [connected agent](connect.md) tells Sotto the folder.
- **Long dictations are pasted in short parts**, so that agents such as Claude Code show your words instead of "[Pasted text]".

## Speak into any command

`sotto listen` records until you press Enter, then prints the text:

```sh
claude "$(sotto listen)"
sotto listen >> notes.md
```

## Pick up a session that closed

Closed the wrong terminal, or did it crash? Sotto remembers which project each dictation was for. In the project's folder:

```sh
claude "$(sotto recap)"
```

That starts a new session with everything you said in the last one, in order, and asks the agent to check what's been done already. `sotto recap 2` goes one session further back. A session ends after an hour and a half
without dictating. You can also open **Home > By project** and press **Copy for a new session**, or just tell an agent that has Sotto to pick up where you left off.

It covers what you dictated, not what you typed or what the agent answered. It needs history to be on, and Sotto has to know the project: on Linux with X11 it always does, on Windows and macOS while an [agent is connected](connect.md). On Wayland
Sotto can't tell which window your words went to, so it doesn't file them under a project.

## Let agents use Sotto

```sh
sotto connect
```

plugs Sotto into Claude Code, Codex, Antigravity, OpenCode, Pi and other agents on this computer, shows a small mark in each while you dictate, and can be undone. [How it works, and what it changes](connect.md).

By hand, any agent that speaks [MCP](https://modelcontextprotocol.io) can start `sotto mcp`. This is what they get:

| Tool | What it does |
| --- | --- |
| `ask_by_voice` | Shows you a question above the pill and records your answer. Stop with the dictation key or the stop button |
| `recall_session` | Gets back what you said in this project's last session |
| `search_dictations` | Searches what you've dictated |
| `list_recordings`, `read_recording` | Finds and reads your long recordings |
| `add_words` | Teaches Sotto how to spell names from the project |

An agent you add can read everything you've dictated and recorded, and sends what it reads to its own model. Add only agents you trust with that. The microphone never starts without the pill showing.

## Where the command is

| Installed with | Use |
| --- | --- |
| `.deb` | `sotto` |
| AppImage | the AppImage file itself, such as `~/Sotto.AppImage listen` |
| macOS | `/Applications/Sotto.app/Contents/MacOS/Sotto` |
| Windows | `%LOCALAPPDATA%\Programs\Sotto\sotto-cli.exe` |
| Source | `uv run sotto` |

Sotto has to be running.
