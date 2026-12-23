from sotto import text


def test_quick_clean_drops_fillers_and_stutters():
    assert text.quick_clean("Um so I uh I think the the plan, um, works") == "So I think the plan, works"
    assert text.quick_clean("I know that that is very very good") == "I know that that is very very good"


def test_fillers_inside_words_survive():
    assert text.quick_clean("Summer umbrellas hum") == "Summer umbrellas hum"


def test_dictionary_replaces_sounds_like_and_fixes_case():
    d = [{"word": "Cloudflare", "sounds": "cloud flare, cloud flair"}, {"word": "llama-swap", "sounds": "llama swap"}]
    assert text.apply_dictionary("the cloud flair and CLOUDFLARE and Llama Swap", d) == "the Cloudflare and Cloudflare and llama-swap"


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
