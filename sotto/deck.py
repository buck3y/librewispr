"""Who stands above the pill: one card at a time.

Four things can want that place: the last text to put right (fix.py), the choices for taking notes of a window (capture.py), the answer to a
question (asking.py) and what an agent is waiting for (cards.py). What the user is typing or speaking into stays on top. Of the other two, the
one that came last. The rest waits underneath and comes back by itself. What can't be seen can't be answered or allowed either."""
from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot


class Deck(QObject):
    changed = Signal()

    def __init__(self, cards, asking, fix, capture):
        super().__init__()
        self.cards, self.asking, self.fix, self.capture = cards, asking, fix, capture
        self._newest = ""        # of the answer and the agent's card
        self._agent = self._asked = None  # as they were when that was last decided
        self._told = ("", "")
        cards.covered = lambda: self.top not in ("agent", "")
        for one in (cards, asking, fix, capture):
            one.changed.connect(self._look)

    def _top(self) -> str:
        agent, busy = self.cards.standing()
        asked = self.asking.standing()  # (which question, how far it is), or None
        if agent and agent is not self._agent:
            self._newest = "agent"
        again = bool(asked) and asked[0].again  # nobody asked just now: a word in it was corrected
        if asked and asked != self._asked and not again:  # a new question, and once more when its answer is there
            self._newest = "answer"
        self._agent, self._asked = agent, asked
        if self.fix.isOpen or self.capture.isOpen:
            return "fix" if self.fix.isOpen else "capture"
        if not agent or not asked:
            return "agent" if agent else "answer" if asked else ""
        return "answer" if asked[1] == "listening" else "agent" if busy else "answer" if asked[1] == "looking" and not again else self._newest

    top = Property(str, _top, notify=changed)
    # The agent that waits underneath an answer, for a line on it.
    waiting = Property(str, lambda s: getattr(s._agent, "agent", "") if s._top() == "answer" and s._agent else "", notify=changed)

    def _look(self) -> None:
        now = self._top(), self.waiting
        if now != self._told:
            before, self._told = self._told, now
            if "answer" in (before[0], now[0]) or now[0] != before[0]:
                self.asking.linger(now[0] != "answer")  # its time doesn't run while nobody can see it
            self.changed.emit()
            self.cards.changed.emit()  # what has just come into view counts as seen from now on

    @Slot()
    def showAgent(self) -> None:
        self._newest = "agent"
        self._look()
