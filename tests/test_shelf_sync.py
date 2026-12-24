"""Sync and the folder at once: three devices, each with files that somebody edits while it syncs. In the end they agree, the files too, and nothing is there twice."""
import os
import random
import shutil
import time

import pytest

from sotto import items, sync
from sotto.shelf import history
from sotto.shelf.mirror import Mirror
from sotto.sync import Trouble
from syncing import Device, directly, let_in


class Folder(Device):
    def __init__(self, folder, name):
        super().__init__(folder, name)
        self.home = self.folder / "home"
        self.open()

    def open(self):
        self.mirror = Mirror(self.home, self.store.path, self.config, self.config.update)

    def files(self, look=True):
        self.mirror.round(look=look, last=True)
        self.store.reread()
        return self.mirror.trouble

    def change(self, name, fn):
        """Somebody saves a file."""
        path = self.home / name
        if path.exists() and (new := fn(path.read_text())) != path.read_text():
            path.write_text(new)
            return True


def same_text(text, old, new):
    return text.replace(f"\n\n{old}\n", f"\n\n{new}\n", 1)


@pytest.mark.parametrize("seed", range(int(os.environ.get("SOTTO_SEEDS", 10))))
def test_they_agree_in_the_end(tmp_path, monkeypatch, seed):
    rng = random.Random(seed)
    call = directly(None, tmp_path / "server")
    monkeypatch.setattr(sync.Server, "call", call)
    monkeypatch.setattr(items, "QUIET_S", 0)
    devices = [Folder(tmp_path, n) for n in ("A", "B", "C")]
    a = devices[0]
    a.sync.set_up("http://localhost", call.app.store.invite(1), "A")
    for d in devices[1:]:
        let_in(a, d)
    for d in devices:
        d.sync.switch("history", True)
        d.sync.switch("recordings", True)
    call.lose = lambda: rng.random() < 0.05
    names, written, gone, count = ["Qwen", "Ghostty", "Priyanka", "Kubernetes"], {}, set(), 0

    def text() -> str:
        nonlocal count
        count += 1
        return f"text{count}."

    for step in range(110):
        d, do = rng.choice(devices), rng.random()
        s, today = d.store, f"history/{time.strftime('%Y-%m-%d')}.md"
        if do < 0.25:
            try:
                d.round()
            except Trouble:
                pass
        elif do < 0.45:
            d.files(look=rng.random() < 0.7)
        elif do < 0.50:
            s.add_word(rng.choice(names), rng.choice(["", "quen", "goes tea"]))
        elif do < 0.55:
            d.change("words.txt", lambda t: t + f"{rng.choice(names)}: by hand\n")
        elif do < 0.58:
            d.change("words.txt", lambda t: "".join(line for line in t.splitlines(True) if not line.startswith(rng.choice(names))))
        elif do < 0.70:
            t = text()
            d.say(t)
            written[t] = f"said in step {step} on {d.name}"
        elif do < 0.75 and s.history():
            row, t = rng.choice(s.history()), text()
            if d.change(today, lambda f: same_text(f, row["text"], t)):  # what was in the file may not be the newest
                gone.add(row["text"])
                written[t] = f"corrected in step {step} on {d.name}"
                d.files()
        elif do < 0.79 and s.history():
            row = rng.choice(s.history())
            gone.add(row["text"])
            if rng.random() < 0.5:
                s.delete_history(row["id"])
            else:
                d.files()
                d.change(today, lambda f: "\n## ".join(e for e in f.split("\n## ") if f"\n\n{row['text']}\n" not in f"{e}\n"))
        elif do < 0.85:
            t = text()
            gone.add(d.snippets().get("sig"))
            if rng.random() < 0.5:
                s.add_snippet("sig", t)
            else:
                (d.home / "snippets").mkdir(parents=True, exist_ok=True)
                if (d.home / "snippets/sig.md").exists():
                    gone.add((d.home / "snippets/sig.md").read_text().strip())
                (d.home / "snippets/sig.md").write_text(t + "\n")
            written[t] = f"a snippet in step {step} on {d.name}"
        elif do < 0.90:
            n, t = s.new_note(), text()
            time.sleep(0.001)
            s.add_part(n, 0, 0, t, t)
            s.set_note(n, title=text(), seconds=5)
            written[t] = f"recorded in step {step} on {d.name}"
        elif do < 0.94 and s.notes():
            d.files()
            notes = sorted((d.home / "recordings").iterdir()) if (d.home / "recordings").exists() else []
            if notes:
                (rng.choice(notes) / "notes.md").write_text(text() + "\n")
        elif do < 0.96:
            d.change("config.toml", lambda t: t.replace("# keep_days = 0", f"keep_days = {rng.randint(100, 200)}"))
        elif do < 0.98:
            d.again()
            d.mirror.db.close()
            d.open()
        else:  # a new index, made from the folder
            if d.files() or d.mirror.left():  # `sotto folder index` says no then, too
                continue
            d.sync.items.db.close()
            d.mirror.db.close()
            d.store.db.close()
            for f in d.folder.glob("sotto.db*"):
                f.unlink()
            d.store = type(s)(d.folder / "sotto.db")
            d.open()
            d.files()
            d.sync = sync.Sync(d.folder, items.Styles(d.config), d.notices.append)
    call.lose = lambda: False
    for _ in range(6):
        for d in devices:
            for f in d.home.rglob("*"):  # not changed just now
                os.utime(f, (time.time() - 60, time.time() - 60))
            assert not d.files(), d.mirror.trouble
            d.round()
    for d in devices:
        assert not d.files()

    def seen(d):
        words = [(w["word"], sorted(filter(None, w["sounds"].split(", "))), w["source"]) for w in d.store.words()]
        notes = sorted((n["started"], n["title"], n["written"], [p["text"] for p in d.store.parts(n["id"])]) for n in d.store.notes())
        return words, d.snippets(), sorted(d.said()), notes
    assert seen(devices[0]) == seen(devices[1]) == seen(devices[2])
    for d in devices:
        said = [e[1][0] for f in (d.home / "history").glob("*.md") for e in history.read(f.read_bytes())[2]]
        assert sorted(said) == sorted(d.said()) and len(set(said)) == len(said), [(r["ts"], r["raw"], r["text"], r["device"][:4]) for r in d.store._all("SELECT * FROM history ORDER BY text") if said.count(r["text"]) > 1]
        folders = sorted(f.name for f in (d.home / "recordings").iterdir()) if (d.home / "recordings").exists() else []
        assert len(folders) == len(d.store.notes()), (folders, [n["title"] for n in d.store.notes()])
    left = {*devices[0].said(), *devices[0].snippets().values(), *(p["text"] for n in devices[0].store.notes() for p in devices[0].store.parts(n["id"]))}
    lost = {t: how for t, how in written.items() if t not in left and t not in gone}
    assert not lost
    before = devices[0].sync.items.marks()
    for d in devices:
        d.files()
        d.round()
    assert devices[0].sync.items.marks() == before, "and then they are quiet"
    shutil.rmtree(tmp_path)


def test_a_private_day_is_private_on_all_devices(tmp_path, monkeypatch):
    call = directly(None, tmp_path / "server")
    call.lose = lambda: False
    monkeypatch.setattr(sync.Server, "call", call)
    a, b = Folder(tmp_path, "A"), Folder(tmp_path, "B")
    a.sync.set_up("http://localhost", call.app.store.invite(1), "A")
    let_in(a, b)
    for d in (a, b):
        d.sync.switch("history", True)
    day = time.strftime("%Y-%m-%d")
    a.say("Secret plan")
    a.files()
    page = a.home / f"history/{day}.md"
    page.write_text("---\nprivate: true\n---\n" + page.read_text())
    a.files()
    a.round()
    b.round()
    b.files()
    assert b.store.private_days() == {day} and not b.store.history(private=False) and "private: true" in (b.home / f"history/{day}.md").read_text()
    b.store.set_private_day(day, False)
    b.round()
    a.round()
    a.files()
    assert not a.store.private_days() and "private" not in page.read_text()
