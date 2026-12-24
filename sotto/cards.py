"""What agents are waiting for, as cards by the pill, and what is on its way to one.

A card shows a question or a request. Without a window it is a notification and a word in the mark (headless.py). It opens no microphone: that takes the reply key, and whatever is said while it's held belongs to the card
that was in front when it was pressed, even if that card has gone by then. Without a card, it's for an agent that the user names."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from . import consent, route

STOP_MS = 1500   # how long a message for an agent can be stopped before it goes
ASK_MS = 20_000  # how long "who is this for?" stays
LOOK_S = 0.7     # a card that came up later than this before a key press can't be what the user meant with it


@dataclass(eq=False)
class Card:
    agent: str
    reply: Callable[[dict], None]
    questions: list[dict] = field(default_factory=list)  # [{"text", "options"}], or none when it's a request to do something
    does: str = ""
    wants: str = ""      # what exactly, with nothing hidden
    whole: bool = True   # does the card show all of it?
    folder: str = ""
    session: tuple = ("", "")  # and the subagent in it
    ask: str = ""        # which of its requests this is
    hides: bool = False  # the agent's own prompt only appears once this has been set aside
    pane: str = ""
    terminal: str = ""
    told: bool = False   # without a window: could all of it be read, in a notification or the agent's own terminal?
    answers: list[str] = field(default_factory=list)
    busy: bool = False   # the user is answering it, or has just done so
    since: float = 0.0   # when it came into view

    @property
    def seen(self) -> bool:
        return self.since > 0 and time.monotonic() - self.since > LOOK_S

    @property
    def by_voice(self) -> bool:
        return self.whole and consent.harmless(self.does, self.wants)


class Cards(QObject):
    changed = Signal()
    _listed = Signal(object, list)
    _went = Signal(object, str, str)

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self._cards: list[Card] = []
        self._held: Card | None = None      # the one being answered
        self._mine: Callable | None = None  # what the latest answer is handed to
        self._running: list[route.Agent] | None = None
        self._said = ""                     # for an agent, while still finding out which ones there are
        self._ask: tuple[str, str, list[tuple[str, Callable]]] | None = None  # a question for the user, the words it's about, and the choices
        self._outgoing: tuple[str, str, str, Callable] | None = None  # for whom, where that is, the words, and what sends them
        self.strict = False                # there is no window: what was heard is shown for a moment first, and no key allows anything
        self._last = ""                     # the pane of the agent spoken to before
        self._open: set[tuple] = set()      # prompts that are open in a terminal, as far as hooks have told: (pane, session, ask)
        self._known: set[str] = set()       # panes whose hooks tell
        self._aside: list[Card] = []        # set aside, and still open in a terminal
        self._shown = True                  # is all of the card on the screen?
        self._stop = QTimer(self, interval=STOP_MS, singleShot=True)
        self._stop.timeout.connect(self._send)
        self._give_up = QTimer(self, interval=ASK_MS, singleShot=True)
        self._give_up.timeout.connect(lambda: self.pick(-1))
        self._listed.connect(self._found)
        self._went.connect(self._on_went)
        engine.cards = self
        engine.changed.connect(self.changed)

    # --- from agents --------------------------------------------------------------------------------------
    def news(self, q: dict, reply: Callable[[dict], None]) -> Card | None:
        """What `sotto hook` passes on. The card, if there is something to answer."""
        event, session, ask, pane = q.get("event"), (str(q.get("session", "")), str(q.get("sub", ""))), str(q.get("ask", "")), str(q.get("pane", ""))
        self._known.add(pane)
        if event in ("asks", "permission"):
            card = Card(str(q.get("name") or "An agent")[:40], reply, folder=str(q.get("folder", "")), session=session, ask=ask, pane=pane, hides=bool(q.get("hides")), terminal=str(q.get("terminal", "")))
            for old in [c for c in self._aside if c.hides and c.session == session]:  # asking again, it can't still be waiting there
                self._aside.remove(old)
                self._open.discard((old.pane, old.session, old.ask))
            if event == "asks" and q["questions"]:
                card.questions = [{"text": str(x["text"])[:500], "options": [str(o)[:80] for o in x.get("options", [])][:6]} for x in q["questions"]]
            else:
                card.does, card.wants = str(q["does"])[:60], consent.visible(str(q["text"]))
                card.whole = not q.get("cut") and consent.fits(card.wants)
            self._open.add((pane, session, ask))
            self.add(card)
            return card
        for card in [c for c in self._cards if c.session == session and ask in ("", c.ask) and (ask or event != "answered" or c.questions)]:
            self._cards.remove(card)
            self._open.discard((card.pane, card.session, card.ask))
            card.reply({})
        gone = {o for o in self._open if o[0] == pane and (event == "started" or o[1] == session and ask in ("", o[2]))}
        self._open -= gone
        self._aside = [c for c in self._aside if (c.pane, c.session, c.ask) not in gone]
        self.changed.emit()
        return None

    def add(self, card: Card) -> None:
        self._cards.append(card)
        self.engine.raisePill.emit()
        self.changed.emit()

    def settle(self, card: Card) -> None:
        """Without a window, an agent that hides its own prompt gets it back at once, unless a spoken yes can be enough."""
        if self.strict and card.hides and not card.questions and not self._short(card) and card in self._cards:
            self._aside.append(card)
            self._cards.remove(card)
            card.reply({"later": True})
            self.changed.emit()

    @staticmethod
    def _short(card: Card) -> bool:
        """Harmless, and short enough to be read in any notification."""
        return card.by_voice and len(card.wants) <= 60 and "\n" not in card.wants

    def all(self) -> list[Card]:
        return [*self._cards, *(c for c in self._aside if c.hides)]

    def waiting(self) -> list[str]:
        """The names of the agents that need the user."""
        return list(dict.fromkeys(c.agent for c in (*self._cards, *self._aside) if not c.busy))

    def in_words(self, card: Card) -> tuple[str, str, bool]:
        """For a notification: its title, its text, and whether that is all of it."""
        keys = self.engine.replyLabel
        if card.questions:
            q = card.questions[len(card.answers)]
            return f"{card.agent} asks", "\n".join([q["text"], *(f"{i}. {o}" for i, o in enumerate(q["options"], 1))]) + (f"\nHold {keys} and answer" if keys else ""), True
        does = "wants to run a command" if card.does in ("run", "Bash") else f"wants to use {card.does}"
        whole = self._short(card)
        return f"{card.agent} {does}", (card.wants if len(card.wants) <= 200 else card.wants[:200] + "…") + (f"\nHold {keys} and say yes or no" if whole and keys else "\nAllow it in its terminal"), whole

    def drop(self, card: Card) -> None:
        """Its hook is gone without a word. Is the prompt still open? There's no telling."""
        if card in self._cards or card in self._aside and not card.hides:
            for those in (self._cards, self._aside):
                card in those and those.remove(card)
            self._open.discard((card.pane, card.session, card.ask))
            self._known.discard(card.pane)
            self.changed.emit()

    def _front(self) -> Card | None:
        return next((c for c in self._cards if not c.busy), None)

    @property
    def _talking(self) -> bool:
        """Is an answer being recorded right now? A normal dictation isn't one, nor is one that is still being turned into text."""
        session = self.engine.session
        return session is not None and session.reply is not None and session.reply is self._mine

    def _current(self) -> Card | None:
        """The card on screen, for a key or a click that decides about it. That ends a recording for it."""
        if not self._talking:
            return self._front()
        self.engine.cancel(silent=True)
        return self._held if self._held in self._cards else None

    # --- the reply key --------------------------------------------------------------------------------------
    def begin(self) -> tuple[Callable[[dict], None], str]:
        """The user starts to talk. Where the words go is settled now. Returns what to call with them, and the folder they are about."""
        front = self._front()
        self._running = None
        self._held = card = front if front and front.seen and not self._ask else None
        if card:
            card.busy = True
        if self._ask:
            self._give_up.start()  # from the beginning
        self._mine = mine = partial(self._answered, card) if card else partial(self._addressed)
        threading.Thread(target=lambda: self._listed.emit(mine, route.agents()), daemon=True).start()
        return self._mine, card.folder if card else ""

    def _words(self, got: dict) -> str:
        words = got.get("text", "").strip()
        if not words and got.get("error") != "Cancelled":
            self.engine.tell(got.get("error") or "Didn't catch that")
        self.changed.emit()
        return words

    def _answered(self, card: Card, got: dict) -> None:
        card.busy = False
        if words := self._words(got):
            to, rest = route.find(words, self._running or [])
            if len(to) == 1 and rest.lower() != words.lower() and to[0].name != card.agent:  # "api, ..." while the card is from docs
                self._choose(f"Is this for {to[0].name}, or the answer for {card.agent}?", words,
                             [(to[0].name, lambda: self._soon(to[0], rest)), (card.agent, lambda: self._take(card, words))])
            else:
                self._take(card, words)

    def _take(self, card: Card, words: str) -> None:
        if card not in self._cards:
            return self._unsent(f"{card.agent} has moved on", words)
        if card.questions:
            return self._settled(card, self._option(card, words), partial(self._answer, card, words))
        decided = consent.verdict(words)
        if decided is None:
            self.engine.tell("Say a clear yes or no")
        elif decided and self.strict and not (self._short(card) and card.told):
            self.engine.tell(f"Allow that in {card.agent}'s terminal")
        elif decided and not (card.by_voice and self._shown):
            self.engine.tell("That takes a key press")
        else:
            self._settled(card, words, partial(self._done, card, {"allow": decided, "why": "" if decided else consent.reason(words)}, "Allowed" if decided else f"Told {card.agent} no"))

    def _settled(self, card: Card, words: str, do: Callable) -> None:
        """Without a card to look at, what was heard is shown for a moment, and Esc stops it."""
        if not self.strict:
            return do()

        def go() -> None:
            card.busy = False
            do() if card in self._cards else self._unsent(f"{card.agent} has moved on", words)
        card.busy = True
        self._moment(card.agent, "", words, go)

    @staticmethod
    def _option(card: Card, words: str) -> str:
        return next((o for o in card.questions[len(card.answers)]["options"] if route.same(o, words)), words)

    def _answer(self, card: Card, words: str) -> None:
        card.answers.append(self._option(card, words))
        card.since = 0.0  # the next question is a new one: a second click mustn't answer that too
        if len(card.answers) == len(card.questions):
            self._done(card, {"answers": card.answers}, f"Sent to {card.agent}")
        self.changed.emit()

    def _done(self, card: Card, answer: dict, notice: str) -> None:
        self._cards.remove(card)
        if "later" not in answer:  # set aside, it still has its own prompt open
            self._open.discard((card.pane, card.session, card.ask))
        card.reply(answer)
        self.engine.tell(notice + (f". {len(self._cards)} more" if self._cards else ""))
        self.changed.emit()

    @Slot()
    def allow(self) -> None:
        """Enter was pressed while holding the reply key."""
        card = self._current()
        if self._ask:
            return self.pick(0) if len(self._ask[2]) == 1 else None
        if not card or card.questions or not card.seen:
            return
        if self.strict:
            return self.engine.tell(f"Allow that in {card.agent}'s terminal")
        if card.whole and self._shown:
            self._done(card, {"allow": True}, "Allowed")
        else:
            self.engine.tell(f"Too long to show here. Answer {card.agent} in its terminal")

    @Slot()
    def later(self) -> None:
        """Set the card aside. The agent's own prompt is still in its terminal."""
        card = self._current()
        if self._ask:
            self.pick(-1)
        elif card:
            if card.ask:
                self._aside.append(card)
            self._done(card, {"later": True}, f"{card.agent} is still waiting in its terminal" if card.ask else "Set aside")

    @Slot(int)
    def digit(self, n: int) -> None:
        """A digit was pressed while holding the reply key. It picks one of several answers, and never gives permission."""
        card = self._held if self._talking else self._front()
        if len(self._ask[2]) > 1 if self._ask else card and card.questions and card.seen:
            self.pick(n - 1)

    # --- to an agent that the user names ----------------------------------------------------------------------
    def _found(self, mine: Callable | None, running: list) -> None:
        if mine is not self._mine:  # from an earlier press of the key
            return
        self._running = running
        if said := self._said:
            self._said = ""
            self._address(said)
        self.changed.emit()

    def _addressed(self, got: dict) -> None:
        if not (words := self._words(got)):
            return
        if self._running is None:
            self._said = words
        else:
            self._address(words)

    def _address(self, words: str) -> None:
        if self._ask:  # they were asked for a name
            i = route.closest(words, [label for label, _ in self._ask[2]])
            return self.engine.tell("Say one of the names") if i is None else self.pick(i)
        if not self._running:
            return self._unsent("No agent found in Herdr or tmux", words)
        found, rest = route.find(words, self._running, self._last)
        if len(found) == 1:
            return self._soon(found[0], rest)
        names = [a.name for a in found]
        self._choose("Who is this for?", words, [(a.name if names.count(a.name) == 1 else f"{a.name} ({a.place})", partial(self._soon, a, route.find(words, [a])[1])) for a in found])

    def _is_waiting(self, agent: route.Agent) -> bool | None:
        if any(o[0] == agent.pane for o in self._open):
            return True
        return agent.waiting if agent.waiting is not None else False if agent.pane in self._known else None

    def _choose(self, question: str, words: str, choices: list[tuple[str, Callable]]) -> None:
        self._ask = question, words, choices
        self._give_up.start()
        self.changed.emit()

    @Slot(int)
    def pick(self, i: int) -> None:
        """One of the choices, or one of the agent's own options, was clicked."""
        card = self._held if self._talking else self._front()
        if not self._ask and not (card and card.seen and card.questions and i in range(len(card.questions[len(card.answers)]["options"]))):
            return
        self._current()
        if self._ask:
            (_, words, choices), self._ask = self._ask, None
            self._give_up.stop()
            choices[i][1]() if i in range(len(choices)) else self._unsent("", words)
            self.changed.emit()
        elif card in self._cards:
            self._answer(card, card.questions[len(card.answers)]["options"][i])

    def _soon(self, agent: route.Agent, words: str) -> None:
        """Show who gets what, and leave a moment to stop it."""
        waiting = self._is_waiting(agent)
        if waiting:
            return self._unsent(f"{agent.name} is waiting for an answer", words)
        if waiting is None:  # Enter in an open prompt could allow something
            return self._choose(f"{agent.name} may have a question open, and this could answer it", words, [("Send it anyway", partial(self._deliver, agent, words))])
        self._moment(agent.name, agent.via, words, partial(self._go, agent, words))

    def _moment(self, who: str, where: str, words: str, do: Callable) -> None:
        if self._outgoing:
            self._send()
        self._outgoing = who, where, words, do
        self._stop.start()
        self.engine.keys.capture_escape(True)
        self.engine.raisePill.emit()
        self.changed.emit()

    sending = property(lambda s: s._outgoing is not None)

    def stop(self) -> None:
        """Esc."""
        if self._outgoing:
            self._stop.stop()
            (_, _, words, _), self._outgoing = self._outgoing, None
            for card in self._cards:  # it is still waiting
                card.busy = card is self._held and self._talking
            self.engine.keys.capture_escape(False)
            self._unsent("Stopped", words)

    def _send(self) -> None:
        self._stop.stop()
        (*_, do), self._outgoing = self._outgoing, None
        self.engine.keys.capture_escape(bool(self.engine.recorder))
        self.changed.emit()
        do()

    def _go(self, agent: route.Agent, words: str) -> None:
        if self._is_waiting(agent):  # it asked something just now
            return self._unsent(f"{agent.name} is waiting for an answer", words)
        self._deliver(agent, words)

    def _deliver(self, agent: route.Agent, words: str) -> None:
        threading.Thread(target=lambda: self._went.emit(agent, words, route.send(agent, words)), daemon=True).start()

    def _on_went(self, agent: route.Agent, words: str, why: str) -> None:
        if why:
            return self._unsent(why, words)
        self._last = agent.pane
        self.engine.tell(f"Sent to {agent.name}")

    def _unsent(self, why: str, words: str) -> None:
        if self.engine.recorder:  # the pill is busy, and this mustn't go unnoticed
            return QTimer.singleShot(300, lambda: self._unsent(why, words))
        self.engine.offer(f"{why}. Not sent" if why else "Not sent", "Copy", lambda: QGuiApplication.clipboard().setText(words))
        self.changed.emit()

    # --- what the pill shows --------------------------------------------------------------------------------
    @Slot()
    def talk(self) -> None:
        """The card's own button, for hands that can't hold two keys, and desktops without a reply key."""
        card = self._front()
        if self._ask or card and card.seen:
            self.engine.answer_hands_free()

    def _set_shown(self, on: bool) -> None:
        self._shown = on
    shown = Property(bool, lambda s: s._shown, _set_shown)

    def _waiting(self) -> str:
        names = list(dict.fromkeys(c.agent for c in self._aside))
        return (f"{len(names)} agents are waiting in their terminals" if len(names) > 2 else f"{names[0]} and {names[1]} are waiting in their terminals" if len(names) == 2
                else f"{names[0]} is waiting in its terminal" if names else "")

    aside = Property(str, _waiting, notify=changed)  # for the resting pill

    def _view(self) -> dict:
        """id (changes with the card), who, verb, next (what's to come), text, exact (as code), choices, keys (to hold), enter (and to press), hint (what for), sending (milliseconds), talk, later (buttons)"""
        talking = self._talking
        keys = self.engine.replyLabel.split(" + ") if self.engine.replyLabel and not talking else []
        listening = "Listening. Press stop when you're done" if self.engine.free else "Listening. Let go to send it"
        view = {"id": 0, "who": "", "verb": "", "next": "", "text": "", "exact": False, "choices": [], "keys": [], "enter": False, "hint": "", "sending": 0, "talk": False, "later": False}
        if self._outgoing and not talking:
            who, where, words, _ = self._outgoing
            return {**view, "id": 1, "who": f"→ {who}", "next": where, "text": words, "keys": ["Esc"], "hint": "to stop it", "sending": STOP_MS}
        if self._ask:
            question, words, choices = self._ask
            view |= {"id": 2, "who": question, "text": words, "choices": [label for label, _ in choices], "keys": keys, "later": True}
            if len(choices) == 1:
                return {**view, "enter": bool(keys), "hint": "to send it" if keys else ""}
            return {**view, "hint": listening if talking else "say the name" if keys else "", "talk": not talking}
        card = self._held if talking else self._front()
        if talking and not card:
            names = ", ".join(dict.fromkeys(a.name for a in self._running or []))
            return {**view, "id": 3, "who": "Say a name, then what to do", "text": names or ("" if self._running is None else "No agent found in Herdr or tmux"), "hint": listening}
        if not card:
            return view
        if not talking and not card.since:
            card.since = time.monotonic()
        others = [c.agent for c in self._cards if c is not card and not c.busy]
        view |= {"id": id(card), "who": card.agent, "next": f"{others[0]} and {len(others) - 1} more" if len(others) > 1 else f"{others[0]} next" if others else "", "keys": keys, "later": True}
        if card not in self._cards:
            return {**view, "verb": "has moved on", "keys": [], "later": False}
        if card.questions:
            q = card.questions[len(card.answers)]
            return {**view, "verb": "asks", "text": q["text"], "choices": q["options"], "hint": listening if talking else "say it" if keys else "", "talk": not talking}
        view |= {"verb": "wants to run" if card.does in ("run", "Bash") else f"wants to use {card.does}", "exact": True,
                 "text": "\n".join(consent.rows(card.wants) if card.whole else consent.rows(card.wants[:400])[:6]) + "…" * (not card.whole)}
        if talking:
            return {**view, "hint": listening}
        if not card.whole:
            return {**view, "hint": "say no. Allow it in its terminal" if keys else "Too long to show. Answer in its terminal"}
        if card.by_voice:
            return {**view, "hint": "say yes or no", "talk": True}
        return {**view, "enter": bool(keys), "hint": "to allow it, or say no" if keys else "Allow or refuse it in its terminal"}

    view = Property("QVariantMap", _view, notify=changed)
