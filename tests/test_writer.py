"""Turning what a model answers into notes."""
from sotto import writer


def test_sections_and_todos():
    d = writer.Draft(1)
    d.add("### Exams (0:00)\n- The **midterm** is hard\nTODO: study\n\n---\n\n### Rivers (2:10)\n- fast", "- TODO: **Midterm** on October 23\n**TODO:** Read chapter 7\nTODO: none")
    assert d.sections == [("Exams (0:00)", "- The **midterm** is hard\n- study"), ("Rivers (2:10)", "- fast")]
    assert d.todo == ["**Midterm** on October 23", "Read chapter 7"]
    d.add("```markdown\n## Rivers, continued (2:10)\n- slow\n```")
    assert d.sections[-1] == ("Rivers (2:10)", "- fast\n- slow"), "the same topic isn't started twice"
    d.add("NOTHING.")
    d.add("### Code (9:00)\n```c\n# not a heading\n---\nTODO: x\n```")
    assert d.sections[-1][1] == "```c\n# not a heading\n---\nTODO: x\n```" and d.done == 4
    title, notes = d.finish('**TITLE:** "Rivers and exams"\nSUMMARY: Rivers\nare fast.')
    assert title == "Rivers and exams" and notes.startswith("Rivers are fast.\n\n**To do**\n\n- [ ] **Midterm** on October 23\n- [ ] Read chapter 7\n\n### Exams")


def test_a_deadline_mentioned_twice_is_listed_once():
    todo = []
    for t in ("Read chapter 7", "Read chapter 7 before Thursday", "Homework 4 due October 14", "Homework 5 due October 21", "read the chapter 7"):
        writer._add_new(todo, t)
    assert todo == ["Read chapter 7 before Thursday", "Homework 4 due October 14", "Homework 5 due October 21"]


def test_stretches_never_change_once_full():
    parts = [{"at": str(i), "text": "word " * 400} for i in range(12)]
    for n in range(1, 13):
        some = writer.stretches(parts[:n])
        assert sum(some, []) == parts[:n] and [s for s in some if writer.full(s)] == writer.stretches(parts)[:sum(map(writer.full, some))]


def test_weekdays_nobody_said_are_removed():
    said = "Homework 4 is due Tuesday, October 14. The midterm is on October 23, in class. Office hours are Wednesday at 2. The break starts November 26, a Thursday."
    fix = lambda t: writer._said_days(t, said)  # noqa: E731
    assert fix("Midterm: Wednesday, October 23, in class") == "Midterm: October 23, in class"
    assert fix("Midterm on October 23 (Wednesday), in class") == "Midterm on October 23, in class"
    for right in ("Due Tuesday, October 14 at 11:59", "Break from Thursday, November 26", "Office hours Wednesday at 2", "Due October 14, Tuesday night", "October 23, 75 minutes"):
        assert fix(right) == right


def test_lists_are_understood_in_both_ways_models_write_them():
    d = writer.Draft(1, "meeting")
    d.add("### Budget (0:10)\n- fine", "**TODO:**\n\nTODO: Sam: new quote, Wednesday\n\n**Deadlines:**\n- Quote: Wednesday\n\n**DECIDED:**\n\n- Budget is 12,000\n- No blog\n\nOPEN:\n1. Who writes the texts?\n- none")
    assert d.todo == ["Sam: new quote, Wednesday"] and d.decided == ["Budget is 12,000", "No blog"] and d.open == ["Who writes the texts?"]
    d.merge("DECIDED: Budget is 12,000, no blog\nTODO: Sam: new quote, Wednesday\nOPEN: Who writes the texts?")
    assert d.decided == ["Budget is 12,000, no blog"]
    d.merge("DECIDED: Budget agreed\nTODO: Sam: new quote, Wednesday\nOPEN: Who writes the texts?")
    assert "Budget is 12,000, no blog" in d.decided, "what the tidy list lost is put back"
    assert "**Still open**\n\n- Who writes the texts?" in d.finish("TITLE: x\nSUMMARY: y")[1]


