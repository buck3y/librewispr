"""Three devices that do anything, in any order, with answers that get lost. In the end they agree, and no word of a person is missing."""
import os
import random
import time

import pytest

from sotto import items, sync
from sotto.sync import Trouble
from syncing import Device, directly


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
        return words, d.snippets(), sorted(d.said()), notes, {k: v for k, v in d.config["style_notes"].items() if v}, d.config["styles"], [dict(r) for r in d.store.db.execute("SELECT * FROM confusions ORDER BY heard, typed")]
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
