"""A night's work: is it only used when it helps, can it be undone, and does it keep out of the way?"""
import time

from sotto import overnight
from sotto.habits import Example, Habit, Habits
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
        s.add_night(n.habits, n.new, n.tested, n.before, n.after, upto)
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
