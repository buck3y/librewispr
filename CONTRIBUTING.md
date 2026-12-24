# Contributing

```sh
# next to the folder of sotto-cli, see below
uv sync
uv run pytest            # rules, learning, storage, downloads, recordings: about 10 seconds
uv run sotto-desktop     # SOTTO_DEBUG=1 prints state changes and timings, never what you said
```

## Where things are

| | |
| --- | --- |
| `sotto/engine.py` | Key to microphone to text to paste |
| `sotto/core.py` | The whole engine, without anything on the screen: what the next two have in common |
| `sotto/app.py`, `sotto/ui/` | **Sotto Desktop**: the window, pill, cards and tray around it |
| `sotto/headless.py`, `mark.py`, `notify.py` | **The engine by itself**, for Sotto CLI: no window, only the mark in coding agents and the system's notifications |
| `sotto/door.py`, `settings.py`, `checkup.py` | What the `sotto` command and agents can ask for. A method `do_x` answers the request `x` |
| `sotto/desktop/` | One file per operating system: the key, the focused app, pasting |
| `sotto/client.py`, `localstt.py`, `cohere.py` | Speech and clean-up, local or remote |
| `sotto/text.py` | The clean-up prompt, and the checks on what comes back |
| `sotto/learn.py` | Learning and correcting personal words |
| `sotto/notes.py` | Long recordings |
| `site/` | The website: a front page, and the guides from `docs/`. `site/build.py` says how to build it, and finds links that lead nowhere |
| `sotto/capture.py`, `outline.py`, `pick.py` | Taking notes of a window: which one, the outline around it, and pointing at it |
| `sotto/playing/` | One file per operating system: the sound of one app, or of the computer |
| `sotto/shared.py`, `slides.py` | Finding the slide in a window, and telling slides apart |
| `sotto/sheet.py` | The finished notes as a page |
| `sotto/sealed.py`, `items.py`, `kept.py`, `sync.py`, `devices.py` | Sync: the cryptography, what syncs and how changes merge, where it's kept, the network, and the Devices section. See [the protocol](docs/sync-protocol.md) |
| `server/` | The sync server. Its licence is the AGPL, not the GPL |
| `sotto/cards.py`, `consent.py`, `route.py` | Coding agents: what they ask, what a spoken yes may allow, and who a message is for |
| `packaging/` | Installers, built by `.github/workflows/build.yml`. `sotto.spec` is the app, `engine.spec` the engine by itself |

Every feature belongs in the engine first, so that both products get it: one shows it in a window, the other in the terminal.

## The `sotto` command

It is a project of its own, [sotto-cli](https://github.com/buck3y/sotto-cli): everything that runs in a terminal, `sotto connect`, and [the protocol](https://github.com/buck3y/sotto-cli/blob/main/docs/protocol.md) between the two. The installed copies of
this app include one fixed version of it. In here, `sotto_cli` is used for the folders, the names in a project, the terminals, and reading the file for the mark, so that no code exists twice.

**Until that project has a public repository, it is taken from the folder next door,** so `sotto-cli` and `sotto` have to be side by side. These lines change once there is one, with its real address and tag:

| Where | Now | Then |
| --- | --- | --- |
| `pyproject.toml`, `[tool.uv.sources]` | `sotto-cli = { path = "../sotto-cli" }` | `sotto-cli = { git = "https://github.com/buck3y/sotto-cli", tag = "v0.1.0" }` |
| `uv.lock` | | `uv lock` writes it |
| `.github/workflows/build.yml` | the job `cli`, and `needs: cli` in `test` and `build` | take them out |
| `README.md`, `docs/install.md`, this file | the line `git clone … ../sotto-cli`, and "next to the folder of sotto-cli" | take them out |

For a newer version of the CLI later: the number in `dependencies` (`sotto-cli==0.1.0`), the tag in `[tool.uv.sources]`, and `uv lock`. If it is published on PyPI, the part under `[tool.uv.sources]` goes away altogether.

## Before you open a pull request

- **Changed the prompt or `text.py`?** Run `uv run python evals/cleanup.py -v` with your own model and include the score. `evals/style.py` checks the samples on the Style page.
- **Changed `learn.py`?** Add the sentence that went wrong to `tests/test_learn.py`, and one that must stay untouched.
- **Changed anything about sync?** `sealed.py`, `docs/sync-protocol.md` and `docs/sync-vectors.json` have to say the same, and apps in other languages depend on them. `SOTTO_SEEDS=200 uv run pytest tests/test_sync_random.py` tries many more orders of events than the usual run.
- **Changed `engine.py` or `desktop/`?** `tests/tools/platform_e2e.py` presses real keys and pastes into a real window. It takes over the keyboard for 20 seconds.
  On Linux, `tests/tools/nested.sh` runs it on a hidden display instead. CI runs it on all three systems.
- **Changed what goes over the socket?** `tests/test_door.py` runs the CLI's own checks against it, and `tests/tools/split.py` tries the engine, the app and the command together, also with partners from before the split.
- **Changed capture or `playing/`?** On Linux, `tests/tools/quiet.sh tests/tools/nested.sh .venv/bin/python tests/tools/capture.py MODELS_FOLDER` plays a film in a window on a hidden display with a
  sound system of its own, and checks the outline, the sound and the notes. `tests/tools/hearing.py` checks that only the captured app is heard, and CI runs it on all three systems.
- **Changed `consent.py`?** Add the command that must stay forbidden to `tests/test_consent.py` first. `tests/tools/answers.py` tries cards and "say who" for real, with stand-in agents, on a hidden display.
- **Changed the pill?** `tests/tools/nested.sh .venv/bin/python tests/tools/pill.py` points at it, clicks around it and measures how fast it answers.
- **Changed the first run?** `tests/tools/firstrun.py` goes through it, from an empty computer to the first dictation.
- **Changed anything for Wayland?** `tests/tools/wayland/run.sh MODELS_FOLDER kde gnome sway` goes through a first dictation on each desktop, system dialogs included, in a Docker container. `SOTTO_SHOTS=folder` keeps the
  pictures. The models folder is Sotto's own, with Parakeet small in it.
- **Changed how the app looks?** `tests/tools/shots.py` renders every page in light and dark, at the widths you give it. `tests/tools/pictures.sh` makes the pictures in the README again, from the real app.
- Never log or store what someone says, types or has on their clipboard, outside the history they can see and delete.

## Releasing

Change the version in `sotto/__init__.py`, update `docs/release-notes.md`, and push a tag such as `v0.2.0`. CI builds and tests every
installer, and the engine that `sotto setup` downloads, and prepares a draft release.

A macOS build is signed with the certificate named in `MACOS_IDENTITY` if there is one. Signing and notarising need a paid Apple developer account, which
the project doesn't have yet. The same goes for a Windows certificate.
