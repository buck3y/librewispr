from sotto.store import Store


def test_history_search_stats_and_delete():
    s = Store(":memory:")
    s.add("um hi there", "Hi there", "Ghostty", 60, 700, True, keep=True)
    s.add("x", "100% done", "Slack", 60, 700, True, keep=True)
    s.add("private", "not kept", "Slack", 60, 700, True, keep=False)
    assert [h["text"] for h in s.history()] == ["100% done", "Hi there"]
    assert [h["text"] for h in s.history("0%")] == ["100% done"]
    assert s.history()[0]["first"] and not s.history()[1]["first"]
    assert s.stats() == {"words": 6, "wpm": 2, "streak": 1}
    s.delete_history()
    assert s.history() == [] and s.stats()["words"] == 6


def test_dictionary_and_snippet_upsert():
    s = Store(":memory:")
    s.add_word("Qwen", "")
    s.add_word("Qwen", "quen")
    s.add_word("  ")
    assert [(w["word"], w["sounds"]) for w in s.words()] == [("Qwen", "quen")]
    s.add_snippet("sig", "Best,\nMe")
    assert s.snippets()[0]["text"] == "Best,\nMe"
