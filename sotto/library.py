"""What is kept, for whoever asks through the socket: dictations, recordings, words and snippets. The window has its own way to the same things.

Agents get what isn't private. The same for everything they can start themselves is a sign rather than a lock: a program that may read the user's files can read these too."""
from __future__ import annotations

import wave
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

from . import bring, route
from .learn import study
from .store import label

Reply = Callable[[dict], None]


class Library:
    """A part of Door (door.py), which has the socket, `store`, `notes` and the rest."""

    def _dictations(self, q: dict) -> list[dict]:
        return [h for h in self.store.history(str(q.get("query", "")), max(1, min(200, int(q.get("limit") or 20))), private=False) if h["text"]]

    def do_search_dictations(self, q: dict, reply: Reply) -> None:
        reply({"dictations": [{"when": f"{h['day']}, {h['time']}", "app": h["app"], "text": h["text"], **({"device": h["from"]} if h["from"] and q.get("protocol", 1) > 1 else {})} for h in self._dictations(q)]})

    def do_history(self, q: dict, reply: Reply) -> None:
        one = next((self.store.entry(int(q[what])) for what in ("delete", "edit", "retry") if what in q and q[what] != "all"), None)
        if {"delete", "edit", "retry"} & set(q) and not one and q.get("delete") != "all":
            return reply({"error": "There is no dictation with that number"})
        if "delete" in q:
            self.store.delete_history(one["id"] if one else None)
            self.core.prune()
            self.core.changed()
            return reply({"text": "Deleted"})
        if "edit" in q:
            learned = self.store.edit_history(one["id"], str(q["text"]).strip(), learn=self.config["learn"])
            self.core.changed()
            return reply({"text": "Learned " + ", ".join(learned) if learned else "Saved"})
        if "retry" in q:
            return self._retry(one, reply)
        rows = self.store.history(str(q.get("query", "")), max(1, min(1000, int(q.get("limit") or 20))))
        reply({"dictations": [{"id": h["id"], "when": f"{h['day']}, {h['time']}", "app": h["app"], "text": h["text"], "failed": h["failed"], "from": h["from"]} for h in rows if h["text"] or h["failed"]]})

    def try_and_paste(self, id_: int) -> None:
        """The keys for pasting the last dictation again, when that one had failed."""
        self._retry(self.store.entry(id_), lambda answer: self._then.emit(lambda: self.engine.tell(answer["error"])) if "error" in answer else None, paste=True)

    def _retry(self, row: dict, reply: Reply, paste: bool = False) -> None:
        """A dictation that failed earlier, from the sound that was kept."""
        if not row["audio"]:
            return reply({"error": "There's no sound of that one any more"})
        personal = self.store.personal()

        def work() -> dict:
            try:
                with wave.open(row["audio"]) as f:
                    pcm = f.readframes(f.getnframes())
            except (OSError, EOFError, wave.Error):
                return {"error": "The recording is gone"}
            got = self._heard(pcm, personal, [])
            self._then.emit(lambda: self._retried(row, got, paste))
            return {"text": got["text"] or "There was no speech in it"}
        self._later(reply, work)

    def _retried(self, row: dict, got: dict, paste: bool) -> None:
        self.store.recovered(row["id"], got["raw"], got["text"]) if got["text"] else self.store.delete_history(row["id"])
        Path(row["audio"]).unlink(missing_ok=True)
        if paste:
            self.engine.paste_text(got["text"]) if got["text"] else self.engine.tell("There was no speech in it")
        self.core.changed()

    def do_list_recordings(self, q: dict, reply: Reply) -> None:
        reply({"recordings": [{"id": n["id"], "title": n["name"], "when": n["when"], "length": n["length"]} for n in self.store.notes() if not n["private"]]})

    def do_read_recording(self, q: dict, reply: Reply) -> None:
        """A private one doesn't exist, as far as an agent can tell."""
        found = (self.store.note(int(q["id"])) or {"private": 1})["private"] == 0
        reply({"text": self.notes.as_text(int(q["id"]), markdown=True)} if found else {"error": "There is no recording with that id"})

    def do_handoff(self, q: dict, reply: Reply) -> None:
        """What to tell an agent about a recording, so that it can start on the to-dos. `to`: tell it right away, by the name it has in tmux or Herdr."""
        ready, back = [n["id"] for n in self.store.notes() if n["parts"] and not n["private"]], max(1, int(q.get("back") or 1))
        words = self.notes.hand_over(ready[back - 1]) if len(ready) >= back else ""
        if not words:
            return reply({"error": "There is no recording to hand over"})
        if not q.get("to"):
            return reply({"text": words})

        def work() -> dict:
            there = route.agents()
            i = route.closest(str(q["to"]), [a.name for a in there])
            if i is None:
                return {"error": f"There's no agent called {q['to']}" + (". There are " + ", ".join(a.name for a in there) if there else " in tmux or Herdr")}
            why = route.send(there[i], words)
            return {"error": why} if why else {"text": f"{there[i].name} is on it"}
        self._later(reply, work)

    def do_recordings(self, q: dict, reply: Reply) -> None:
        """For the person at the terminal. Agents have list_recordings and read_recording, which leave out what is private."""
        rows = {n["id"]: n for n in self.store.notes()}
        if "add" in q:
            note = self.notes.importFile(str(q["add"]))
            return reply({"text": f"It's recording {note}, and the text comes as it's ready", "id": note} if note else {"error": "There's no sound in that file that Sotto can read"})
        if "id" not in q:
            return reply({"recordings": [{"id": n["id"], "title": n["name"], "when": n["when"], "length": n["length"], "private": bool(n["private"]), "written": bool(n["written"]), "file": n["file"]}
                                         for n in rows.values()]})
        if not (row := rows.get(int(q["id"]))):
            return reply({"error": "There is no recording with that number"})
        note = row["id"]
        if q.get("private") is not None:
            self.store.set_note(note, private=int(bool(q["private"])))
            said = "Private: no agent gets it through Sotto" if q["private"] else "Not private any more"
        elif q.get("title") is not None:
            self.store.set_note(note, title=str(q["title"]).strip()[:200])
            said = "Renamed"
        elif q.get("speaker"):  # {"who": "Speaker 2", "name": "Priya"}
            who, name = str(q["speaker"]["who"]).strip(), str(q["speaker"]["name"]).strip()
            voice = next((v for v, called in self.store.speakers(note).items() if who.lower() in (called.lower(), label(v).lower())), None)
            if not voice:
                return reply({"error": f"Nobody in it is called {who}" + (". There are " + ", ".join(self.store.speakers(note).values()) if self.store.speakers(note) else "")})
            self.notes.nameSpeaker(note, voice, name)
            said = f"{who} is {name} now, in the text and in the notes" if name else f"{label(voice)} has no name any more"
        elif q.get("delete"):
            self.notes.delete(note)
            said = "Deleted"
        elif q.get("write"):
            if not self.client.writer:
                return reply({"error": "Writing notes needs a larger model. Which: sotto models"})
            self.notes.write(note)
            said = "Writing. It's in the recording when it's done"
        elif q.get("to"):
            try:
                self.notes.export(note, Path(str(q["to"])))
            except OSError as e:
                return reply({"error": f"Couldn't save it: {e.strerror}"})
            return reply({"text": f"Saved to {q['to']}"})
        elif row["private"] and not q.get("person"):  # a sign, not a lock: whoever runs this without a terminal is most likely an agent
            return reply({"error": "That recording is private, so it's only shown to a person at a terminal"})
        else:
            called = self.store.speakers(note)
            return reply({"text": self.notes.as_text(note, markdown=True), "maybe": {called[v]: name for v, name in self.store.maybe(note).items() if v in called}})
        self.core.changed()
        reply({"text": said})

    def do_private(self, q: dict, reply: Reply) -> None:
        """What no agent gets: a day ("today", "2026-12-23") or a recording, by its number or a part of its title. Without `what`, all of it."""
        what, on = str(q.get("what") or "").strip(), bool(q.get("on", True))
        if what:
            day = {"today": date.today(), "yesterday": date.today() - timedelta(days=1)}.get(what.lower())
            try:
                day = day or date.fromisoformat(what)
            except ValueError:
                pass
            if day:
                self.store.set_private_day(day.isoformat(), on)
                found = f"{day:%B} {day.day}, {day.year}"
            else:
                rows = self.store.notes()
                fits = [n for n in rows if str(n["id"]) == what] or [n for n in rows if n["name"].lower() == what.lower()] or [n for n in rows if what.lower() in n["name"].lower()]
                if len(fits) != 1:
                    return reply({"error": f"There is no recording or day called {what}" if not fits else "That could be more than one: " + ", ".join(f"{n['name']} ({n['id']})" for n in fits[:5])})
                self.store.set_note(fits[0]["id"], private=int(on))
                found = fits[0]["name"]
            self.core.changed()
            return reply({"text": f"{found} is private: no agent gets it through Sotto" if on else f"{found} isn't private any more"})
        reply({"days": sorted(self.store.private_days(), reverse=True), "recordings": [{"id": n["id"], "title": n["name"]} for n in self.store.notes() if n["private"]]})

    def do_add_words(self, q: dict, reply: Reply) -> None:
        words = [str(w).strip() for w in q.get("words", []) if 1 < len(str(w).strip()) <= 60][:100]
        for w in words:
            self.store.add_word(w)
        self.core.changed()
        reply({"text": f"Added {len(words)} words"})

    def do_words(self, q: dict, reply: Reply) -> None:
        if "bring" in q:  # a list, for example from another dictation app
            found = self.store.bring(str(q["bring"]))
            self.core.changed()
            return reply({"text": f"Added {found}"} if found.words or found.snippets else {"error": "There are no words or snippets in that"})
        if q.get("learn"):  # from a folder of the user's own notes. Nothing but the words is kept
            return self._study(Path(str(q["learn"])), reply)
        if q.get("forget"):
            self.store.forget_learned()
            self.core.changed()
            return reply({"text": "Forgotten. The words you added yourself are still there"})
        if q.get("save"):
            return reply({"csv": bring.write(self.store.words(), self.store.snippets()), "says": str(bring.Found(self.store.words(), self.store.snippets()))})
        known = {w["word"].lower(): w["id"] for w in self.store.words()}
        if missing := [w for w in q.get("remove", []) if str(w).lower() not in known]:
            return reply({"error": f"Not in the dictionary: {', '.join(map(str, missing))}"})
        for w in q.get("add", []):
            self.store.add_word(str(w["word"])[:60], str(w.get("sounds", ""))[:200])
        for w in q.get("remove", []):
            self.store.delete_word(known[str(w).lower()])
        if q.get("add") or q.get("remove"):
            self.core.changed()
        reply({"words": [{"word": w["word"], "sounds": w["sounds"]} for w in self.store.words()]})

    def _study(self, folder: Path, reply: Reply) -> None:
        def work() -> dict:
            if not folder.is_dir():
                return {"error": "There is no such folder"}
            found = study(folder)
            self._then.emit(lambda: (self.store.learn_words(found), self.core.changed()))
            return {"text": f"Looked at your notes and found {len(found)} words worth knowing"}
        self._later(reply, work)

    def do_snippets(self, q: dict, reply: Reply) -> None:
        known = {s["trigger"].lower(): s["id"] for s in self.store.snippets()}
        if q.get("add"):
            self.store.add_snippet(str(q["add"]["trigger"])[:100], str(q["add"]["text"]))
        for t in q.get("remove", []):
            if str(t).lower() not in known:
                return reply({"error": f"There is no snippet called {t}"})
            self.store.delete_snippet(known[str(t).lower()])
        if q.get("add") or q.get("remove"):
            self.core.changed()
        reply({"snippets": [{"trigger": s["trigger"], "text": s["text"]} for s in self.store.snippets()]})
