import importlib.util
import sys
import threading
from pathlib import Path

import pytest

from sotto import text
from sotto.client import Client
from sotto.config import DEFAULTS, Config
from sotto.learn import Personal

EVALS = Path(__file__).resolve().parents[1] / "evals"
sys.path.append(str(EVALS))  # sentences.py takes something from people.py
spec = importlib.util.spec_from_file_location("sentences", EVALS / "sentences.py")
sentences = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sentences)
# "I want to test order totals dot py" says something else, so this one is left to the model.
TOO_HARD = ("Add a case to test order totals dot py.",)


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


def test_languages_without_spaces_are_measured_and_divided_too():
    said = "明日の会議は三時に変更になりました。資料を準備して、全員にメールで送ってください。場所は二階の会議室です。"
    assert 20 < text.length(said) < 40 and text.length("We meet at three, don't we?") == 6
    assert text.needs_llm(said, "formal") and not text.needs_llm("はい。", "formal")
    parts = text.in_parts(said * 30)
    assert "".join(parts) == said * 30 and len(parts) == 3 and all(len(p) <= 700 and p[-1] in "。、" for p in parts)
    parts = text.blocks(said * 30)
    assert "".join(parts) == said * 30 and len(parts) > 2 and all(text.length(p) <= 260 and p[-1] == "。" for p in parts)
    assert "".join(text.blocks("会" * 1500)) == "会" * 1500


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


@pytest.fixture(scope="module")
def alone(tmp_path_factory):
    """Without a model."""
    client = Client(Config(tmp_path_factory.mktemp("alone") / "c.json"))
    client.config.data["cleanup"] = False
    return client


@pytest.mark.parametrize("kind, heard, typed", [r for r in sentences.rows() if r[1] not in TOO_HARD])
def test_the_sentences_come_out_right_without_a_model(alone, kind, heard, typed):
    assert alone.clean(heard, kind, DEFAULTS["styles"][kind], Personal()) == (typed, False)
    assert alone.clean(typed, kind, DEFAULTS["styles"][kind], Personal())[0] == typed, "nothing changes the second time"


def test_an_address_is_written_whole_or_left_whole():
    for said, typed in (("Write me at a dot b dot smith at mail dot example dot co dot uk please.", "Write me at a.b.smith@mail.example.co.uk please."), ("Email support at example dot com if it breaks.", "Email support@example.com if it breaks."),
                        ("cc jane dot doe at example dot com and tom underscore b at example dot com.", "cc jane.doe@example.com and tom_b@example.com."), ("My email is sam at example dot com.", "My email is sam@example.com."),
                        ("It's on www.example.com slash docs.", "It's on www.example.com/docs."), ("Copy tilde slash notes dot txt to slash etc slash hosts dot txt.", "Copy ~/notes.txt to /etc/hosts.txt."),
                        ("Put it in dot env dot local.", "Put it in .env.local."), ("Why does user card dot tsx crash?", "Why does UserCard.tsx crash?"), ("What does auth middleware dot ts do?", "What does authMiddleware.ts do?"), ("Call it from api client dot ts.", "Call it from apiClient.ts.")):
        assert text.spelled(said) == typed and text.spelled(typed) == typed
    for said in ("Send it to jane dot doe at the office dot com.", "Go to example dot com slash about us.", "Go to example dot com slash blog slash twenty twenty six.", "Import it from src slash ui kit slash button dot tsx."):
        assert text.spelled(said) == said, "half of it would be worse than none"


@pytest.mark.parametrize("said", [
    "I met Sam at booking.com and he was nice.", "Contact support at example.com if it breaks.", "Send the invite to everyone at example.com.", "The email is from Sam at example.com.", "It went from version 2.1 at example.com to 3.0.",
    "The login is slow at example.com.", "My email is broken at example.com.", "The email was sent at example.com.", "Look at main.py at example.com.", "I read about the co dash founder at example.com.", "The red dot me and Tom saw was a laser.",
    "I want to test order totals.py.", "Look for the missing user list.tsx.", "The failing login test.py needs work.", "Add error handling to form.tsx.", "Either and slash or.", "Save it as march report.pdf.", "Our payment Node.js server is down.", "Look at the latest header.tsx.", "He said dot dot dot and left.",
])
def test_what_only_looks_like_an_address_or_a_name_stays(said):
    assert text.spelled(said) == said


