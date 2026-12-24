"""A night's work: is it only used when it helps, can it be undone, and does it keep out of the way?"""
import sqlite3
import time
from contextlib import suppress

from sotto import overnight
from sotto.habits import Example, Habit, Habits, made_up
from sotto.store import Store


def dictate(s, plain, wanted=None, kind="other"):
    """One dictation, with the habits there are, and what the person made of it."""
    s.add(plain, s.habits().apply(plain, kind), "app", 5, 500, True, True, kind=kind, plain=plain)
    if wanted:
        s.edit_history(s.db.execute("SELECT max(id) FROM history").fetchone()[0], wanted, learn=False)


def night(s, **kw):
    examples, seen, upto = s.examples()
    n = overnight.study(examples, seen, s.habits().all, s.unwanted(), **kw)
    if n and n.better:
        s.add_night(n.new, n.changed, n.gone, n.tested, n.before, n.after, upto)
    return n


def busy_day(s):
    for i in range(6):
        dictate(s, f"The blood pressure is {120 + i} today.", f"The BP is {120 + i} today.")
        dictate(s, f"Wait for bed {i}.")


def test_a_night_teaches_it_and_the_next_day_uses_it():
    s = Store(":memory:")
    assert night(s) is None  # nothing to go on yet
    busy_day(s)
    n = night(s)
    assert n.better and n.after < n.before and [(h.said, h.typed) for h in s.habits().all] == [("blood pressure", "BP")]
    assert s.last_night()["new"][0].typed == "BP" and s.last_night()["tested"] == 6
    dictate(s, "Her blood pressure is low.")
    assert s.history()[0]["text"] == "Her BP is low."
    assert night(s) is None  # nobody corrected anything since


def test_what_does_not_help_is_thrown_away():
    s = Store(":memory:")
    for i, (a, b) in enumerate([("Monday", "Tuesday"), ("the red one", "the blue one"), ("Anna", "Bert"), ("ten", "twelve"), ("yes", "no"), ("tea", "coffee")]):
        dictate(s, f"Let's say {a} for number {i}.", f"Let's say {b} for number {i}.")
    n = night(s)
    assert not n.better and s.habits().all == [] and s.last_night() is None


def test_undoing_a_night_brings_back_the_day_before_for_good():
    s = Store(":memory:")
    busy_day(s)
    night(s)
    for i in range(6):
        dictate(s, f"Milligrams given: {i}.", f"mg given: {i}.")
    night(s)
    assert {h.typed for h in s.habits().all} == {"BP", "mg"}
    s.undo_night()
    assert {h.typed for h in s.habits().all} == {"BP"}
    night(s)
    assert {h.typed for h in s.habits().all} == {"BP"}  # it doesn't come back by itself


def test_one_habit_can_be_deleted_and_stays_away():
    s = Store(":memory:")
    busy_day(s)
    night(s)
    s.delete_habit("blood pressure", "BP")
    busy_day(s)
    night(s)
    assert s.habits().all == [] and s.habits().apply("Her blood pressure is low.", "other") == "Her blood pressure is low."


def test_changing_it_back_unlearns_it():
    s = Store(":memory:")
    busy_day(s)
    night(s)
    for i in range(6):
        dictate(s, f"The blood pressure is {i} today.", f"The blood pressure is {i} today, please.")
    night(s)
    assert s.habits().all == []


def test_habits_outlive_the_dictations_they_came_from():
    s = Store(":memory:")
    busy_day(s)
    night(s)
    s.delete_history()
    for i in range(6):
        dictate(s, f"Given {i} milligrams.", f"Given {i} mg.")
    night(s)
    assert {h.typed for h in s.habits().all} == {"BP", "mg"}
    s.forget_learned()
    assert s.habits().all == [] and s.last_night() is None


def test_it_stops_when_someone_comes_back():
    s = Store(":memory:")
    busy_day(s)
    assert night(s, stopped=lambda: True) is None and s.habits().all == []


def test_only_at_a_good_moment(monkeypatch):
    monkeypatch.setattr(overnight, "plugged_in", lambda: True)
    monkeypatch.setattr(overnight, "calm", lambda: True)
    long_ago = time.monotonic() - 3600
    assert overnight.good_moment(long_ago, 0)
    assert not overnight.good_moment(time.monotonic() - 60, 0)          # someone was just here
    assert not overnight.good_moment(long_ago, time.time() - 3600)      # it already ran tonight
    monkeypatch.setattr(overnight, "plugged_in", lambda: False)
    assert not overnight.good_moment(long_ago, 0)


def test_the_present_habits_are_the_ones_to_beat():
    same = [Example("other", f"Bed {i} has a blood pressure problem.", f"Bed {i} has a BP problem.", True) for i in range(8)]
    n = overnight.study(same, 0, [Habit("blood pressure", "BP", ("other",), 5)], set())
    assert not n.better and n.before == n.after == 0
    assert Habits(n.habits).apply("Blood pressure", "other") == "BP"


def test_a_dictation_uses_the_habits_and_remembers_the_text_without_them():
    from sotto.config import Config
    from sotto.engine import Session
    from sotto.learn import Personal

    class Client:
        config = Config()

        def clean(self, raw, *_):
            return raw.capitalize(), True
    client = Client()
    habits = Habits([Habit("pull request", "PR", ("work",), 3)])
    here = Session(client, {"class": "slack"}, Personal(), [{"trigger": "my link", "text": "https://example.com"}], None, habits=habits)
    assert here._clean("the pull request is at my link", "") == ("The PR is at https://example.com", True, "The pull request is at https://example.com")
    assert Session(client, {"class": "thunderbird"}, Personal(), [], None, habits=habits)._clean("the pull request", "")[0] == "The pull request"
    assert Session(client, {"class": "slack"}, Personal(), [], None)._clean("the pull request", "")[0] == "The pull request"  # switched off


