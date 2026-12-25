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
    needed = [Recorder.pause_needed(s, soon=True) for s in (7, 9, 13, 18, 30, 50)]
    assert needed == sorted(needed, reverse=True) and needed[0] == float("inf") and needed[-1] == 0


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
                        ("Okay, open the file.", "Open the file."), ("Right, so the boiler is fixed.", "The boiler is fixed."), ("Right, okay, so we need chairs.", "We need chairs."),
                        ("Okay, so remember to call the vet.", "Remember to call the vet."), ("Right, so quarterly numbers for Q3.", "Quarterly numbers for Q3."), ("Right, so quarterly numbers for Q3. Revenue came in at two point three million euros and that is \u20ac200,000 more.", "Quarterly numbers for Q3. Revenue came in at two point three million euros and that is \u20ac200,000 more."), ("So good news about the interview.", "Good news about the interview.")):
        assert drop_opener(said) == typed
    for kept in ("Okay, I'll do it.", "So that's why it failed.", "So much for that.", "Okay, let's go.", "Well done!", "Oh no, not again.", "Okay.", "So far so good.", "Some people left.", "Sofia can do it.",
                 "Yeah, that works.", "So good to see you.", "Okay, so far so good.", "Okay, so?", "Right, so many people came.", "So quick, isn't it?", "So long, and thanks.", "Okay, so machen wir das.", "Okay, so geht das nicht.", "Ok, so ist es gut.", "Okay, so in etwa.", "Okay so was habe ich noch nie gesehen", "Also the door squeaks.", "Right.", "Right, that one."):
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
    assert invented("June seventeenth", "June 27th") == ["27"]
    for said, typed in (("the seventeenth party we went to", "The 17th party we went to"), ("it returns four twenty nine when it's too much", "It returns 429 when it's too much."), ("let's meet at three pm", "Let's meet at 3:00 PM."), ("the call is at three thirty", "The call is at 3:30."),
                        ("half past three is fine", "3:30 is fine."), ("let's meet at ten past four", "Let's meet at 4:10."), ("point five of a mile", "0.5 of a mile"), ("it's ten to six", "It's 5:50."), ("room two o four's projector", "Room 204's projector"), ("the budget was $58, so we're over", "The budget was $58,000, so we're over."), ("get a dozen eggs", "Get 12 eggs."), ("call five five five oh one four two", "Call 555-0142."), ("we have forty two of them", "We have 42 of them."),
                        ("first the bug second the docs third ship it", "1. The bug\n2. The docs\n3. Ship it"), ("in twenty twenty six", "In 2026."), ("the build is two point one", "The build is 2.1."), ("wir treffen uns um halb vier", "Wir treffen uns um 15:30.")):
        assert invented(said, typed) == [], (said, typed)


def test_what_people_say_while_they_think_goes():
    from sotto.text import drop_fillers
    for said, typed in (("Okay, so remember to call Dave.", "Remember to call Dave."), ("Right so physio notes, session four.", "Physio notes, session four."), ("So okay, I want a workflow.", "I want a workflow."),
                        ("Hey Tom, so I took the bike there.", "Hey Tom, I took the bike there."), ("Hi everyone, okay so the office is closed.", "Hi everyone, the office is closed."), ("So hi Fatima, I checked it.", "Hi Fatima, I checked it."),
                        ("Add a menu. Oh and use flexbox, not grid.", "Add a menu. Use flexbox, not grid."), ("Add a menu.\nOkay, so first item, revenue.", "Add a menu.\nFirst item, revenue."),
                        ("I've been waiting for like three months now.", "I've been waiting for three months now."), 
                         ("It's ridiculous but it's done, so yeah.", "It's ridiculous but it's done."), ("It wasn't that bad, so yeah, bring your helmet.", "It wasn't that bad, so bring your helmet."),
                        ("He did a massage and I mean I was in pain.", "He did a massage and I was in pain."), ("Cancel the paper, and oh right, book the van.", "Cancel the paper, and book the van.")):
        assert drop_fillers(said) == typed
        assert drop_fillers(typed) == typed
    for kept in ("It's down. So we can't deploy.", "It looks like 5 people came.", "Something like 90 degrees.", "Not 6, like the flyer says.", "Bring something warm, like a jacket.", "I like 3 of them.", "Do it like before.", "It tastes like maybe there's salt in it.",
                 "So much for that.", "So far, so good.", "Is that right? So be it.", "Tuesday, I mean Wednesday.", "I know what I mean.", "Okay, that works.", "Right, that one.", "Oh, that's nice.", "She said so, yeah.", "Would you like two or three?", "I'd like 2 tickets."):
        assert drop_fillers(kept) == kept
    assert drop_fillers("Okay, so the next one", start=False) == "Okay, so the next one", "in the middle of a long dictation it may answer what was before"