def test_you_know_and_like_between_commas():
    for said, typed in (("The garden, you know, is wild.", "The garden is wild."), ("The man, you know, the one with the hat, called.", "The man, the one with the hat, called."), ("We went, you know, to the beach.", "We went to the beach."),
                        ("Well, you know, it's fine.", "Well, it's fine."), ("We could, like, go home.", "We could go home."), ("He's, like, five foot two.", "He's five foot two."), ("They told me, like, five times.", "They told me five times."),
                        ("And, like, nobody came.", "And nobody came.")):
        assert text.drop_fillers(said) == typed and text.drop_fillers(typed) == typed
    for kept in ("The people you like, you know, and the rest you meet.", "It was, you know, it was great.", "If you have kids, you know, what I mean.", "Everything you want, like, a boat and a car.", "Fruits, like, apples and pears.",
                 "Pick a number, like, five, and write it down.", "And, like, I said, it's fine.", "They, like, everyone else, want more.", "I told them, like, you said.", "She was, like, stop it."):
        assert text.drop_fillers(kept) == kept


def test_signs_that_are_said():
    assert text.quick_clean("jane.doe@example.com is the one") == "jane.doe@example.com is the one"
    for said, typed in (("dear ms Novak comma new paragraph the parts have arrived full stop we will send them full stop new paragraph best regards comma new line Ruth", "Dear ms Novak,\n\nThe parts have arrived. We will send them.\n\nBest regards,\nRuth"),
                        ("is it raining question mark new line I hope not", "Is it raining?\nI hope not"), ("are you coming question mark let me know", "Are you coming? Let me know"), ("Send it to Sam comma please.", "Send it to Sam, please."),
                        ("Hello, comma, this is, new line, a test.", "Hello, this is\nA test.")):
        assert text.quick_clean(said) == typed and text.quick_clean(typed) == typed
    for kept in ("Add a new line after each comma and a period at the end.", "Next line please.", "New line.", "During this period we rest.", "He has colon cancer.", "Use new line characters.", "What's the question mark for?", "She said comma and left.",
                 "We launched it in e.g. Spain and it works.", "There's a big question mark over it.", "Every new line starts with a dash."):
        assert text.quick_clean(kept) == kept


def test_a_greeting_and_a_sign_off_get_their_own_lines():
    for said, typed in (("Hi Tom, Sarah and I went to the shop.", "Hi Tom,\n\nSarah and I went to the shop."), ("Dear Sir or Madam, I am writing about the flat. Yours sincerely, Ruth Keller", "Dear Sir or Madam,\n\nI am writing about the flat.\n\nYours sincerely,\nRuth Keller"),
                        ("Good evening, I would like to book a table.", "Good evening,\n\nI would like to book a table."), ("Dear parents, the school tour is on Friday.", "Dear parents,\n\nThe school tour is on Friday."), ("It went well. Best regards.", "It went well.\n\nBest regards"), ("Hi Tom,\nThe paint is here.", "Hi Tom,\nThe paint is here.")):
        assert text.letter(said) == typed and text.letter(typed) == typed
    for kept in ("Hi Tom, sounds good.", "Hey, that's great, thanks for sending it.", "Give her my best regards.", "We stayed at a hotel by the sea. Best Western", "Dear Santa Claus is a film.", "Thanks, Monday works for me.", "Dear me, what a day that was.", "Dear customers are hard to find."):
        assert text.letter(kept) == kept


TALK = " ".join(["The kitchen is nearly done and the tiles arrive this week."] * 7)  # 77 words