def test_the_clean_up_model_sees_earlier_corrections_only_if_that_helps():
    from sotto.store import NO_SHOWING
    s = Store(":memory:")
    for i in range(12):
        s.add(f"patient {i} walked", f"Patient {i} walked.", "app", 5, 500, True, True, kind="other", plain=f"Patient {i} walked.")
        s.edit_history(i + 1, f"Pt {i} walked.", learn=False)
    examples = s.examples()[0]

    def copies(e, earlier):  # a model that does as it's shown
        if not earlier:
            return e.got
        assert all(raw != e.raw for raw, _ in earlier.like(e.raw, e.kind))  # never the answer itself
        return e.got.replace("Patient", earlier.like(e.raw, e.kind)[0][1].split()[0])
    assert overnight.try_showing(examples, Habits(), copies) == (7, 7, 0)
    assert overnight.try_showing(examples, Habits(), lambda e, earlier: e.got) == (7, 7, 7)
    assert overnight.try_showing(examples, Habits(), copies, stopped=lambda: True) is None
    assert overnight.try_showing(examples[:6], Habits(), copies) is None
    assert s.earlier() is None
    s.add_night([], [], [], 7, 7, 0, time.time(), shown=True)
    assert s.last_night()["shown"] and s.earlier().like("patient 40 fell", "other")[0][1].startswith("Pt")
    s.undo_night()
    assert s.earlier() is None and NO_SHOWING in s.unwanted()


def test_nothing_is_made_up_from_what_the_model_was_shown():
    seen = "Lansoprazole 30 mg OD Catheter removed bisoprolol ondansetron amlodipine"
    assert made_up("Clopidogrel 75 mg once a day", "Clopidogrel 30 mg OD", seen) == ["30"]
    assert made_up("Kenya removed", "Catheter removed", seen) == ["catheter"]
    assert made_up("We may have Norfaris", "We may have ondansetron", seen) == ["ondansetron"]
    assert made_up("Clopidogrel 30 mg once a day", "Clopidogrel 30 mg OD", seen) == []
    assert made_up("the cathetor is out", "The catheter is out", seen) == []
    assert made_up("Amber upon 10 milligrams, by Sopranov withheld", "Amlodipine 10 mg, bisoprolol withheld", seen) == []


def test_a_night_is_saved_whole_or_not_at_all(monkeypatch, tmp_path):
    """LibreWispr is killed, or the computer loses power, in the middle of saving."""
    s = Store(tmp_path / "s.db")
    busy_day(s)
    night(s)
    for i in range(6):
        dictate(s, f"Given {i} milligrams.", f"Given {i} mg.")
    put = Store._put_habits

    def killed(self, habits, n=0):
        put(self, habits, n)
        raise KeyboardInterrupt
    monkeypatch.setattr(Store, "_put_habits", killed)
    try:
        night(s)
    except KeyboardInterrupt:
        pass
    monkeypatch.undo()
    s = Store(tmp_path / "s.db")
    assert [h.typed for h in s.habits().all] == ["BP"] and s.last_night()["tested"] == 6 and len(s.examples()[0]) == 18
    night(s)
    assert {h.typed for h in s.habits().all} == {"BP", "mg"}, "the next night does it again"


def test_a_full_disk_costs_a_night_and_nothing_else(window):
    from test_notes import fill
    w = window(overnight=True)
    s = w.store
    for i in range(297):  # enough that what is learned needs a new page
        word = "Zor" + "".join("bdfgklmnprtv"[i % 99 // 12 ** k % 12] + "aeiou"[(i % 99 + k) % 5] for k in range(3)) + "heimerbrunnen"
        dictate(s, f"Ask {word.lower()} for the plan on day {i}.", f"Ask {word} for the plan on day {i}.")
    room = s.db.execute("PRAGMA max_page_count").fetchone()[0]
    fill(s)
    for size in (4000, 400, 4):  # and nothing is left over in the pages there are
        with suppress(sqlite3.OperationalError):
            for i in range(2000):
                s.mark_seen(f"{i:04}" * size, 0)
    w.hub.nightShift(now=True)
    assert w.wait(lambda: not w.hub._studying, 60)
    assert not s.habits().all and not w.hub.lastNight and sum(e.corrected for e in s.examples()[0]) == 297
    s.db.execute(f"PRAGMA max_page_count={room}")
    w.hub.nightShift(now=True)
    assert w.wait(lambda: not w.hub._studying, 60)
    assert len(s.habits().all) == 99 and w.hub.lastNight["title"] == "LibreWispr learned 99 things last night"


def test_recordings_are_never_learned_from_least_of_all_private_ones(window):
    w = window(overnight=True, learn=True)
    s = w.store
    n = s.new_note("meeting")
    for i in range(6):
        s.add_part(n, i, i, f"the blood pressure is {i}", f"The BP is {i}.")
    s.set_note(n, written="The BP is fine", seconds=60, private=1)
    for i in range(6):
        w.notes._left[n], w.notes._waiting = 1, 1
        w.notes._save(n, 10 + i, i, "x", "Ask Wojciechowski about the Zanzibarium.", "/nowhere/x.wav")
    w.hub.nightShift(now=True)
    assert w.wait(lambda: not w.hub._studying, 5)
    assert s.examples()[0] == [] and not s.habits().all and not s.words() and not s._all("SELECT * FROM seen")