def test_file_names_said_out_loud():
    from sotto.text import spelled
    assert spelled("put it in guest underscore list dot csv") == "put it in guest_list.csv"
    assert spelled("rename main underscore old underscore file dot py to new.py") == "rename main_old_file.py to new.py"
    assert spelled("I want to underscore the point. The red dot goes here.") == "I want to underscore the point. The red dot goes here."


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


def test_a_second_answer_may_only_add_what_was_missing():
    from sotto.text import completes, corrects, lost
    first = "I'm returning the router and the cords."
    assert completes(first, "I'm returning the modem, the router and the cords.", ["modem"])
    for wrong in ("I'm returning the modem and the router.", "Okay, I'm returning the modem, the router and the cords.", first, "", "You said modem. Would you prefer it with the modem?",
                  "I am going to return the modem, the router and the cords."):
        assert not completes(first, wrong, ["modem"]), wrong
    assert corrects("It's 12,050 a month.", "It's 1,205 a month.") and not corrects("It's 12,050 a month.", "It's twelve oh five a month.") and not corrects("It's 12,050.", "Sorry, it's 1,205.")
    assert lost("add a verified underscore at column on march eighth", "Add a verified_at column on March 8th.") == [], "signs and figures aren't missing"


@pytest.mark.parametrize("said", [
    "You should call nine one one right now.", "The code is two two seven.", "They drew one one with Arsenal.", "The board voted five one one.", "I need five five gallon buckets.", "Q four twenty twenty four was good.", "We drove to Walla Walla.",
])
def test_numbers_and_names_said_twice_are_not_stutters(said):
    assert text.quick_clean(said) == said


@pytest.mark.parametrize("said", [
    "Don't do that again, and I mean it.", "But I mean no harm to you.", "I'm serious because I mean business.", "He's rude but I mean well.", "Well, so far so good.", "Okay so far it's working.", "Yeah, so am I.", "He was tired. Yeah so was I.",
    "Well, so be it.", "Okay so much for that plan.", "So okay is not good enough for me.", "I think so yeah.", "I hope so yeah.", "He said so yeah.", "He is like one of the family.", "Pick a number, like 5, and write it down.", "He asked what it is like under water.",
    "So do I.", "So did I", "So can you.", "So does my brother.", "It's like two different worlds.", "I want to like three posts a day.", "She was like a mother to us.", "It is like that.", "He's just like you.",
    "So did Tom.", "So do most people.", "So did everyone else.", "So could anyone with a computer.", "So what? I don't care.", "Hey, so far so good on my end.", "What will the world be like thirty years from now?", "The three years went by like three days.",
    "A dollar a day is like thirty dollars a month.", "And I mean you no harm.", "Okay so and so called again.", "And I mean it as a compliment.",
])
def test_talk_that_means_something_stays(said):
    assert text.drop_fillers(said) == said


@pytest.mark.parametrize("said", [
    "Use underscore instead of a hyphen.", "Replace the underscore with a dash.", "Add an underscore at the end of the name.", "Save it as a dot csv file.", "We are moving to dot net eight.",
    "Rename all dot js files to dot ts.", "Put a dot in the middle.", "The dot com bubble burst.",
    "I like underscore names better", "The word underscore has ten letters.", "Edit dot js files only.",
])
def test_talking_about_signs_is_not_a_file_name(said):
    assert text.spelled(said) == said


def test_file_names_with_a_dot_in_front():
    for said, typed in (("Never commit dot env to git.", "Never commit .env to git."), ("Check your dot env file.", "Check your .env file."), ("add a verified underscore at column", "add a verified_at column"), ("call the function read underscore selection", "call the function read_selection")):
        assert text.spelled(said) == typed


def test_ums_take_their_dots_with_them():
    assert text.quick_clean("Um... can we join you?") == "Can we join you?" and text.quick_clean("Uh..., where is it?") == "Where is it?" and text.quick_clean("Hmm?") == ""


def test_websites_that_are_chats():
    for title, kind in (("(2) Messaging | LinkedIn", "work"), ("Priya Raghunathan - Google Chat", "work"), ("Instagram • Messages", "chat"), ("LinkedIn invitations - Inbox - Gmail", "email"), ("Holiday pictures", "other")):
        assert text.categorize("firefox", title + " — Mozilla Firefox") == kind