def test_a_long_pause_begins_a_paragraph_in_emails_and_documents():
    assert text.join([TALK, "The garden comes next."], [0, 2.4], "other") == TALK + "\n\nThe garden comes next."
    assert text.join([TALK, "", "The garden comes next."], [0, 2.4, 0.3], "email") == TALK + "\n\nThe garden comes next.", "a noise in between"
    assert text.join([TALK, "The garden comes next.", TALK], [0, 2.4, 2.4], "other").count("\n\n") == 1, "not after a few words"
    assert text.join([TALK, TALK, "The garden comes next."], [0, 0.5, 1.2], "other") == f"{TALK} {TALK}\n\nThe garden comes next.", "the longer it gets, the shorter the pause"
    for parts, pauses, kind in (([TALK, "The garden comes next."], [0, 1.2], "other"), ([TALK, "The garden comes next."], [0, 2.4], "chat"), ([TALK, "The garden comes next."], [0, 2.4], "prompts"), ([TALK, "The garden comes next."], (), "other"),
                                ([TALK, "And the garden comes next."], [0, 2.4], "other"), ([TALK.rstrip("."), "The garden comes next."], [0, 2.4], "other"), ([TALK, "the garden comes next."], [0, 2.4], "other")):
        assert "\n" not in text.join(parts, pauses, kind), (pauses, kind)


def test_the_recorder_knows_how_long_it_was_quiet():
    import numpy as np

    from sotto import audio
    rng, pauses = np.random.default_rng(1), []

    class Tape:
        pcm = b"".join(rng.normal(0, loud, int(audio.RATE * s)).astype("<i2").tobytes() for loud, s in ((8, 0.4), (2000, 13), (8, 1), (900, 0.04), (8, 2.2), (2000, 14), (8, 0.7), (2000, 1)))
        at = 0

        def read(self):
            self.at += audio.CHUNK
            return self.pcm[self.at - audio.CHUNK:self.at]

        def stop(self):
            pass
        close = stop
    r = audio.Recorder(Tape(), lambda pcm: pauses.append(r.pause), lambda b: None, lambda why: None)
    r._run()
    assert len(pauses) == 2 and abs(pauses[1] - 2.2) < 0.1 and abs(r.pause - 0.7) < 0.1, "a click in between isn't the next word"


@pytest.mark.parametrize("window, breaks", [("libreoffice-writer", 1), ("thunderbird", 1), ("discord", 0), ("com.mitchellh.ghostty", 0)])
def test_a_dictation_arrives_in_paragraphs(tmp_path, window, breaks):
    from sotto import engine
    client = Client(Config(tmp_path / "c.json"))
    client.config.data.update(cleanup=False, project_names=False)
    heard = [TALK, "It smells of paint.", "The garden comes next, once it stops raining."]
    client.check, client.transcribe, client.hurry = lambda warm=False: {}, lambda pcm, talk="", over=None: heard[pcm[0]], lambda: None
    got, ready = [], threading.Event()
    s = engine.Session(client, {"class": window, "title": ""}, Personal(), [], lambda session, result: (got.append(result), ready.set()))
    s.start()
    s.feed(b"\0\0", pause=0.2)
    s.feed(b"\1\0", pause=0.4)
    s.finish(b"\2\0", 0.0, pause=3.0)
    assert ready.wait(5) and got[0]["text"].count("\n\n") == breaks and got[0]["plain"] == got[0]["text"]
    assert " ".join(got[0]["text"].split()) == " ".join(heard), "and not a word is lost"


def test_a_part_of_a_number_is_not_the_number():
    said = "the plan is nineteen ninety nine a month"
    assert text.invented(said, "The plan is $199 a month.") == ["199"] and text.as_said(said, "The plan is $199 a month.", ["199"]) == "The plan is nineteen ninety nine a month."
    assert text.invented("they're eleven ninety five each", "They're 11:95 each.") == ["11:95"], "no time either"
    assert text.as_said("we have $15,000 left", "We have $1,500 left.", ["1,500"]) == "We have $15,000 left."
    for heard, typed in (("call five five five oh one four two", "Call 555-0142"), ("we have 15,000 rows", "We have 15k rows"), ("it's 1,999 a month", "It's $1,999 a month."), ("the code is 4567890", "The code is 456 7890")):
        assert text.invented(heard, typed) == [], typed


