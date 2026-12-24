"""The devices for selfhost.sh, which sets up the server. Each call is a new program: what they know has to come from their files."""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent)]
what, folder, *rest = sys.argv[1:]
for v in ("CONFIG", "DATA", "CACHE"):
    os.environ[f"XDG_{v}_HOME"] = folder
os.environ["SOTTO_HOME"] = f"{folder}/home"

from syncing import Device, let_in, settle  # noqa: E402

from sotto.sync import read_link  # noqa: E402

laptop, phone = Device(Path(folder), "Laptop"), Device(Path(folder), "Phone")
begun = time.monotonic()


def equal() -> bool:
    return (laptop.words(), laptop.snippets(), laptop.said()) == (phone.words(), phone.snippets(), phone.said()) and laptop.sync.items.marks() == phone.sync.items.marks()


if what == "setup":
    link = read_link(rest[0])
    phrase = laptop.sync.set_up(link["server"], link["invite"], "Laptop")
    assert len(phrase.split()) == 12
    let_in(laptop, phone)
    laptop.store.add_word("Qwen", "quen")
    phone.store.add_snippet("sig", "Best,\nMe")
    for d in (laptop, phone):
        d.sync.switch("history", True)
    laptop.say("Pick up where I left off")
    settle(laptop, phone)
    assert equal() and phone.words() == {"Qwen": "quen"} and phone.store.history()[0]["from"] == "Laptop"
elif what == "many":
    with laptop.store.db as db:
        db.executemany("INSERT INTO history(ts,raw,text,app,words,speech_s,latency_ms) VALUES(?,?,?,'ghostty',20,8,600)",
                       [(1.7e9 + n, f"raw {n} " * 12, f"Dictation number {n}. " * 8) for n in range(10_000)])
    laptop.round()
    print(f"sent in {time.monotonic() - begun:.1f} s")
    begun = time.monotonic()
    phone.round()
    print(f"fetched in {time.monotonic() - begun:.1f} s")
    assert equal() and phone.store.db.execute("SELECT COUNT(*) FROM history").fetchone()[0] == 10_001
elif what == "change":
    laptop.store.add_word("AfterTheBackup")
    phone.store.delete_snippet(phone.store.snippets()[0]["id"])
    settle(laptop, phone)
    assert equal()
elif what == "healed":
    settle(phone, laptop, phone)
    assert equal() and "AfterTheBackup" in laptop.words() and laptop.snippets() == {} and any("older state" in n for n in laptop.notices + phone.notices)
    print("the devices put back what the backup didn't have")
elif what == "same":
    settle(laptop, phone)
    assert equal() and not laptop.notices + phone.notices
elif what == "move":
    for d in (laptop, phone):
        d.sync.move(rest[0])
    word = f"Word{time.time():.0f}"
    laptop.store.add_word(word)
    settle(laptop, phone)
    assert equal() and word in phone.words() and phone.sync.data["server"] == rest[0]
else:
    raise SystemExit(f"What is {what}?")
print(f"ok, {what}")
