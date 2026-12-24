# Connect your coding agents

```sh
librewispr connect
```

finds the coding agents on this computer, shows exactly what it would change in which file, asks once, and plugs LibreWispr in. `librewispr disconnect` puts everything back as it was, to the byte.

| Agent | From version | The mark |
| --- | --- | --- |
| Claude Code | 2.1.157 | In the status line under the prompt, after your own if you have one |
| OpenAI Codex | 0.176 | At the end of the footer, from 0.178 |
| Google Antigravity | 1.5 | In the status line. It is only drawn again when the agent does something, so it can be late |
| OpenCode | 2.0 | In the footer |
| Pi | 1.0 | In the footer |
| Grok Build | | In a line above the shortcuts |
| GitHub Copilot CLI | 1.0 | In the status line, after your own if you have one |
| Gemini CLI | 0.26 | There's no place for it |

## What you get

- **A small mark** that shows what LibreWispr is doing. In Claude Code it is the pill itself, in the middle under the prompt: a thin line when it is ready, bars that move with your voice while you talk, and a light running along until your words arrive. The other agents show `▂▄▆▃▁` in their status line, and moving bars while you talk. No mark means that LibreWispr isn't running.
- **Names from the project, everywhere.** The agent tells LibreWispr which folder it works in. So "open engine dot py" also becomes `engine.py` on Wayland, Windows and macOS, in tmux and Herdr, and over SSH. With several
  sessions open, the one that you used last counts.
- **Recap.** `/sotto-recap` (in Claude Code `/sotto:recap`, in Codex `$sotto-recap`) goes on where the last session in this project stopped, from what you dictated.
- **LibreWispr's tools**, so that an agent can ask you something by voice, find what you said earlier, read your recordings and teach LibreWispr names. See [what that means for your privacy](agents.md#let-agents-use-librewispr).

You dictate as always: hold the key and talk.

## Commands

| | |
| --- | --- |
| `librewispr connect claude pi` | Only these |
| `librewispr connect --dry-run` | Show what would change, and change nothing |
| `librewispr connect --yes` | Don't ask |
| `librewispr connect --status` | What is connected. Also repairs what an update of an agent broke |
| `librewispr disconnect` | Put everything back. With a name, only that one |

Running it twice changes nothing. Codex asks you to approve new hooks the next time it starts. If you once added LibreWispr to an agent by hand, take that entry away, or its tools show up twice.

## What it changes

Where an agent loads a folder of LibreWispr's own, that is all: Claude Code, OpenCode and Pi need no change to your settings. In the others one or two entries go into your settings file. Everything else in there stays as it is, down to
comments and spaces. The file is backed up first, in `connect/backups` in [LibreWispr's data folder](privacy.md), readable only by you. If a file can't be read, LibreWispr leaves it alone and says which line is wrong.

If you change a settings file after connecting, disconnecting takes out LibreWispr's part and keeps your changes. What an agent wrote down itself, such as Codex's note that you approved a hook, stays.

The agents reach LibreWispr through a small script in that data folder. When LibreWispr moves or gets a new version, it corrects the script by itself, and your agents don't notice.

**A status line of your own keeps working.** If it has to run a command of LibreWispr's (Antigravity, Copilot, Grok and old versions of Claude Code), that command runs yours first, with the same input, and puts the mark after it. When
LibreWispr isn't running, you see your line and nothing else. In Codex, LibreWispr draws the items that you chose; with one that only Codex can draw, such as the pull request, it leaves the footer alone.

**Windows:** the status line of Antigravity, Copilot and Grok runs a shell script, which LibreWispr only has for Linux and macOS. The rest works.

## Over SSH

Install LibreWispr on the server too, run `librewispr connect` there, and let SSH bring the server's messages to the LibreWispr in front of you. In `~/.ssh/config` on your own computer:

```
Host my-server
  RemoteForward /tmp/sotto-NAME_ON_SERVER /tmp/sotto-YOUR_NAME:0
```

The second address is LibreWispr's socket here: its name ends in your display on Linux, and in nothing on macOS, where it is in `$TMPDIR`. The names of files, functions and classes come over the connection, and nothing else from your
code. The server needs `StreamLocalBindUnlink yes` in its `sshd_config` if you connect again after a connection broke. The mark doesn't show there.

## Add an agent

An adapter is one small file in [`sotto/connect/agents`](../sotto/connect/agents) that says what goes where. Asking, showing, backing up, writing, checking and putting back is the same for all. `pi.py` is the shortest:

```python
class Pi(Agent):
    key, name, program = "pi", "Pi", "pi"      # librewispr connect pi; how to call it; its command
    oldest = (1, 0)                            # with an older version, LibreWispr says so and changes nothing
    gives = ("tools", "names", "recap", "icon")
    look = "in the footer"                     # where the mark shows
    after = "Open sessions pick it up with /reload."

    def home(self) -> Path:                    # its settings folder
        return Path(os.environ.get("PI_CODING_AGENT_DIR") or Path.home() / ".pi/agent")

    def changes(self, home, me, version) -> list[Change]:
        return [Change(home / "extensions/sotto/index.ts", "LibreWispr as an extension", template("pi.ts", LAUNCHER=js(str(me.launcher))))]
```

- A `Change` with a `text` is a file of LibreWispr's own. Prefer those: look for a folder that the agent loads by itself.
- A `Change` with `take` and `put` edits a file of the user's. `take` removes whatever LibreWispr may ever have put there and gives back the rest; `put` adds it. `member`, `status_line` and
  [`edit.py`](../sotto/connect/edit.py) do this for JSON with comments and for TOML. Never write a file again from its parsed data.
- `me.launcher` starts LibreWispr: `mcp` for the tools, `hook KEY` for events, `recap` for the command. `me.icon` prints the mark for a status line that runs a command. Code inside the agent can read the mark's word from the file
  `@STATE@` itself, as `pi.ts` does.
- Hooks get the agent's JSON on standard input and run `librewispr hook KEY`. Run them in the background where that's possible, with a short timeout. It reads `cwd`, `session_id` and `hook_event_name`; see `hook` in
  [`agent.py`](../sotto/agent.py) for other spellings.
- Don't use lists that other agents read as well, such as `~/.agents/skills`: people would see everything twice.

Then add it to `ALL` in `agents/__init__.py`, add settings that people really have to `MINE` in [`tests/test_connect.py`](../tests/test_connect.py), and every test runs over it. Try the real agent too, with `HOME` pointing at an
empty folder, and note what you found in [connect-research.md](connect-research.md).