def test_a_tidy_list_can_neither_lose_nor_invent_anything():
    d = writer.Draft(1, "meeting")
    todo = ["Dana: send the logo", "Sam: write the quote by Wednesday", "Marcus: open the Square account", "Priya: pick five photos", "Dana: decide on the texts"]
    d.todo, d.decided = list(todo), ["The site stays with Square"]
    d.merge("TODO: Dana: send the logo by May 12 for $400")
    assert d.todo == todo and d.decided == ["The site stays with Square"]
    d.merge("DECIDED: The site stays with Square\nTODO: Dana: send the logo and decide on the texts\nTODO: Sam: write the quote by Wednesday\nTODO: Marcus: open the Square account\nTODO: Priya: pick five photos\nTODO: Buy a yacht")
    assert d.todo == ["Dana: send the logo and decide on the texts", "Sam: write the quote by Wednesday", "Marcus: open the Square account", "Priya: pick five photos"]


def test_nobody_gets_somebody_elses_job():
    d = writer.Draft(1, "meeting")
    d.todo = ["Dana: send the logo", "Tom: book the room", "Sam: pay the printer $400", "Sam: pay the painter $900"]
    was = list(d.todo)
    d.merge("TODO: Tom: send the logo\nTODO: Dana: book the room\nTODO: Sam: pay the printer $900\nTODO: Sam: pay the painter $400")
    assert sorted(d.todo) == sorted(was)
    d.todo = ["Sam: is going to book the big meeting room downstairs", "Dana: send the logo", "Priya: pick the photos", "Tom: write the texts"]
    d.merge("TODO: Sam: book the meeting room\nTODO: Dana: send the logo\nTODO: Priya: pick the photos\nTODO: Tom: write the texts")
    assert d.todo == ["Sam: book the meeting room", "Dana: send the logo", "Priya: pick the photos", "Tom: write the texts"], "shorter is fine, and not listed twice"


def test_what_was_decided_later_replaces_what_was_said_first():
    d = writer.Draft(1, "meeting")
    d.decided, d.todo = ["The launch date is March 1", "The budget is 12,000"], ["Dana: send the logo", "Sam: write the quote"]
    d.merge("DECIDED: The launch date is March 10\nDECIDED: The budget is agreed\nTODO: Dana: send the logo\nTODO: Sam: write the quote")
    assert "The launch date is March 1" in d.decided, "March 10 was never found, so it was made up"
    d.decided = ["The launch date is March 1", "The launch date moves to March 10", "The budget is 12,000"]
    d.merge("DECIDED: The launch date moves to March 10\nDECIDED: The budget is agreed\nTODO: Dana: send the logo\nTODO: Sam: write the quote")
    assert d.decided == ["The launch date moves to March 10", "The budget is agreed", "The budget is 12,000"]


def test_only_meetings_have_open_questions():
    d = writer.Draft(1, "lecture")
    d.add("### Channels (0:10)\n- **Open**: ions flow through\n- **Closed**: nothing does", "NOTHING")
    assert "**Open**: ions flow through" in d.body()


def test_no_long_dashes():
    d = writer.Draft(1, "meeting")
    d.add("### Launch (0:10)\n- March 10 \u2014 four days before the sale\n\n```\na \u2014 b\n```", "TODO: Sam: send the quote \u2014 by Wednesday")
    out = d.finish("TITLE: x\nSUMMARY: It moves to March 10 \u2014 four days before the sale.")[1]
    assert "March 10, four days" in out and "send the quote, by Wednesday" in out and "a \u2014 b" in out


