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
    assert d.decided == ["Budget is 12,000, no blog"], "a tidy list that lost a number isn't used"
    assert "**Still open**\n\n- Who writes the texts?" in d.finish("TITLE: x\nSUMMARY: y")[1]
