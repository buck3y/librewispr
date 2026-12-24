"""Everything a person has in Sotto, as files that they can read and change: ~/.sotto. The files are the truth.

    words.txt  config.toml  styles/  snippets/      words.py  settings.py  snippets.py
    recordings/  history/                           tapes.py  days.py
    .kept/                                          what only machines need, and can't be made again

Sotto itself works with a database, as it always has: that is an index, which can be thrown away and made again. mirror.py keeps the two the same, on a thread of
its own, so that neither starting nor dictating ever waits for a disk. Whatever changes in the database is noted down in the same step (the outbox), and crossed off
once it's in a file. So a crash, a full disk or a drive that isn't there can hold something up, but not lose it.

The index isn't in the folder. Programs such as Syncthing replace files under each other's feet, and a database doesn't survive that."""
