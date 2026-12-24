"""Asking about what was said, in the app: by voice from any window, with a card for the answer, and in Home's search box.

Nothing happens here with what is found except showing it. It's typed into another app only when the user presses the button for that."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication

from . import aloud, recall
from .recall import Answer, Recall

STAY_MS = 90_000  # how long an answer stays on the screen, unless the mouse is on it


@dataclass(eq=False)
class Asked:
    """One question on its way, and what came of it."""
    stage: str  # listening | looking (nothing yet, or only the passages) | done
    question: str = ""
    answer: Answer | None = None
    again: bool = False  # asked once more by itself, because something in it was corrected


class Asking(QObject):
    changed = Signal()
    opened = Signal(str, int, int)  # where a source is: its kind of entry, which one, and which part of it
    _first = Signal(object, object)
    _done = Signal(object, object)
    _voiced = Signal(bool)

    def __init__(self, engine, recall_: Recall):
        super().__init__()
        self.engine, self.config, self.recall = engine, engine.config, recall_
        self._card: Asked | None = None
        self._home: Asked | None = None
        self._one = threading.Lock()
        self._leave = QTimer(self, interval=STAY_MS, singleShot=True)
        self._leave.timeout.connect(self.close)
        self._first.connect(self._on_first)
        self._done.connect(self._on_done)
        self._voiced.connect(self._on_voiced)
        self._voice = False
        self._notes = None
        engine.asked = self.listen
        engine.changed.connect(self._on_engine)

    def mind(self, notes) -> None:
        """While something is being recorded, nothing is read aloud. It would be in there, and private things would be in something that isn't."""
        self._notes = notes
        notes.changed.connect(lambda: aloud.hush() if notes.active else None)

    # --- by voice ----------------------------------------------------------------------------------------------
    def listen(self) -> Callable[[dict], None]:
        """The user starts to ask. Returns what to call with their words."""
        aloud.hush()
        self._leave.stop()
        self._card = asked = Asked("listening", answer=self._card.answer if self._card else None)
        threading.Thread(target=self.recall.warm, daemon=True).start()  # it can load while they talk
        self.engine.raisePill.emit()
        self.changed.emit()
        return partial(self._heard, asked)

    def _on_engine(self) -> None:
        if self.engine.state == "recording" and not self.engine.asking:
            aloud.hush()

    def _heard(self, asked: Asked, got: dict) -> None:
        if asked is not self._card:
            return
        words = got.get("text", "").strip()
        if not words:
            self.close()
            if got.get("error") != "Cancelled":
                self.engine.tell(got.get("error") or "Didn't catch that")
            return
        self._ask(asked, words)

    def _ask(self, asked: Asked, question: str, whole: str = "") -> None:
        """`whole`: the question as it was understood before, when it leaned on another one."""
        asked.stage, asked.question, asked.answer = "looking", question, None
        personal = self.engine.store.personal()

        def work() -> None:
            with self.turn():
                if asked in (self._card, self._home):  # not closed, and no newer question
                    self._done.emit(asked, self.recall.ask(whole or question, personal, first=lambda a: self._first.emit(asked, a)))
        threading.Thread(target=work, name="sotto-recall", daemon=True).start()
        self.changed.emit()

    def _on_first(self, asked: Asked, answer: Answer) -> None:
        if asked.stage == "looking":
            asked.answer = answer
            self.changed.emit()

    def _on_done(self, asked: Asked, answer: Answer) -> None:
        asked.stage, asked.answer = "done", answer
        if asked is self._card:
            self._leave.start()
            if self.config["read_aloud"] and not asked.again and not (self._notes and self._notes.active):
                aloud.say(answer.text if answer.found else answer.trouble or recall.NOT_FOUND)
        self.changed.emit()

    def standing(self) -> tuple[Asked, str] | None:
        """The question on the card, and how far it is."""
        return (self._card, self._card.stage) if self._card else None

    def corrected(self, id_: int) -> None:
        """A dictation says something else now. An answer that comes from it, or is just being written, is worked out again from the words as they are."""
        for place in ("_card", "_home"):
            asked = getattr(self, place)
            if asked and (asked.stage == "looking" or asked.stage == "done" and asked.answer and any((m.source, m.ref) == ("history", id_) for m in asked.answer.sources)):
                once_more = Asked("looking", again=True)
                setattr(self, place, once_more)
                self._ask(once_more, asked.question, asked.answer.question if asked.answer else "")

    @contextmanager
    def turn(self, for_agent: bool = False):
        """One question at a time: there is one model. A person comes before all the agents that wait."""
        if for_agent:
            while any(asked and asked.stage == "looking" for asked in (self._card, self._home)) or not self._one.acquire(blocking=False):
                time.sleep(0.05)
        else:
            self._one.acquire()
        try:
            yield
        finally:
            self._one.release()

    # --- what the card and Home show -----------------------------------------------------------------------------
    def _view(self, asked: Asked | None) -> dict:
        """stage ("" for nothing), question, text (the answer), note (instead of one, or above the passages), sources [{label, words}], by, more (the passages are the answer, because there's no model to write one)"""
        view = {"stage": "", "question": "", "text": "", "note": "", "sources": [], "by": "", "more": False}
        if not asked:
            return view
        a = asked.answer
        view |= {"stage": asked.stage, "question": asked.question}
        if not a:
            return view
        by, away = recall.who_reads(self.recall.client)
        view["sources"] = [{"label": recall.stamp(m), "words": recall.excerpt(m)} for m in a.sources[:4]]
        if asked.stage != "done":
            return {**view, "text": a.text, "note": "" if a.text else "This looks close:" if a.sources else ""}
        if a.found:
            view |= {"text": a.text, "by": f"Written by {by} from {a.read} passages" if away else f"Written on {by}" if by == "this computer" else f"Written by {by}"}
        elif a.trouble:
            view["note"] = f"{a.trouble}. This fits best:" if a.sources else a.trouble
        elif a.by or not a.sources:
            view["note"] = recall.NOT_FOUND + (" The closest things you said:" if a.sources else "")
        else:
            view |= {"note": "This fits best:", "more": True}
        return view

    card = Property("QVariantMap", lambda s: s._view(s._card), notify=changed)
    home = Property("QVariantMap", lambda s: s._view(s._home), notify=changed)
    canSpeak = Property(bool, lambda s: s._voice, notify=changed)

    @Slot()
    def findVoice(self) -> None:
        """Is there a voice on this system? Asking can take seconds and may start the system's speech service, so only Settings wants to know."""
        threading.Thread(target=lambda: self._voiced.emit(bool(aloud.command())), daemon=True).start()

    def _on_voiced(self, found: bool) -> None:
        self._voice = found
        self.changed.emit()

    def _what(self) -> str:
        """What is searched, and where."""
        if not self.recall.memory.ready:
            return self.recall.memory.trouble + "."
        kinds = [k for k, on in (("dictations", "memory_dictations"), ("recordings", "memory_recordings"), ("work with agents", "memory_agents")) if self.config[on]]
        said = " and ".join([", ".join(kinds[:-1]), kinds[-1]] if len(kinds) > 1 else kinds)
        return f"Searches your {said}, on this computer." if kinds else "Everything is switched off, so there's nothing to search."
    searched = Property(str, _what, notify=changed)

    def _who(self) -> str:
        """Who writes the answers, and what they get to see."""
        by, away = recall.who_reads(self.recall.client)
        if not by:
            return "Needs a larger model, which you can add on the Models page. Without one you see the passages themselves."
        if by == "this computer":
            return "The notes model on this computer writes it. Nothing is sent anywhere."
        return f"{by[:1].upper() + by[1:]} writes it. It gets your question and up to {recall.PASSAGES} passages, never the whole history."
    writer = Property(str, _who, notify=changed)

    # --- Home ------------------------------------------------------------------------------------------------------
    @Slot(str, result=bool)
    def isQuestion(self, words: str) -> bool:
        return recall.is_question(words)

    @Slot(str)
    def ask(self, question: str) -> None:
        """Asked in the search box. An empty one takes the answer away."""
        if not question.strip():
            self._home = None
            return self.changed.emit()
        if self._home and self._home.question == question.strip() and self._home.stage != "done":
            return
        self._home = Asked("looking")
        self._ask(self._home, question.strip())

    # --- buttons ------------------------------------------------------------------------------------------------------
    def _words(self, asked: Asked | None) -> str:
        a = asked.answer if asked else None
        return a.text or (a.sources[0].text if a.sources else "") if a else ""

    @Slot(bool)
    def copy(self, card: bool) -> None:
        QGuiApplication.clipboard().setText(self._words(self._card if card else self._home))
        if card:
            self.close()
            self.engine.tell("Copied")

    @Slot()
    def typeIt(self) -> None:
        """Into the app in front, like a dictation. On one line: in a terminal, a line break sends it off."""
        words = " ".join(recall.harmless(self._words(self._card)).split())
        front = self.engine.desktop.focused() or {}
        unknown = not front.get("class")  # on Wayland
        if (front.get("terminal") or unknown) and self._card and self._card.answer and self.recall.memory.private(self._card.answer.sources):
            where = "where LibreWispr can't see the app" if unknown else "into a terminal"
            return self.engine.tell(f"That's from a private recording, so it isn't typed {where}", "An agent may be running there. You can copy it.")
        self.close()
        self.engine.paste_text(words)

    @Slot(bool, int)
    def open(self, card: bool, i: int) -> None:
        asked = self._card if card else self._home
        if asked and asked.answer and i < len(asked.answer.sources):
            m = asked.answer.sources[i]
            if card:
                self.close()
            self.opened.emit(m.source, m.ref, m.n)

    @Slot()
    def talk(self) -> None:
        """Ask by voice without holding a key: the card's button for one more question, and Home's microphone."""
        self.engine.ask_hands_free()

    @Slot(bool)
    def linger(self, on: bool) -> None:
        if self._card and self._card.stage == "done":
            self._leave.stop() if on else self._leave.start()

    @Slot()
    def close(self) -> None:
        listening = self._card is not None and self._card.stage == "listening"
        self._card = None
        self._leave.stop()
        aloud.hush()
        if listening and self.engine.asking:
            self.engine.cancel(silent=True)
        self.changed.emit()

    def forget(self) -> None:
        """Something was deleted. The answers so far may have come from it."""
        self.recall.forget()
        aloud.hush()
        for asked in (self._home, self._card):
            if asked and asked.stage != "done":  # it goes on, and shows what is still there
                asked.answer = None
        self._home = self._home if self._home and self._home.stage != "done" else None
        self._card = self._card if self._card and self._card.stage != "done" else None
        self.changed.emit()

    def apply_config(self) -> None:
        """A switch was changed: take in or drop that part of the index."""
        threading.Thread(target=self.recall.memory.refresh, daemon=True).start()
        self.changed.emit()