def test_ums_take_their_dots_with_them():
    assert text.quick_clean("Um... can we join you?") == "Can we join you?" and text.quick_clean("Uh..., where is it?") == "Where is it?" and text.quick_clean("Hmm?") == ""


def test_websites_that_are_chats():
    for title, kind in (("(2) Messaging | LinkedIn", "work"), ("Priya Raghunathan - Google Chat", "work"), ("Instagram • Messages", "chat"), ("LinkedIn invitations - Inbox - Gmail", "email"), ("Holiday pictures", "other")):
        assert text.categorize("firefox", title + " — Mozilla Firefox") == kind


@pytest.mark.parametrize("said", ["Let's go ahead and do that.", "Fix the login bug on the settings page.", "That looks really good to me.", "Yes."])
def test_what_is_right_already_needs_no_model(said):
    assert not text.needs_llm(said, "casual")


@pytest.mark.parametrize("said", ["The page, um, loads too slowly on it.", "Make it green, no wait, blue.", "I I think so.", "Send it to anna at example dot com.", "Make it blue. then make it green.",
                                  "Scratch that and start again."])
def test_what_needs_work_gets_it(said):
    assert text.needs_llm(said, "casual")


def test_a_text_is_divided_only_after_a_finished_sentence():
    one, two, three = "I want the page to load right away on every phone we have.", "Then we look at the menu again.", "It feels crowded to me."
    assert text.in_groups(f"{one} {two} {three}") == [one, f"{two} {three}"]
    for whole in ("We create like a full. Movie night kind of page.",  # too short to be worth it
                  "Move it to the left side of the page and make it bigger please. No wait, to the right side.",  # the second belongs to the first
                  "First fix the login bug because it blocks everybody else today. Second update the read me.",  # a list
                  "Hi Anna, thank you for the pictures that you sent me last week. They are wonderful, and everybody here likes them. See you soon.",  # a letter
                  "I think that before we go on with all of this we should really go and ask Dr. Miller about the results of the test"):
        assert text.in_groups(whole) == [whole]


def test_the_groups_of_a_growing_text_stay_the_same():
    """What was cleaned up while somebody talked must not be out of date with the next sentence. After ten seconds, all of it was done once more at the end."""
    said = ("The login page is much too slow on my phone, and nobody knows why. I looked at it with Anna yesterday. She thinks that it loads all of the pictures twice before it shows any. "
            "That would explain the long wait. Can you find out whether that's true and tell me what it would take to change it? I'd like to have it done by Friday. Then we can show it to everybody.").split()
    seen = []
    for n in range(8, len(said) + 1):
        groups = text.in_groups(" ".join(said[:n]))
        assert " ".join(groups) == " ".join(said[:n])
        done = groups[:-1]
        assert done[:len(seen)] == seen or len(done) == len(seen) - 1, "one more at most is open again, for as long as hardly anything follows"
        seen = done if len(done) > len(seen) else seen
    assert len(seen) == 3 and all(len(g.split()) >= 12 for g in seen)


@pytest.mark.parametrize("said, typed, wanted", [
    ("Update my Linux with LibreOrchester constantly.", "Update my Linux with LibreOffice constantly.", "Update my Linux with LibreOrchester constantly."),
    ("The kids are at the harbour today.", "The children are at the harbour today.", "The kids are at the harbour today."),
    ("Milvis is what we use.", "Milvus is what we use.", "Milvus is what we use."),  # sounds alike: a mishearing put right
    ("It's a propriety format in that direct.", "It's a proprietary format in that directory.", "It's a proprietary format in that directory."),
    ("Move it Friday, no wait, Monday.", "Move it Monday.", "Move it Monday."),
    ("Um, so we goes there, and it works.", "So we go there, and it works.", "So we go there, and it works.")])
def test_a_word_nobody_said_doesnt_take_the_place_of_one(said, typed, wanted):
    assert text.own_words(said, typed) == wanted


def test_the_persons_own_words_may():
    assert text.own_words("Ask Kiara about it.", "Ask Xochitl about it.", ["Xochitl"]) == "Ask Xochitl about it."


