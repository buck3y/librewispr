"""Three devices that do anything, in any order, with answers that get lost. In the end they agree, and no word of a person is missing."""
import os
import random
import time

import pytest

from sotto import items, sealed, sync
from sotto.habits import Habit
from sotto.sync import Trouble
from syncing import Device, directly, let_in


@pytest.mark.parametrize("seed", range(int(os.environ.get("SOTTO_SEEDS", 12))))
def test_they_agree_in_the_end(tmp_path, monkeypatch, seed):
    rng = random.Random(seed)
    call = directly(None, tmp_path / "server")
    monkeypatch.setattr(sync.Server, "call", call)
    monkeypatch.setattr(items, "QUIET_S", 0 if seed % 2 else 3600)
    devices = [Device(tmp_path, n) for n in ("A", "B", "C")]
    a = devices[0]
    a.sync.set_up("http://localhost", call.app.store.invite(1), "A")
    for d in devices[1:]:
        from syncing import let_in
        let_in(a, d)
    for d in devices:
        d.sync.switch("history", True)
        d.sync.switch("recordings", True)
    call.lose = lambda: rng.random() < 0.08
    names, written, deleted, count = ["Qwen", "Ghostty", "Priyanka", "Kubernetes"], set(), set(), 0

    def text() -> str:
        nonlocal count
        count += 1
        return f"text{count}."

    for step in range(120):
        d, do = rng.choice(devices), rng.random()
        s = d.store
        if do < 0.35:
            try:
                d.round()
            except Trouble:
                pass
        elif do < 0.45:
            s.add_word(rng.choice(names), rng.choice(["", "quen", "kwen", "goes tea"]))
        elif do < 0.50 and s.words():
            s.delete_word(rng.choice(s.words())["id"])
        elif do < 0.56:
            s.learn_use(" ".join(rng.sample(names, 2)) + " is slow")
        elif do < 0.60:
            s.learn_correction("ask cloud code about it", "ask Claude Code about it")
            some = rng.sample([("pull request", "PR"), ("number <1>", "#<1>"), ("milligrams", "mg")], 2)
            have = {(h.said, h.typed): h for h in s.habits().all}
            found = [Habit(*k, tuple(rng.sample(["chat", "work", "email"], rng.randint(1, 3))), rng.randint(2, 9)) for k in some]
            s.add_night([h for h in found if (h.said, h.typed) not in have], [h for h in found if (h.said, h.typed) in have], rng.sample(s.habits().all, 1) if have and rng.random() < 0.2 else [], 5, 9, 1, 0)
        elif do < 0.61:
            s.undo_night()
        elif do < 0.62 and s.habits().all:
            h = rng.choice(s.habits().all)
            s.delete_habit(h.said, h.typed)
        elif do < 0.68:
            t, trigger = text(), rng.choice(["sig", "link"])
            deleted.add(d.snippets().get(trigger))
            s.add_snippet(trigger, t)
            written.add(("snippet", t, step))
        elif do < 0.72 and s.snippets():
            row = rng.choice(s.snippets())
            deleted.add(row["text"])
            s.delete_snippet(row["id"])
        elif do < 0.80:
            t = text()
            d.say(t)
            written.add(("said", t, step))
        elif do < 0.85 and s.history():
            row, t = rng.choice(s.history()), text()
            deleted.add(row["text"])
            s.edit_history(row["id"], t, learn=False)
            written.add(("said", t, step))
        elif do < 0.88 and s.history():
            row = rng.choice(s.history())
            deleted.add(row["text"])
            s.delete_history(row["id"])
        elif do < 0.92:
            d.config.update({"style_notes": {**d.config["style_notes"], rng.choice(["chat", "email"]): text()}})
        elif do < 0.95:
            n, t = s.new_note(), text()
            time.sleep(0.001)
            s.add_part(n, 0, 0, t, t)
            s.set_note(n, title=text(), seconds=5)
            written.add(("note", t, step))
        elif do < 0.97 and s.notes():
            s.set_note(rng.choice(s.notes())["id"], written=text())
        else:
            d.again()
    call.lose = lambda: False
    monkeypatch.setattr(items, "QUIET_S", 0)
    for _ in range(6):
        for d in devices:
            d.round()

    def seen(d: Device):
        words = [(w["word"], sorted(w["sounds"].split(", ")), w["source"], w["uses"]) for w in d.store.words()]
        notes = sorted((n["started"], n["title"], n["written"], [p["text"] for p in d.store.parts(n["id"])]) for n in d.store.notes())
        return words, d.snippets(), sorted(d.said()), notes, {k: v for k, v in d.config["style_notes"].items() if v}, d.config["styles"], [dict(r) for r in d.store.db.execute("SELECT * FROM confusions ORDER BY heard, typed")], \
            [(h.said, h.typed, h.kinds, h.fixed) for h in d.store.habits().all], d.store.unwanted()
    assert seen(devices[0]) == seen(devices[1]) == seen(devices[2])
    assert devices[0].sync.items.marks() == devices[1].sync.items.marks() == devices[2].sync.items.marks()
    left = {*devices[0].said(), *devices[0].snippets().values(), *(p["text"] for n in devices[0].store.notes() for p in devices[0].store.parts(n["id"]))}
    for kind, t, step in written:
        assert t in left or t in deleted, f"{kind} {t} from step {step} is gone, and nobody deleted or replaced it"
    before = devices[0].sync.items.marks()
    for d in devices:
        d.round()
    assert devices[0].sync.items.marks() == before, "and then they are quiet"
    assert not any("damaged" in n or "different" in n or "left out" in n for d in devices for n in d.notices), [d.notices for d in devices]


