# What each coding agent allows

Notes behind [`librewispr connect`](connect.md), from the official documentation and source of each, read on 23 December 2026. "Tried" means that the real program was run with a
throwaway home folder and LibreWispr was seen working in it. "Not possible" and "unclear" mean exactly that.

## In short

| | Version read | Folder that LibreWispr can call its own | Tools (MCP) | Says where it works | The mark | Recap | Tried |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Claude Code | 2.1.356 | Yes, `~/.claude/skills/NAME` | Yes | Hooks | Beside the user's status line | `/sotto:recap` | Yes |
| OpenAI Codex | 0.180.0 | Skills only | `config.toml` | Hooks, which the user has to approve | In the footer, through MCP | `$sotto-recap` | Yes |
| Google Antigravity | 1.6.4 | Yes, `~/.gemini/config/plugins/NAME` | Yes | Hooks | In the status line, drawn late | `/sotto-recap` | Partly: its screen needs a Google account |
| OpenCode | 2.6.7 | Yes, `~/.config/opencode/plugins/NAME` | Yes | Events | In the footer | `/sotto-recap` | Yes |
| Pi | 1.11.0 | Yes, `~/.pi/agent/extensions/NAME` | Yes | Events | In the footer | `/sotto-recap` | Yes |
| Gemini CLI | 0.74.1 | Only through its own installer | `settings.json` | Hooks | Not possible | `/sotto-recap` | Yes |
| Grok Build | 1.0.92 | Yes, but it starts out disabled | `config.toml` | Hooks | In a status line of its own | `/sotto-recap` | Yes |
| GitHub Copilot CLI | 1.0.129 | Hooks and skills | `mcp-config.json` | Hooks | In the status line | `/sotto-recap` | Yes |
| Cursor CLI, Amp, Goose, Aider | | see below | | | | | No |

## Claude Code

