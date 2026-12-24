# The engine by itself

Two products share one engine. **Sotto Desktop** puts a window, a pill, cards and a tray icon around it. **[Sotto CLI](https://github.com/buck3y/sotto-cli)** starts it without any of that, and shows what it does in the status line of
people's coding agents. The engine is the key, the microphone, the models, the dictionary, the history, typing into the program in front, and the socket that both ask.

```sh
sotto-engine            # ends by itself when no agent is open and nobody has used it for half an hour
sotto-engine --stay     # until it's told to stop
sotto-desktop engine    # the same, from the app
```

Nobody has to type that: `sotto` does. There is only ever one, held by a lock in the cache folder. If the desktop app is running, a second engine sees that and leaves. If the engine is running and the app is opened, the engine ends and the app
takes over: one microphone, one key, one history.

## What is different without a window

| | With a window | Without |
| --- | --- | --- |
| What it's doing | The pill | The mark in the status line |
| An agent has a question | A card | The mark, and the system's notification if the user is somewhere else |
| What was heard, for an agent | Goes there at once: the card is right in front of you | Shows in the mark for a second and a half first, and Esc stops it |
| Allowing a command by voice | Harmless ones, if the card shows all of it | Harmless ones of at most 60 characters, and only when a notification came up |
| Allowing anything else | A key press on the card | The agent's own terminal |

These rules are in `sotto/cards.py`, under `strict`. The CLI has no say in them.

## Size

Measured on Linux, 23 December 2026, from source and at rest; `tests/tools/split.py` measures it again:

| | The engine alone | The app |
| --- | --- | --- |
| Memory at rest | 117 MB | 282 MB |
| With a small speech model loaded | 403 MB | |
| Download | 122 MB | |
| On the disk | 354 MB | 456 MB |

Nearly all of the space is what hears: the two speech engines, NumPy, and the library that reads audio and video files. Qt is 70 MB of it, half of that a table of the world's scripts that QtCore can't start without.

## Without Qt?

The engine still uses three small parts of Qt: QtCore, QtGui and QtNetwork. Nothing that draws is loaded, and a test makes sure of that. What they do here, and what it would take to do it without them:

| Qt does | Instead | Work |
| --- | --- | --- |
| Timers, and passing news from threads to one place (`QTimer`, `Signal`) in `engine.py`, `notes.py`, `cards.py` | A queue with a clock | About 100 lines, but the desktop app needs the same classes with Qt underneath, so both have to fit one interface |
| The socket (`QLocalServer`) in `door.py` | `socket` on Linux and macOS, a named pipe through `ctypes` on Windows | About 120 lines |
| The clipboard in `engine.py`: putting text there, keeping what was there in every format, noticing when a program has fetched it | On X11 the selection protocol through python-xlib, with large contents in pieces; `NSPasteboard` on macOS; the Win32 clipboard on Windows; `wl-copy` on Wayland | About 400 lines, and the part where a mistake loses what somebody had copied |
| Reading pictures of slides (`QImage`) in `slides.py`, `desktop/macos.py`, `desktop/windows.py` | Another library, which would cost some of the space again | Small |

That isn't small, so it wasn't done. The clipboard would come first, because the rest is easy once that works.
