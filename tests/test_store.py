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


def test_it_learns_from_corrections_and_unlearns():
    s = Store(":memory:")
    s.add("ask cloud code", "Ask cloud code about Quen", "x", 1, 1, True, True)
    assert s.edit_history(s.history()[0]["id"], "Ask Claude Code about Qwen") == ["Claude Code", "Qwen"]
    assert s.history()[0]["text"] == "Ask Claude Code about Qwen"
    assert s.personal().fix("tell cloud code that quen is slow")[0] == "tell Claude Code that Qwen is slow"
    s.learn_correction("The Claude Code region", "The cloud code region")
    s.learn_correction("The Claude Code region", "The cloud code region")
    assert s.personal().fix("the cloud code region")[0] == "the cloud code region"


def test_words_used_often_are_learned_but_not_repeated_mistakes():
    s = Store(":memory:")
    s.add_word("Qwen")
    for _ in range(3):
        s.learn_use("Priyanka says Quen is slow today")
    got = {w["word"]: w["source"] for w in s.words()}
    assert got == {"Qwen": "you", "Priyanka": "used"}
    s.delete_word(next(w["id"] for w in s.words() if w["word"] == "Priyanka"))
    for _ in range(4):
        s.learn_use("Priyanka called")
    assert "Priyanka" not in {w["word"] for w in s.words()}, "deleted means deleted"


def test_a_dictionary_from_0_1_is_upgraded(tmp_path):
    import sqlite3
    c = sqlite3.connect(tmp_path / "s.db")
    c.execute("CREATE TABLE dictionary(id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE, sounds TEXT NOT NULL DEFAULT '')")
    c.execute("INSERT INTO dictionary(word,sounds) VALUES('Cloudflare','cloud flair')")
    c.commit()
    c.close()
    assert Store(tmp_path / "s.db").personal().fix("the cloud flair tunnel")[0] == "the Cloudflare tunnel"