- **Find it:** `claude --version`. Settings in `~/.claude/settings.json` or `$CLAUDE_CONFIG_DIR`, for a project in `.claude/`. [Settings](https://code.claude.com/docs/en/settings.md)
- **A folder of our own:** a folder in `~/.claude/skills/` with a `.claude-plugin/plugin.json` loads by itself as `NAME@skills-dir`, with skills, hooks and MCP servers, and without a trust question.
  [How plugins load](https://code.claude.com/docs/en/plugins/loading.md). Since 2.1.157. An organization can block it.
- **Hooks:** `SessionStart`, `UserPromptSubmit`, `PreToolUse` (with `AskUserQuestion`: it has a question), `PermissionRequest`, `Stop`, `Notification`, `SessionEnd` and more. `async` runs one in the
  background. [Hooks](https://code.claude.com/docs/en/hooks.md)
- **The mark:** the `statusLine` setting runs one command, so two programs can't both use it. A [mod](https://code.claude.com/docs/en/plugins/mods/overview.md), which is JavaScript inside a plugin, can add to the
  finished line (`ui.render` with `StatusLine`), at once and without starting a program. Mods are on by default since 2.1.287. Before that, the setting has to run LibreWispr's script, which runs the user's.
- **Its own voice:** [`/voice`](https://code.claude.com/docs/en/voice-dictation.md) streams your sound to Anthropic. It needs a Claude.ai account, so it isn't there with an API key, Bedrock, Google Cloud or Foundry. It doesn't
  work over SSH. Holding a key has a short warm-up, because it is recognized by its repeats. From the project it only knows the names of the folder and the branch. It works in Claude Code and nowhere else.
- **Stable:** skills, hooks, MCP, status line. Mods are new and change often; their
  [type declarations](https://github.com/anthropics/claude-code/blob/main/mods/types/claude-code.d.ts) say what a version has.

## OpenAI Codex

- **Find it:** `codex --version`. `~/.codex/config.toml` or `$CODEX_HOME`; a trusted project has `.codex/`. [Configuration](https://developers.openai.com/codex/config-reference)
- **Tools:** `[mcp_servers.NAME]`. [MCP](https://developers.openai.com/codex/mcp). Codex starts servers with only a few environment variables, so `DISPLAY` is missing.
- **Hooks:** `hooks.json` or `[hooks]` in `config.toml`; it warns when one folder has both. `SessionStart` (at the first prompt), `UserPromptSubmit`, `PermissionRequest`, `Stop`, `SessionEnd`. **The user has to approve
  every new hook**, and approval is remembered by its place in the list, so ours go last. There's no event for a question: it arrives as a finished turn. [Hooks](https://developers.openai.com/codex/hooks)
- **The mark:** `tui.status_line` only takes items from a fixed list, and asking for a command [was the wish of many](https://github.com/openai/codex/issues/17827). Since November an MCP server can draw the footer
  (`tui.status_line_provider`), on by default [since 10 December](https://github.com/openai/codex/pull/66774) (0.178). It draws the *whole* footer, so LibreWispr draws the user's items as Codex does and adds the mark. Codex asks again
  once a second. Pull request, limits, cost and progress items can't be drawn from what Codex tells: with one of those, the footer is left alone. The protocol is described in the skill `create-statusline` that comes with Codex, not on the website.
- **Recap:** a skill in `~/.codex/skills`. [Skills](https://developers.openai.com/codex/skills) names `~/.agents/skills`, but other agents read that too and would show it twice. Both were loaded when tried.
- **Its own voice:** `/voice` and F8 start a spoken conversation, "when your CLI build and session support voice". It isn't dictation: [that request](https://github.com/openai/codex/issues/14630) was closed.
- **Stable:** MCP, hooks, skills. New: the footer.

## Google Antigravity, and Gemini CLI

- **Which one:** since June 2026 Antigravity (`agy`) is Google's terminal agent for everyone; [Gemini CLI](https://github.com/google-gemini/gemini-cli) is kept for companies.
- **Find it:** `agy --version`, `gemini --version`. Antigravity's app and CLI share `~/.gemini/config/`; the CLI's settings are in `~/.gemini/antigravity-cli/settings.json`.
  [Where it looks](https://antigravity.google/docs/customization-discovery)
- **Antigravity plugins:** a folder in `~/.gemini/config/plugins/` loads by itself, with `mcp_config.json`, `hooks.json` and skills. [Build plugins](https://antigravity.google/docs/build-plugins)
- **Antigravity hooks:** `SessionStart`, `PreToolUse` (with `ask_question`), `Stop` and three more. None for "wants permission". [Hooks](https://antigravity.google/docs/hooks)
- **Antigravity status line:** a command, shown below the built-in line with `stack_with_default`. It runs when the agent's state changes and there is no timer, so while the agent waits for you the mark doesn't follow your key.
  After 30 failures in a row it is switched off. [Status line](https://antigravity.google/docs/cli/statusline)
- **Antigravity's voice:** [`/voice`](https://antigravity.google/docs/cli/commands/voice), F5 for dictation and F6 for a conversation. Sound goes to Google. Not for Team plans or most company accounts. Over SSH it needs a
  second program on your own computer and a tunnel.
- **Gemini CLI:** [extensions](https://geminicli.com/docs/extensions/reference) in `~/.gemini/extensions` are skipped unless its own installer put them there ("no verified installation integrity record", seen when tried). So the
  entries go into `~/.gemini/settings.json`, which may have comments. Its footer shows items from a fixed list: **no place for the mark**. Voice is an experiment that is off, and sends sound to Google by default.

## OpenCode

- **Find it:** `opencode --version`. `~/.config/opencode/opencode.json(c)`, for a project `.opencode/`. Version 2 has another plugin interface than version 1.
- **Plugins:** a folder in `~/.config/opencode/plugins/` loads by itself: `index.ts` for the server and `tui.tsx` for the screen. The first can add an MCP server and commands and hear events (`session.created`,
  `permission.asked`, `form.created`, `session.execution.succeeded`); the second can add to `prompt.footer.status`. [Building plugins](https://opencode.ai/docs/build/plugins)
- **Its own voice:** none found in the documentation of the terminal program.

## Pi

- **Find it:** `pi --version`. `~/.pi/agent/` or `$PI_CODING_AGENT_DIR`, for a project `.pi/`.
- **Extensions:** a folder in `~/.pi/agent/extensions/` loads by itself. `registerMcpServer`, `registerCommand`, `ui.setStatus` for the footer, and events such as `session_start`, `agent_settled` and
  `ui_prompt_start`. Pi doesn't ask for permission by itself. [Extensions](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/extensions.md)
- **Its own voice:** none found.

## Grok Build, and Cursor

- **Cursor's documentation of a terminal agent [now describes](https://cursor.com/docs/cli/overview) Grok Build** (`grok`). The older `cursor-agent` still runs where it is installed, but its documentation is gone, so LibreWispr has no adapter for it.
- **Find it:** `grok --version`. `~/.grok/config.toml`, for a project `.grok/`. It also reads much of Claude Code's: with both connected, Claude's `recap` shows up in Grok as well.
- **Plugins** in `~/.grok/plugins` start out disabled (seen when tried), so LibreWispr uses `~/.grok/hooks/*.json`, `~/.grok/skills` and `[mcp_servers]` instead. [Hooks](https://docs.grok.com/build/features/hooks),
  [MCP](https://docs.grok.com/build/features/mcp-servers)
- **The mark:** `[ui.status_line]` shows either built-in items or a command, on a timer if you like. Built-in items can't be combined with a command, so those are left alone.
  [Status line](https://docs.grok.com/build/features/status-line). "Untested on Windows", they say.
- **Its own voice:** `/voice`, Ctrl+Space or F8. Where the sound goes: unclear.

## GitHub Copilot CLI

- **Find it:** `copilot --version`. `~/.copilot/` or `$COPILOT_HOME`: `mcp-config.json`, `settings.json`, `hooks/*.json`, `skills/`.
  [The folder](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-config-dir-reference)
- **Hooks:** `SessionStart`, `Stop`, `Notification`, `PermissionRequest` and more, each with a `bash` and a `powershell` line. It gives them a temporary folder of their own.
  [Hooks](https://docs.github.com/en/copilot/reference/hooks-configuration)
- **The mark:** `statusLine` runs a command, on a timer if you like.
- **Its own voice:** `/voice` with models that it downloads. It seems to stay on the computer; the documentation doesn't say so clearly.

## Not built

| | What it has | Why not yet |
| --- | --- | --- |
| [Amp](https://ampcode.com/docs/markdown/customize/plugins) | Plugins in `~/.config/amp/plugins`, MCP, an experimental status item | Looks good for an adapter. Not tried |
| [Goose](https://goose-docs.ai/docs/guides/config-files) | MCP extensions in `~/.config/goose/config.yaml`, hooks, skills | Its settings are YAML, which Python's standard library can't read, so a file couldn't be checked before changing it |
| [Aider](https://aider.chat/docs/usage/voice.html) | `/voice`, through OpenAI's API | No MCP ([asked for](https://github.com/Aider-AI/aider/issues/3314)), no hooks, no status line. The last release was in August 2025 |

`librewispr listen` and `librewispr recap` work with any of them, and `librewispr mcp` with those that speak MCP.