@pytest.mark.parametrize("said", ["What the fuck is going on with this thing?", "Yo, what's up, biatch? Let's get this shit done.", "That's a damn good idea, let's fucking do it.", "Fuck.", "Son of a bitch, it works now."])
def test_swearing_is_written_as_it_was_said(said):
    bare = said.rstrip(".")
    assert text.quick_clean(said).rstrip(".") == bare and text.tidy(said, "casual").rstrip(".") == bare and text.drop_fillers(said).rstrip(".") == bare


def test_a_model_that_softens_it_is_corrected():
    assert text.own_words("This is fucking broken, and that bitch of a bug is back.", "This is really broken, and that beast of a bug is back.").count("bitch") == 1
    assert text.lost("What the fuck is going on?", "What is going on?") == ["fuck"]


@pytest.mark.parametrize("said", ["I moved the index to its own migration so the deploy doesn't lock the table.", "Can you look at the login page? The button is too small, and nobody finds it.",
                                  "Tell her that the package arrives on Monday, and that she doesn't have to be there for it.", "It took 300 ms before, and now it's instant.", "What the fuck is going on with this build, and who broke it?",
                                  "We have three of them left, and nobody has asked for a new one in two weeks.", "In the first year, nobody knew what they were doing."])
def test_whole_sentences_that_are_right_need_no_model(said):
    for style in ("casual", "formal"):
        assert not text.needs_llm(said, style)
        assert text.tidy(text.quick_clean(said), style).rstrip(".") == said.rstrip(".")
    assert text.needs_llm(said, "formal", "email"), "a greeting and a closing need lines of their own"
    assert text.needs_llm(said, "formal", small=False), "a large model also puts words right that were misheard"
    assert text.needs_llm(said, "very_casual")


@pytest.mark.parametrize("said, typed", [("Um, I looked at the page yesterday, and it's too slow.", "I looked at the page yesterday, and it's too slow."), ("So the page is, uh, much too slow on my phone.", "So the page is much too slow on my phone."),
                                         ("I went to the, um, the shop, and it was closed.", "I went to the shop, and it was closed."), ("I went home, um, because the, uh, shop was closed.", "I went home, because the shop was closed."), ("Can you, um, have a look at the menu? It's, uh, not where it was.", "Can you have a look at the menu? It's not where it was.")])
def test_ums_go_without_a_model(said, typed):
    assert not text.needs_llm(said, "casual") and text.quick_clean(said) == typed


@pytest.mark.parametrize("said", ["Let's meet on Tuesday, no, Wednesday would be better for all of us.", "I was, um, I was there when it happened to her.", "And I've, uh, I've never seen that before in my life.", "It has fifteen thirty six rows, and that's too many.", "The un- unimportant ones will not write to you again.",
                                  "Give him the G T N spray and call me when it's done.", "We need three things for this. First, a new door for the shop.", "That's, like, the best thing that I've seen all year.",
                                  "Send it to her at the the office before you go home.", "This is a long sentence that nobody has finished yet because", "Write the title, new line, and then the name of the author.",
                                  "We signed it on the fourteenth of February in the old town hall.", "I'd say wait until the build is through before you merge it."])
def test_whatever_a_model_could_put_right_goes_to_it(said):
    assert text.needs_llm(said, "casual")


@pytest.mark.parametrize("said", ["Er kommt um acht.", "Meeting um neun.", "Start um vier.", "Ist er da?", "Das war er.", "Er ist in Berlin.", "Hat er was in der Hand?", "Will er was?", "Kommt er, dann gut.", "Er kommt.", "Foi um erro.", "Tem um carro.", "Det er bra."])
def test_er_and_um_are_words_elsewhere(said):
    assert text.quick_clean(said) == said


@pytest.mark.parametrize("said, typed", [
    ("Um, okay.", "Okay."), ("Uh yes.", "Yes."), ("Um. Yes.", "Yes."), ("Yes, um, sure.", "Yes, sure."), ("um", ""), ("Uhm yes", "Yes"), ("We met um at the café.", "We met at the café."), ("Um, it costs €35, uh, per month.", "It costs €35, per month."),
    ("I want to to go to to the shop.", "I want to go to the shop."), ("But I I think so.", "But I think so."), ("The plan works um .", "The plan works."), ("I'm going to to do it.", "I'm going to do it."), ("Is it , you know , really ?!", "Is it, you know, really?!")])
