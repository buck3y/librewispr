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


def test_openers_go_and_words_that_mean_something_stay():
    from sotto.text import drop_opener
    for said, typed in (("Okay, so can you send it?", "Can you send it?"), ("So I was thinking we wait.", "I was thinking we wait."), ("okay so we need chairs", "we need chairs"),
                        ("Alright, so the invoice is late.", "The invoice is late."), ("Okay, can you look at this?", "Can you look at this?"), ("Well, so what if we stop?", "What if we stop?"),
                        ("Okay, open the file.", "Open the file."), ("Right, so the boiler is fixed.", "The boiler is fixed."), ("Right, okay, so we need chairs.", "We need chairs.")):
        assert drop_opener(said) == typed
    for kept in ("Okay, I'll do it.", "So that's why it failed.", "So much for that.", "Okay, let's go.", "Well done!", "Oh no, not again.", "Okay.", "So far so good.", "Some people left.", "Sofia can do it.",
                 "Yeah, that works.", "So long, and thanks.", "Also the door squeaks.", "Right.", "Right, that one."):
        assert drop_opener(kept) == kept


def test_a_word_that_disappears_is_noticed():
    from sotto.text import lost
    assert lost("Hi, I'm returning the modem, the router and the power cords.", "Hi, I'm returning the router and the power cords.") == ["modem"]
    assert lost("um so can you like send me the the draft you know by friday", "Can you send me the draft by Friday?") == []
    assert lost("let's meet tuesday no wait wednesday at the bakery", "Let's meet Wednesday at the bakery.") == [], "taken back"
    assert lost("get milk and eggs oh wait we have eggs take that off and call the plumber about the boiler in the basement tomorrow morning first",
                "Get milk and call the plumber tomorrow morning first.") == ["boiler", "basement"], "far from the correction, so really lost"
    assert lost("we deployed the web socket server", "We deployed the WebSocket server.") == [] and lost("she sings and sang", "She sings and sang.") == []
    assert lost("it costs forty two dollars", "It costs $42.") == []


def test_numbers_that_nobody_said_are_noticed():
    from sotto.text import invented
    assert invented("it's twelve oh five a month on birch street", "It's 12,050 a month on Birch Street.") == ["12,050"]
    assert invented("it's 1,200 a month", "It's 12,000 a month.") == ["12,000"]
    assert invented("the router is at 192.168.0.1", "The router is at 1.168.0.1.") == ["1.168.0.1"]
    for said, typed in (("it returns four twenty nine when it's too much", "It returns 429 when it's too much."), ("let's meet at three pm", "Let's meet at 3:00 PM."), ("the call is at three thirty", "The call is at 3:30."),
                        ("half past three is fine", "3:30 is fine."), ("get a dozen eggs", "Get 12 eggs."), ("call five five five oh one four two", "Call 555-0142."), ("we have forty two of them", "We have 42 of them."),
                        ("first the bug second the docs third ship it", "1. The bug\n2. The docs\n3. Ship it"), ("in twenty twenty six", "In 2026."), ("the build is two point one", "The build is 2.1."), ("wir treffen uns um halb vier", "Wir treffen uns um 15:30.")):
        assert invented(said, typed) == [], (said, typed)
