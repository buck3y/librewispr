# Terminals and coding agents

## Dictate into a terminal

Hold the dictation key and talk, as anywhere else. Two things are different in a terminal:

- **Names come out the way your project spells them.** Say "open engine dot py and fix the read selection function" and you get
  `open engine.py and fix the read_selection function`. Sotto looks at which folder the terminal is in and reads the file names there, and the names of functions and classes in recently changed files.
  That stays on your computer and nothing is stored. A function's name needs a word such as "function", "method" or "class" next to it, or at least three words, so that
  ordinary sentences are left alone. You can turn this off in Settings. It works on Linux with X11 for now.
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

It covers what you dictated, not what you typed or what the agent answered. Like project names, it works on Linux with X11 for now, and needs history to be on.

## Let agents use Sotto

Sotto includes an [MCP](https://modelcontextprotocol.io) server, so agents can work with your voice. For Claude Code:

```sh
claude mcp add sotto -- sotto mcp
```

Other agents take the same command, `sotto mcp`, in their own settings.

| Tool | What it does |
| --- | --- |
| `ask_by_voice` | Shows you a question above the pill and records your answer. Stop with the dictation key or the stop button |
| `recall_session` | Gets back what you said in this project's last session |
| `search_dictations` | Searches what you've dictated |
| `list_recordings`, `read_recording` | Finds and reads your long recordings |
| `add_words` | Teaches Sotto how to spell names from the project |

An agent you add can read everything you've dictated and recorded, and sends what it reads to its own model. Add only agents you trust with that. The microphone never starts without the pill showing.

## The hooks behind it

Agents tell Sotto what they need by running `sotto hook AGENT` from their own hooks. It reads the hook's input, passes it on to the running app and prints your answer the way that agent expects it.
It takes a few hundredths of a second, and prints nothing and exits with 0 if Sotto isn't running or anything is wrong. Only while you have a card to answer does it wait.

**Claude Code**, `hooks` in `~/.claude/settings.json`. The command is `sotto`, or whatever starts your copy, with `hook` and `claude-code` as its arguments:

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

**Codex**, `~/.codex/hooks.json`, with the command `sotto hook codex`:

| Event | Matcher | Timeout | For |
| --- | --- | --- | --- |
| `PermissionRequest` | none | 120 | Approvals |
| `Stop` | none | 10 | "Finished" |
| `SessionStart` | `startup\|resume` | 10 | Knowing which agent is in which terminal |

Codex only runs hooks that you have looked at and trusted, with `/hooks`. By its documentation, its own prompt appears once the hook has given up. So Sotto lets go after 110 seconds, and at once if you typed in that terminal
in the last 20 seconds (Linux). Codex has no hook for questions.

## Where the command is

| Installed with | Use |
| --- | --- |
| `.deb` | `sotto` |
| AppImage | the AppImage file itself, such as `~/Sotto.AppImage listen` |
| macOS | `/Applications/Sotto.app/Contents/MacOS/Sotto` |
| Windows | `%LOCALAPPDATA%\Programs\Sotto\sotto-cli.exe` |
| Source | `uv run sotto` |

Sotto has to be running.