def test_and_in_english_they_go(said, typed):
    assert text.quick_clean(said) == typed and text.quick_clean(typed) == typed


@pytest.mark.parametrize("said", [
    "Who do I talk to to get a refund?", "Which address should it be sent to to arrive in time?", "Take vitamin A a few times a week.", "Option A a second time.", "I read about World War I I think.", "We trained an HMM on the data.",
    "HM Revenue wrote to me again.", "Our ERM policy is new.", "He studies at UM and works.", "iPhone 15 is out.", "eBay is down again.", "Run sh ./configure and then make.", "Type cd .. and then ls.", "Check that x != y first.", "Run git add .",
    "Nike's new line looks great.", "The subway's next line opens in June."])
def test_right_words_and_signs_stay_without_a_model(said):
    assert text.quick_clean(said) == said


def test_a_sentence_never_begins_with_a_changed_iphone():
    assert text.drop_opener("Okay, so iPhone sales are up in the US.") == "iPhone sales are up in the US."
    assert text.drop_fillers("It's fine. Okay, so iPhone sales are up in the US.") == "It's fine. iPhone sales are up in the US."
    assert text.marked("open it new line iPhone 15 is out") == "open it\niPhone 15 is out"


def test_a_dot_that_is_part_of_a_command_or_a_time_stays():
    for said in ("Run git add .", "docker build -t web .", "We meet at 5 p.m.", "Wait...", "cd .."):
        assert text.tidy(said, "casual") == said
    for said in ("Sounds good.", "It's 5%.", 'He said "hi".', "It costs 5€.", "Look in docs/."):
        assert text.tidy(said, "casual") == said[:-1]


def test_a_block_of_nothing_but_hmm_leaves_no_dot():
    from sotto.engine import stop_left_out
    assert not stop_left_out("Hmm.", "") and stop_left_out("It works.", "It works")


def test_what_a_snippet_put_in_is_not_looked_through_again():
    s = [{"trigger": "alex", "text": "Alexander Miller"}, {"trigger": "my email", "text": "alex@example.com"}, {"trigger": "my address", "text": "Alex Miller, 12 Main Street"}]
    assert text.expand_snippets("Send it to my email please, Alex.", s) == "Send it to alex@example.com please, Alexander Miller."
    assert text.expand_snippets("Ship it to my address today.", s) == "Ship it to Alex Miller, 12 Main Street today." and text.expand_snippets("My email.", s) == "alex@example.com" and text.expand_snippets("Hi", []) == "Hi"


def test_a_greeting_without_a_comma_ends_before_the_sentence():
    for said, typed in (("Hi Tom I hope you're well.", "Hi Tom,\n\nI hope you're well."), ("Hi Anna I'm sorry about the delay.", "Hi Anna,\n\nI'm sorry about the delay."), ("Hi Tom Can we meet on Monday?", "Hi Tom,\n\nCan we meet on Monday?"),
                        ("Hello Mr. Novak I would like to book a table.", "Hello Mr. Novak,\n\nI would like to book a table."), ("Dear Anna Hope, I have it here with me.", "Dear Anna Hope,\n\nI have it here with me."),
                        ("It went well. Kind regards, Anna Hope.", "It went well.\n\nKind regards,\nAnna Hope")):
        assert text.letter(said) == typed and text.letter(typed) == typed


def test_what_is_worth_waiting_for():
    for said in ("Let's meet on Tuesday, no, Wednesday.", "Make it green, wait, blue.", "I was, um, I was there.", "Write the title new line and the name.", "First, the door. Second, the window.", "Das ist ein ganz normaler Satz, den jemand gesagt hat."):
        assert text.needs_sense(said), said
    for said in ("The page, um, loads too slowly on it.", "We need fifteen thirty six of them.", "this begins small and doesn't end"):
        assert not text.needs_sense(said), said
