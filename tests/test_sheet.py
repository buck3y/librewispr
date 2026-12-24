"""The finished notes as a page: summary, lists, topics, and each slide with the topic it was shown for."""
from datetime import datetime

from sotto import sheet, writer

WRITTEN = """Schedulers decide who runs next.

**To do**

- [ ] Read chapter 7 before Thursday

**For the exam**

- Turnaround and response time by hand

**Key terms**

- **Turnaround time**: completion minus arrival

### Metrics (0:10)

- **Turnaround** is from arrival to the end

### FIFO (2:00)

```
### not a heading
```

### Round robin (1:05:30)

- A time slice"""


def slide(n, start):
    return {"n": n, "start": start, "at": f"{start // 60}:{start % 60:02}", "picture": f"/x/{n}.jpg", "text": ""}


def test_a_page():
    p = sheet.page(WRITTEN, [slide(1, 0), slide(2, 100), slide(3, 125), slide(4, 4000)])
    assert p["summary"] == "Schedulers decide who runs next."
    assert [(x["title"], len(x["items"])) for x in p["lists"]] == [("To do", 1), ("For the exam", 1), ("Key terms", 1)]
    assert p["lists"][0]["items"][0]["text"] == "Read chapter 7 before Thursday" and p["lists"][2]["items"][0] == {"text": "completion minus arrival", "term": "Turnaround time"}
    assert [(t["title"], t["at"], [s["n"] for s in t["slides"]]) for t in p["topics"]] == [("Metrics", "0:10", [1, 2]), ("FIFO", "2:00", [3]), ("Round robin", "1:05:30", [4])]
    assert "### not a heading" in p["topics"][1]["body"]
    assert sheet.page("With **bold** and `nice`.")["summary"] == "With bold and nice."
    assert sheet.page("", []) == {"summary": "", "lists": [], "topics": []}


def test_a_slide_shown_just_before_its_topic():
    topics = sheet.page("### One (0:00)\n\n- a\n\n### Two (1:40)\n\n- b")["topics"]
    assert [t["title"] for t in topics] == ["One", "Two"]
    p = sheet.page("### One (0:00)\n\n- a\n\n### Two (1:40)\n\n- b", [slide(1, 0), slide(2, 95), slide(3, 200)])
    assert [[s["n"] for s in t["slides"]] for t in p["topics"]] == [[1], [2, 3]], "it was up for most of the second one"


def test_a_slide_goes_where_its_words_are():
    """From a real call of one minute: the times are only known by the passage, so by them alone both slides came one topic too late."""
    written = ("### German translation (0:00)\n\n- Translation at **82%**.\n- Translators need **one more week**.\n\n### Windows installer testing (0:00)\n\n- Installer currently **being tested**.\n\n"
               "### Printing crash fix (0:00)\n\n- Fix is **done**.\n- Needs **review**.\n\n### Release schedule (0:17)\n\n- Testing runs **January 4th to January 8th**.\n- Release on **January 14th**.\n\n"
               "### Announcement draft (0:34)\n\n- Draft sent by **January 12th**.\n\n### Windows 10 support (0:34)\n\n- Decision pending **mailing list**.")
    left = {**slide(1, 7), "text": "# What is left\n\n- German translation: 82% done\n- Installer for Windows: being tested\n- Crash when printing: fixed, needs a review"}
    plan = {**slide(2, 28), "text": "# Schedule\n\nJan 4 to Jan 14\n\n- Testing\n- German translation\n- Announcement\n- Release"}
    assert [[s["n"] for s in t["slides"]] for t in sheet.page(written, [left, plan])["topics"]] == [[1], [], [], [2], [], []]


def test_topics_by_the_time_of_day():
    began = datetime(2026, 12, 23, 13, 58, 20).timestamp()
    p = sheet.page("### One (1:58 PM)\n\n- a\n\n### Two (2:05 PM)\n\n- b", [slide(1, 30), slide(2, 500)], began)
    assert [(t["title"], t["at"], [s["n"] for s in t["slides"]]) for t in p["topics"]] == [("One", "1:58 PM", [1]), ("Two", "2:05 PM", [2])]
    assert sheet.seconds("12:10 AM", datetime(2026, 12, 23, 23, 50).timestamp()) == 1200, "past midnight"


def test_pictures_in_the_file():
    out = sheet.with_pictures(WRITTEN, [slide(2, 100), slide(3, 125), slide(4, 4000)], "week 3 slides")
    assert "### Metrics (0:10)\n\n![Slide at 1:40](week%203%20slides/1.40.jpg)\n\n- **Turnaround**" in out
    assert out.index("Round robin (1:05:30)") < out.index("1.06.40.jpg") and out.count("![Slide") == 3
    assert sheet.with_pictures(WRITTEN, [], "x") == WRITTEN


def test_terms_and_exam_only_if_they_were_said():
    d = writer.Draft(1, "lecture")
    said = "Turnaround time is completion minus arrival, and you will have to compute that by hand on the midterm."
    study = ("TERM: Turnaround time: completion minus arrival\nTERM: Convoy effect: short jobs wait\nEXAM: Compute turnaround time by hand\n"
             "EXAM: The history of Unix pipelines\nTERM: **Turnaround time:** something else")
    d.add("### Metrics (0:10)\n\n- Turnaround", "TODO: Read chapter 7", said, study)
    _, body = d.finish("TITLE: x\nSUMMARY: y")
    assert "**For the exam**\n\n- Compute turnaround time by hand\n\n" in body and "**Key terms**\n\n- **Turnaround time**: completion minus arrival\n\n" in body
    assert "Convoy" not in body and "Unix" not in body
    small = writer.Draft(1, "lecture")  # what a small model really wrote
    small.add("### Metrics (0:10)\n\n- Turnaround", "", said, "Turnaround time: The time from arrival to completion.\n- **Midterm (exam)**: A test.\n\nEXAM: You will have to compute turnaround by hand.")
    assert small.terms == {"turnaroundtime": "**Turnaround time**: The time from arrival to completion.", "midtermexam": "**Midterm (exam)**: A test."}
    assert small.exam == ["You will have to compute turnaround by hand."]
    nobody = writer.Draft(1, "lecture")
    nobody.add("### Metrics (0:10)\n\n- Turnaround", "", "Turnaround time is completion minus arrival, which is important.", study)
    assert "Key terms" in nobody.finish("")[1] and "exam" not in nobody.finish("")[1], "the speaker never spoke of an exam"
    empty = writer.Draft(1, "lecture")
    empty.add("### A (0:00)\n\n- b", "NOTHING", "b")
    assert "exam" not in empty.finish("")[1] and "Key terms" not in empty.finish("")[1]


def test_you_and_the_call():
    ask = writer.Draft(1, "meeting").messages([{"start": 0, "at": "0:00", "text": "I'll do it", "who": "You", "said": "You: I'll do it"}])[1][1]["content"]
    assert "[0:00] You: I'll do it" in ask and '"You:" is the reader' in ask and "never guess" not in ask
    call = writer.Draft(1, "meeting").messages([{"start": 0, "at": "0:00", "text": "Can you do it?", "who": "Call", "said": "Call: Can you do it?"}])[1][1]["content"]
    assert "never guess which of them" in call and '"You:" is the reader' not in call
    assert "You:" not in writer.Draft(1, "meeting").messages([{"start": 0, "at": "0:00", "text": "I'll do it"}])[1][1]["content"]