def test_speakers_are_owners_and_their_names_only_guesses():
    d = writer.Draft(1, "meeting")
    said = [{"at": "0:00", "start": 0, "text": "Can you send the logo, Dana?", "who": "Speaker 1", "said": "Speaker 1: Can you send the logo, Dana?"},
            {"at": "0:05", "start": 5, "text": "Sure, and Tom Fischer will help me.", "who": "Speaker 2", "said": "Speaker 2: Sure, and Tom Fischer will help me."}]
    notes, tasks, names = d.messages(said)
    assert all("[0:00] Speaker 1: Can you" in m[1]["content"] and "Every paragraph begins with who says it" in m[1]["content"] for m in (notes, tasks, names))
    assert "doesn't say who is speaking" not in notes[1]["content"] and "Say in each TODO who does it" in tasks[1]["content"] and "Task: find out" in names[1]["content"]
    assert '"You:" is the reader' not in tasks[1]["content"] and "apart by their voices" in tasks[1]["content"]
    assert len(d.messages([{"at": "0:00", "text": "Just me."}])) == 2, "one voice: nothing about speakers"
    text = " ".join(p["text"] for p in said)
    d.add("### Logo (0:00)\n- Dana (Speaker 2) sends it", "TODO: Dana (Speaker 2): send the logo\nTODO: Speaker 1 (Dana): nothing\nTODO: Speaker 1 (Monday) calls", text)
    assert d.todo == ["Dana: send the logo", "Dana: nothing", "Speaker 1 (Monday) calls"] and "- Dana sends it" in d.body()
    d.heard.clear()
    d.add_names("Speaker 1 = Robert\n- **Speaker 3**: Tom Fischer (he helps)\nSpeaker 2 = unknown\nNOTHING", text)
    assert d.suggestions() == {"Speaker 3": "Tom Fischer"}, "nobody said Robert"
    d.add_names("Speaker 2 = Dana", text)
    assert d.suggestions() == {"Speaker 2": "Dana", "Speaker 3": "Tom Fischer"}
    d.add_names("Speaker 1 = Dana", text)
    assert d.suggestions() == {"Speaker 3": "Tom Fischer"}, "two people with one name: no guess"


def test_two_people_with_the_same_task_keep_one_each():
    d = writer.Draft(1, "meeting")
    d.add("NOTHING", "TODO: Speaker 1: send the numbers by Friday\nTODO: Speaker 2: send the numbers by Friday\nTODO: Speaker 1: send the numbers by Friday")
    assert d.todo == ["Speaker 1: send the numbers by Friday", "Speaker 2: send the numbers by Friday"]
    d.decided, d.open = ["The launch is on March 10"], ["Who writes the texts?"]
    d.merge("DECIDED: The launch is on March 10\nTODO: Speaker 2: send the numbers by Friday\nTODO: Dana: send the numbers by Friday\nOPEN: Who writes the texts?")
    assert sorted(d.todo) == ["Speaker 1: send the numbers by Friday", "Speaker 2: send the numbers by Friday"], "nobody's is lost, and Dana was made up"


def test_small_models_leave_out_the_word_todo():
    d = writer.Draft(1, "meeting")
    d.add("NOTHING", "Speaker 1: write to the two people on the waiting list today.\n- **Priya**: print the handout on Friday\nNote: this is all.\nTODO: Speaker 2: pay the deposit\nDECIDED: lunch will be brought by everyone\nOPEN: the room isn't confirmed yet",
          "I'll write to the two people. Priya, can you print the handout on Friday? I pay the deposit. Everyone brings lunch. The room isn't confirmed yet.")
    assert d.todo == ["Speaker 1: write to the two people on the waiting list today.", "Priya: print the handout on Friday", "Speaker 2: pay the deposit"]
    assert d.decided == ["lunch will be brought by everyone"] and d.open == ["the room isn't confirmed yet"]


def test_what_one_person_will_do_is_theirs_to_do():
    d = writer.Draft(1, "meeting")
    d.add("NOTHING", "DECIDED: Lena will have a fix for the crash by Thursday\nDECIDED: Square will handle the payments\nDECIDED: Speaker 2 will spend an hour a day on the inbox\nDECIDED: Tom will be the host\nDECIDED: the launch will move to March 10",
          "Lena, can you fix the crash? Yes, by Thursday. Square handles the payments. I'll spend an hour a day on the inbox. Tom, you're the host. The launch moves to March 10.")
    assert d.todo == ["Lena: have a fix for the crash by Thursday", "Speaker 2: spend an hour a day on the inbox"]
    assert d.decided == ["Square will handle the payments", "Tom will be the host", "the launch will move to March 10"]
