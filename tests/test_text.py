import pytest

from sotto import text


def test_quick_clean_drops_fillers_and_stutters():
    assert text.quick_clean("Um so I uh I think the the plan, um, works") == "So I think the plan, works"
    assert text.quick_clean("I know that that is very very good") == "I know that that is very very good"


def test_fillers_inside_words_survive():
    assert text.quick_clean("Summer umbrellas hum") == "Summer umbrellas hum"


def test_snippets_ignore_punctuation_and_case():
    s = [{"trigger": "my calendar link", "text": "https://cal.example/me"}]
    assert text.expand_snippets("My calendar link.", s) == "https://cal.example/me"
    assert text.expand_snippets("Book via my calendar link, thanks", s) == "Book via https://cal.example/me, thanks"
    assert text.expand_snippets("my calendar linked", s) == "my calendar linked"


def test_plausible_accepts_cleanup():
    assert text.plausible("um meet at three p.m. on tuesday no wait wednesday", "Meet at 3 PM on Wednesday.")
    assert text.plausible("the cloud flare tunnel", "The Cloudflare tunnel", ["Cloudflare"])
    assert text.plausible("um uh", "")


def test_plausible_rejects_answers_and_summaries():
    assert not text.plausible("what's the capital of france", "The capital of France is Paris, a city known for the Eiffel Tower and its museums.")
    assert not text.plausible("write me a poem about the sea", "Waves crash upon golden shores, whispering secrets of ancient tides")
    assert not text.plausible("so today I went to the shop and bought milk and eggs and then I came home and cooked dinner for everyone", "Shopping and cooking.")


def test_categories():
    assert text.categorize("com.mitchellh.ghostty", "pi") == "prompts"
    assert text.categorize("firefox", "Inbox - Gmail") == "email"
    assert text.categorize("discord", "x") == "chat"
    assert text.categorize("libreoffice-writer", "essay") == "other"


def test_blocks_that_belong_together():
    for t in ("Scratch that, six thousand", "Um, no wait, Thursday", "And third, snacks", "Actually make it two"):
        assert text.depends_on_previous(t), t
    for t in ("So I ordered a new one", "Then I talked to Mike", "Nobody came"):
        assert not text.depends_on_previous(t), t


def test_join_keeps_lists_on_their_own_lines():
    assert text.join(["One.", "", "Two."]) == "One. Two."
    assert text.join(["Buy:\n1. Milk\n2. Eggs", "Then go home."]) == "Buy:\n1. Milk\n2. Eggs\n\nThen go home."


def test_segments_end_at_shorter_pauses_as_they_grow():
    from sotto.audio import Recorder
    needed = [Recorder.pause_needed(s) for s in (5, 13, 18, 40)]
    assert needed == sorted(needed, reverse=True) and needed[0] == float("inf")


def test_press_enter_only_counts_at_the_end():
    assert text.split_enter("See you there, press enter.") == ("See you there", True)
    assert text.split_enter("Sounds good. Press Enter") == ("Sounds good.", True)
    assert text.split_enter("press enter") == ("", True)
    assert text.split_enter("Press enter to continue the setup") == ("Press enter to continue the setup", False)


def test_edits_keep_what_surrounds_the_selection():
    assert text.tidy_edit("```python\nx = 1\n```", "    y = 2\n") == "    x = 1\n"
    assert text.tidy_edit('"Short version"', "A long version") == "Short version"
    assert text.tidy_edit("Hello there", "") == "Hello there"
    assert text.tidy_edit("```js\nx\n```", "```js\ny\n```") == "```js\nx\n```"


def test_long_texts_are_split_for_terminals_without_losing_anything():
    long = "One sentence with a few words in it. " * 60 + "\n1. First\n2. Second\n3. Third\n4. Fourth"
    parts = text.in_parts(long)
    assert "".join(parts) == long and len(parts) > 3
    assert all(len(p) <= 700 and p.count("\n") <= 2 for p in parts)
    assert text.in_parts("Short.") == ["Short."] and text.in_parts("") == []


def test_other_languages_keep_their_words():
    for said in ("Eu tenho um carro", "Wir treffen uns um acht, er kommt auch", "Nous nous voyons demain", "Je vous vous dis", "J'ai um rendez-vous \u00e0 midi"):
        assert text.quick_clean(said) == said
    assert text.quick_clean("um so I uh think the the plan works") == "So I think the plan works"


def test_long_transcripts_are_cleaned_in_parts():
    long = " ".join(f"This is sentence number {i} of a long talk." for i in range(120))
    parts = text.blocks(long)
    assert " ".join(parts) == long and len(parts) > 3 and all(len(p.split()) <= 260 for p in parts)
    assert " ".join(text.blocks("word " * 900)).split() == ["word"] * 900


def crossed(raw, clean):
    """The heard sentence with what was dropped in [brackets]."""
    spots = text.dropped(raw, clean)
    if spots is None:
        return None
    for start, end in reversed(spots):
        raw = f"{raw[:start]}[{raw[start:end]}]{raw[end:]}"
    return raw


@pytest.mark.parametrize("clean, heard", [
    ("Can you send me the report by Thursday, end of day?", "[um] can you [uh] send me the report by [Friday? No wait,] Thursday, end of day."),
    ("Can you send me the draft by Thursday?", "[um] can you [uh] send me the draft by [friday no wait] thursday"),
    ("So the meeting is at 2:30 in the small room.", "so the meeting is at two thirty in [the] the small room"),  # written differently isn't dropped
    ("So the meeting is at 3:00 in the small room.", "So the meeting is at [two thirty, no, scratch that,] three o'clock, in the small room."),
    ("Open /etc/hosts and add a line for the new server", "Open slash etc slash hosts, and, [um,] add a line for the new server."),
    ("Tell Mike that it's 15% off, so $42.", "tell [mark sorry i mean] mike that it's fifteen percent off so forty two dollars"),
    ("Okay, three things:\n1. Fix the login bug\n2. Update the docs\n3. Ship 2.1", "okay three things first fix the login bug second [um] update the docs and third ship two point one"),
    ("I'm running late, sorry.", "I am running late, sorry."),
    ("Hello Sam,\n\nthe plywood is here.", "hello sam comma new paragraph the plywood is here"),
    ("Sounds good.", "sounds good"),
    ("Ask Claude Code about it", "ask cloud code about it"),
])
def test_only_what_was_dropped_is_crossed_out(clean, heard):
    raw = heard.replace("[", "").replace("]", "")
    assert crossed(raw, clean) == heard


def test_nothing_is_crossed_out_when_little_is_left():
    assert crossed("can we um no wait forget all that just say yes", "Yes") is None
    assert crossed("", "") is None