@pytest.mark.parametrize("seed", range(int(os.environ.get("SOTTO_SEEDS", 5))))
def test_they_agree_after_trouble(tmp_path, monkeypatch, seed):
    """The same with what may go wrong around it: LibreWispr is killed, the server is restored from a backup, devices are removed and come back, and the phrase is changed. Private stays private, and names stay with
    the voices that they were given to."""
    rng = random.Random(seed)
    call = directly(None, tmp_path / "server")
    from sotto_server import store
    monkeypatch.setattr(sync.Server, "call", call)
    monkeypatch.setattr(items, "QUIET_S", 0 if seed % 2 else 3600)
    monkeypatch.setattr(sync, "AGAIN_S", 0)
    devices = [Device(tmp_path, n) for n in ("A", "B", "C", "D")]
    a = devices[0]
    papers = {a.sync.set_up("http://localhost", call.app.store.invite(1), "A")}

    removed = set()

    def inside(d):
        with call.app.store.open() as db:
            return d.sync.on and db.execute("SELECT 1 FROM devices WHERE device=? AND active", (d.sync.me.sign,)).fetchone()

    def join(d):
        call.lose = lambda: False
        if not (there := [x for x in devices if x is not d and inside(x) and x.sync.id not in removed]):
            return  # nobody left who could let it in
        let_in(there[0], d)
        switch(d)

    def switch(d):
        d.sync.switch("history", True)
        d.sync.switch("recordings", True)
    switch(a)
    for d in devices[1:]:
        join(d)
    server, saved, count, said, gone, private, named = call.app.store.path, None, 0, set(), set(), set(), {}

    for _ in range(130):
        d, do, count = rng.choice(devices), rng.random(), count + 1
        s = d.store
        notes = s.notes()
        call.lose = lambda: rng.random() < 0.06
        try:
            if not d.sync.on:
                join(d)
            elif do < 0.38:
                d.round()
            elif do < 0.45:
                n = s.new_note("meeting")
                time.sleep(0.001)
                for k, who in enumerate(("s1", "s2")):
                    s.add_part(n, k, k * 9, "", f"Part {k} of recording {count}, long enough to count as somebody's voice", who=who)
                s.set_note(n, title=f"T{count}", seconds=30)
            elif do < 0.52 and notes:
                n = rng.choice(notes)
                s.set_note(n["id"], private=1)
                private.add(n["started"])
            elif do < 0.60 and notes:
                n, who = rng.choice(notes), rng.choice(("s1", "s2"))
                if who in s.speakers(n["id"]):
                    s.name_speaker(n["id"], who, f"Name{count}")
                    named.setdefault((n["started"], who), []).append(f"Name{count}")
            elif do < 0.65 and notes:
                s.set_note(rng.choice(notes)["id"], title=f"T{count}")
            elif do < 0.76:
                d.say(f"said {count}")
                said.add(f"said {count}")
            elif do < 0.80 and s.history():
                h = rng.choice(s.history())
                gone.add(h["text"])
                s.delete_history(h["id"])
            elif do < 0.84:
                next(d.sync.items.outgoing(d.sync.over), None)  # marked as sent, and then killed
                d.again()
            elif do < 0.87 and d.sync.id not in removed:  # what a removed device does with an old register is in test_sync_repairs.py
                papers.add(words := sealed.phrase_of(rng.randbytes(16)))
                d.sync.new_phrase(words)
            elif do < 0.90 and saved:
                store.restore(server.parent, saved)
                call.app.logins.things.clear()
                saved = None
            elif do < 0.93:
                saved = tmp_path / "backup.db"
                call.app.store.backup(saved)
            elif do < 0.96 and d.sync.id not in removed and len(there := [x for x in devices if x is not d and x.sync.on and x.sync.id not in removed]) > 1:
                other = rng.choice(there).sync.id
                removed.add(other)
                d.sync.remove(other)
            else:
                d.again()
        except Trouble as e:
            if e.why == "forged" and any(x.sync.on and x.sync.id in removed for x in devices):
                return  # one that was removed came back with the backup, and wrote a page. The user was told to set it up again
            assert e.why != "forged", e
            if e.why == "removed":  # it finds out, and comes back as a new device
                d.sync.forget()
    call.lose = lambda: False
    monkeypatch.setattr(items, "QUIET_S", 0)
    for n in range(14):
        for d in devices:
            try:
                if d.sync.on:
                    d.round()
                elif n > 4:
                    join(d)
            except Trouble as e:
                if e.why == "forged" and any(x.sync.on and x.sync.id in removed for x in devices):
                    return
                assert e.why in ("removed", "unknown"), e
                if d.sync.on and (e.why == "removed" or n > 3):  # let in after the backup, by one that was removed itself: it has to join again
                    d.sync.forget()

    def seen(d: Device):
        notes = sorted((n["started"], n["title"], n["private"], [p["said"] for p in d.store.parts(n["id"])]) for n in d.store.notes())
        return notes, sorted(d.said()), d.sync.page.hash, d.sync.items.marks()
    here = [d for d in devices if d.sync.on]
    if not here:
        return  # everybody was removed by somebody. Only the phrase would help, see test_sync.py
    notes, there, _, _ = seen(here[0])
    assert all(seen(d) == seen(here[0]) for d in here)
    assert said - gone <= {*there, *(t for d in devices if d not in here for t in d.said())}, "nothing that was said is missing"
    for started, title, on, parts in notes:
        assert on or started not in private, title
        for who, part in zip(("s1", "s2"), parts):
            assert (started, who) not in named or part.partition(":")[0] in named[started, who], part
    assert here[0].sync.page.ways.keys() <= {sealed.phrase_keys(sealed.entropy_of(p)).sign for p in papers}, "a recovery phrase that nobody has seen"
    for d in here:
        d.notices.clear()
        d.round()
        assert not d.notices, "and then it's quiet"
