"""Does it learn how someone writes, and nothing else?"""
from sotto.habits import Example, Habit, Habits, learn


def ex(got, wanted=None, kind="other"):
    return Example(kind, got, wanted or got, wanted is not None)


def test_short_forms_and_numbers():
    h = learn([ex("Blood pressure 130 over 80, heart rate 72.", "BP 130/80, HR 72."), ex("Her blood pressure was fine.", "Her BP was fine."),
               ex("Heart rate 90, blood pressure 120 over 70.", "HR 90, BP 120/70."), ex("Top for number 42.", "Top for #42."), ex("Number 7 is done.", "#7 is done.")])
    use = Habits(h)
    assert use.apply("Blood pressure 145 over 90, heart rate 66.", "other") == "BP 145/90, HR 66."
    assert use.apply("The back of number 113 is glued.", "other") == "The back of #113 is glued."


def test_capitals_inside_a_sentence_but_not_at_its_start():
    h = Habits(learn([ex("We say the claimant is wrong.", "We say the Claimant is wrong."), ex("Ask the claimant, please.", "Ask the Claimant, please.")]))
    assert h.apply("That the claimant paid is clear.", "other") == "That the Claimant paid is clear."
    assert h.apply("Patients wait.", "other") == "Patients wait."


def test_a_habit_stays_with_its_kind_of_text():
    h = Habits(learn([ex("The patient slept.", "The pt slept."), ex("The patient is well.", "The pt is well."), ex("Dear Ann, the patient is well, um.", "Dear Ann, the patient is well.", "email")]))
    assert h.apply("The patient ate.", "other") == "The pt ate."
    assert h.apply("The patient ate.", "email") == "The patient ate."


def test_once_is_not_a_habit_and_neither_is_a_change_of_mind():
    assert learn([ex("See you on Monday.", "See you on Tuesday.")]) == []
    assert learn([ex("Meet on Monday.", "Meet on Tuesday."), ex("Back on Monday.", "Back on Friday."), ex("Monday is fine, um.", "Monday is fine.")]) == []


def test_what_is_usually_left_alone_is_left_alone():
    some = [ex("Use the database.", "Use the DB."), ex("Ask the database.", "Ask the DB.")]
    assert learn(some)
    assert learn(some + [ex(f"The database has {n} rows.") for n in range(20)]) == []


def test_sentence_starts_line_breaks_and_punctuation_survive():
    h = Habits([Habit("patient", "pt", ("other",)), Habit("query", "?", ("other",)), Habit("zum beispiel", "z. B.", ("other",)), Habit("milligrams", "mg", ("other",))])
    assert h.apply("Patient is well.\n\nQuery pneumonia, (patient) 5 milligrams.", "other") == "Pt is well.\n\n? pneumonia, (pt) 5 mg."
    assert h.apply("Wir wollen zum Beispiel mehr.", "other") == "Wir wollen z. B. mehr."
    assert h.apply("Zum, Beispiel", "other") == "Zum, Beispiel"


def test_half_a_short_form_is_worse_than_none():
    h = learn([ex("Apixaban 5 milligrams twice a day.", "Apixaban 5 mg BD."), ex("Bisoprolol twice a day.", "Bisoprolol BD."), ex("Metformin twice a day, held.", "Metformin BD, held."),
               ex("Amlodipine once a day.", "Amlodipine OD."), ex("Lansoprazole 15 milligrams once a day.", "Lansoprazole 15 mg OD.")])
    assert Habits(h).apply("Furosemide once a day.", "other") == "Furosemide OD."
    assert Habits(h).apply("Ramipril twice a day.", "other") == "Ramipril BD."
    assert Habits(h).apply("Codeine four times a day.", "other") == "Codeine four times a day."


def test_nothing_that_was_said_may_disappear():
    some = [ex("I kind of like it.", "I like it."), ex("It's kind of slow.", "It's slow."), ex("Um, take five.", "Take five."), ex("Um, take seven.", "Take seven."), ex("We need five more.", "We need more."), ex("Just five more.", "Just more.")]
    assert [x.said for x in learn(some)] == ["um"]


def test_it_reads_well_in_the_list():
    assert Habit("blood pressure <1> over <2>", "BP <1>/<2>", ()).shown() == ("blood pressure 12 over 34", "BP 12/34")
    assert Habit("the <1>nd of", "<1>", ()).shown() == ("the 22nd of", "22") and Habit("um", "", ()).shown() == ("um", "(nothing)")


def test_one_word_for_another_is_a_change_of_mind_however_often():
    from sotto.habits import _harmless
    for said, typed in (("staging", "production"), ("Thursday", "Friday"), ("Marcus", "Priya"), ("the staging", "the production"), ("approve", "reject")):
        assert not _harmless(said, typed)
        assert learn([ex(f"We talk about {said} number {i}, please.", f"We talk about {typed} number {i}, please.") for i in range(9)]) == []
    for said, typed in (("patient", "pt"), ("milligrams", "mg"), ("number", "No."), ("thanks", "thx"), ("history", "hx"), ("doctor", "Dr"), ("twice a day", "BD"), ("zum beispiel", "z. B."), ("and", "&"), ("e-mail", "email"), ("colour", "color"), ("cannot", "can't"), ("monday", "Mon")):
        assert _harmless(said, typed), (said, typed)


def test_it_stops_at_once_when_somebody_is_back():
    some = [ex(f"The blood pressure of patient {i} is fine today.", f"The BP of pt {i} is fine today.") for i in range(60)]
    asked = []
    known = [Habit("query", "?", ("other",))]
    assert learn(some, known, stopped=lambda: asked.append(1) or len(asked) > 5) == known and len(asked) < 9
    assert len(learn(some, known)) > 1
