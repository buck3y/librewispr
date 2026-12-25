"""Every name that the code uses has to exist, also in the files for the systems on which these tests don't run."""
from pathlib import Path

from pyflakes import api, messages


class Found:
    def __init__(self):
        self.wrong = []

    def unexpectedError(self, name, what):  # noqa: N802
        self.wrong.append(f"{name}: {what}")

    def syntaxError(self, name, what, *where):  # noqa: N802
        self.wrong.append(f"{name}: {what} {where}")

    def flake(self, message):
        if isinstance(message, (messages.UndefinedName, messages.UndefinedLocal, messages.UndefinedExport)):
            self.wrong.append(str(message))


def test_every_name_exists():
    found, repo = Found(), Path(__file__).parents[1]
    api.checkRecursive([str(repo / "sotto"), str(repo / "tests"), str(repo / "server")], found)
    assert not found.wrong
