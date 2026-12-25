# Contributing

```sh
uv sync
uv run pytest            # rules, learning, storage, downloads, recordings: about 10 seconds
uv run sotto             # SOTTO_DEBUG=1 prints state changes and timings, never what you said
```

## Where things are

| | |
| --- | --- |
| `sotto/engine.py` | Key to microphone to text to paste |
| `sotto/desktop/` | One file per operating system: the key, the focused app, pasting |
| `sotto/client.py`, `localstt.py`, `cohere.py` | Speech and clean-up, local or remote |
| `sotto/computer.py`, `best.py` | What this computer has, how long the models take on it, and which ones are best for it. See [docs/models.md](docs/models.md) |
| `sotto/text.py` | The clean-up prompt, and the checks on what comes back |
| `sotto/learn.py` | Learning and correcting personal words |
| `sotto/teach.py` | Your own words, typed once and said once: what was heard for each of them |
| `sotto/notes.py` | Long recordings |
| `sotto/capture.py`, `outline.py`, `pick.py` | Taking notes of a window: which one, the outline around it, and pointing at it |
| `sotto/playing/` | One file per operating system: the sound of one app, or of the computer |
| `sotto/shared.py`, `slides.py` | Finding the slide in a window, and telling slides apart |
| `sotto/sheet.py`, `rich.py` | The finished notes as a page, and as HTML for the clipboard |
| `sotto/memory.py`, `recall.py`, `asking.py`, `ask.py` | Asking what was said: finding, answering, in the window, in the terminal |
| `sotto/hooks.py`, `cards.py`, `consent.py`, `route.py` | Coding agents: what they ask, the cards, what a spoken yes may allow, and which terminal they're in |
| `sotto/sealed.py`, `items.py`, `kept.py`, `sync.py`, `devices.py` | Sync: the cryptography, what syncs and how changes merge, where it's kept, the network, and the Devices section. See [the protocol](docs/sync-protocol.md) |
| `sotto/updates.py` | Asking GitHub for a newer version, once a day and only after a yes |
| `sotto/app.py`, `sotto/ui/` | Windows, tray and QML |
| `sotto/connect/` | `librewispr connect`: one small file for each coding agent, see [docs/connect.md](docs/connect.md) |
| `server/` | The sync server. Its licence is the AGPL, not the GPL |
| `packaging/` | Installers, built by `.github/workflows/build.yml` |

## Before you open a pull request

- **Changed the prompt or `text.py`?** Run `uv run python evals/cleanup.py -v` with your own model and include the score. `evals/style.py` checks the samples on the Style page.
- **Changed `learn.py`?** Add the sentence that went wrong to `tests/test_learn.py`, and one that must stay untouched.
- **Changed `memory.py` or `recall.py`?** `uv run python evals/memory.py find` asks a made-up half year without a model, in a second. Run `builtin` for the answers, and include both results. `tests/tools/memory.py` asks out loud, on a hidden display.
- **Changed anything about sync?** `sealed.py`, `docs/sync-protocol.md` and `docs/sync-vectors.json` have to say the same, and apps in other languages depend on them. `SOTTO_SEEDS=200 uv run pytest tests/test_sync_random.py` tries many more orders of events than the usual run.
- **Changed `engine.py` or `desktop/`?** `tests/tools/platform_e2e.py` presses real keys and pastes into a real window. It takes over the keyboard for 20 seconds.
  On Linux, `tests/tools/nested.sh` runs it on a hidden display instead. CI runs it on all three systems.
- **Changed capture or `playing/`?** On Linux, `tests/tools/quiet.sh tests/tools/nested.sh .venv/bin/python tests/tools/capture.py MODELS_FOLDER` plays a film in a window on a hidden display with a
  sound system of its own, and checks the outline, the sound and the notes. `tests/tools/hearing.py` checks that only the captured app is heard, and CI runs it on all three systems.
- **Changed `consent.py`?** Add the command that must stay forbidden to `tests/test_consent.py` first. `tests/tools/answers.py` tries cards and "say who" for real, with stand-in agents, on a hidden display.
- **Changed the pill?** `tests/tools/nested.sh .venv/bin/python tests/tools/pill.py` points at it, clicks around it and measures how fast it answers.
- **Changed the first run?** `tests/tools/firstrun.py` goes through it, from an empty computer to the first dictation.
- **Changed anything for Wayland?** `tests/tools/wayland/run.sh MODELS_FOLDER kde gnome sway` goes through a first dictation on each desktop, system dialogs included, in a Docker container. `SOTTO_SHOTS=folder` keeps the
  pictures. The models folder is LibreWispr's own, with Parakeet small in it.
- **Changed how the app looks?** `tests/tools/shots.py` renders every page in light and dark, at the widths you give it. `tests/tools/pictures.sh` makes the pictures in the README again, from the real app.
- Never log or store what someone says, types or has on their clipboard, outside the history they can see and delete.

## Releasing

Change the version in `sotto/__init__.py`, update `docs/release-notes.md`, and push a tag such as `v0.2.0`. CI builds and tests every
installer and prepares a draft release.

A macOS build is signed with the certificate named in `MACOS_IDENTITY` if there is one. Signing and notarising need a paid Apple developer account, which
the project doesn't have yet. The same goes for a Windows certificate.
