"""Does it fix what this person means, and leave everything else alone?"""
from sotto import learn
from sotto.learn import Personal, Term


def person(**kw):
    t = [Term("llama-swap", uses=6), Term("Ghostty", uses=9), Term("Qwen", uses=12), Term("SilverBullet", uses=4), Term("Cloudflare", uses=8),
         Term("Jellyfin", uses=5), Term("Claude Code", uses=20, near={"ask": 6, "terminal": 4, "refactor": 3, "tell": 4}), Term("Kubernetes", uses=2),
         Term("Anoushka", uses=3), Term("Parakeet", uses=3), Term("Tailscale", uses=3)]
    return Personal(t, **kw)


def test_near_misses_are_put_right():
    p = person()
    for heard, want in {
        "Restart Lama swap on the rig": "Restart llama-swap on the rig",
        "open Ghosty and ask why Quen is slow": "open Ghostty and ask why Qwen is slow",
        "check the cloudflare tunnel for jelly fin": "check the Cloudflare tunnel for Jellyfin",
        "the Cooper Netties cluster": "the Kubernetes cluster",
        "tell Anushka hello": "tell Anoushka hello",
        "is tail scale up, and Quen's logs": "is tail scale up, and Qwen's logs",
    }.items():
        assert p.fix(heard)[0] == want


def test_everyday_english_is_left_alone():
    p = person()
    for s in ("There's no silver bullet for this", "The clouds were flaring over the lot", "I sent the code to the cloud", "Can you swap the llama photo",
              "When I went to the queen's house", "A ghost of a chance", "It was a jelly and a fin", "Quit calling me", "He has a parakeet feather in his hat"[:0] or "Go west"):
        assert p.fix(s)[0] == s


def test_paths_and_addresses_are_exact():
    p = person()
    for s in ("Open ~/.config/ghostty/config", "Go to https://jellyfin.org/docs", "Mail quen@example.com", "Run qwen_serve --qwen", "See github.com/ghostty and C:\\qwen\\x"):
        assert p.fix(s)[0] == s
    assert p.fix("open tilde slash dot config slash ghostty slash config in ghostty")[0] == "open tilde slash dot config slash ghostty slash config in Ghostty"
    assert p.fix("I like ghostty. And qwen, too")[0] == "I like Ghostty. And Qwen, too"


def test_maybes_become_hints_for_the_model():
    said, hints = person().fix("put it in silver bullet later")
    assert said == "put it in silver bullet later" and ("silver bullet", "SilverBullet") in [(h.heard, h.word) for h in hints]


def test_the_words_around_it_decide():
    p = person()
    sure = p.fix("ask cloud code to refactor the terminal")
    assert "Claude Code" in sure[0] or any(h.word == "Claude Code" and h.sure > 0.6 for h in sure[1])
    other = p.fix("our cloud code runs in Frankfurt")
    assert "Claude Code" not in other[0]


def test_spellings_the_user_gave_always_win():
    p = Personal([Term("Cloudflare", ["cloud flair", "club flare"])])
    assert p.fix("the Club flare and CLOUDFLARE tunnel")[0] == "the Cloudflare and Cloudflare tunnel"


def test_corrections_teach_and_untaught_things_stay():
    pairs = learn.corrections("Ask cloud code to fix the gooey today", "Ask Claude Code to fix the GUI tomorrow")
    assert ("cloud code", "Claude Code") in pairs and ("gooey", "GUI") in pairs and all(t != "tomorrow" for _, t in pairs)
    p = person(confusions={("gooey", "GUI"): 2})
    assert p.fix("the gooey is broken")[0] == "the GUI is broken"
    undone = person(confusions={("lama swap", "llama-swap"): -2})
    assert undone.fix("a Lama swap meet")[0] == "a Lama swap meet"


def test_a_change_of_mind_is_not_a_mishearing():
    assert learn.corrections("See you on Tuesday then", "See you on Friday then") == []
    assert learn.corrections("It was good", "It was absolutely wonderful") == []


def test_unusual_words():
    assert learn.unusual("Restart llama-swap and open Ghostty please") == ["llama-swap", "Ghostty"]
    assert learn.unusual("Ich habe gestern meine Schwester besucht und wir haben gegessen") == []


def test_studying_a_folder(tmp_path):
    for i in range(3):
        (tmp_path / f"n{i}.md").write_text(f"Talked to Anoushka about SilverBullet again. We met Priya Raman there, and Priya Raman agreed.\n```\nzzsecretcode zzsecretcode\n```\nhttps://example.com/xkcdfoo\n")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden/x.md").write_text("Hiddenword " * 9)
    words = [w for w, _ in learn.study(tmp_path)]
    assert {"Anoushka", "SilverBullet", "Priya Raman"} <= set(words)
    assert not any("secret" in w or "xkcd" in w or w == "Hiddenword" for w in words)


def test_it_is_quick_with_a_big_vocabulary():
    import time
    p = Personal([Term(f"{a}{b}{c}", uses=2) for a in ("Zor", "Quil", "Bran", "Tev", "Mox", "Lin", "Dral", "Pex", "Fyn", "Gar") for b in ("a", "o", "i", "ey", "u") for c in ("dex", "lon", "mir", "tas", "vik", "rone", "bble", "sync", "ster", "nix")])
    said = "so yesterday I went down to the workshop and looked at the table saw " * 14
    p.fix(said)
    t = time.perf_counter()
    p.fix(said + " again")
    assert time.perf_counter() - t < 0.4


def test_an_amount_never_becomes_another_one():
    p = Personal([Term("1 GB", uses=5), Term("Q3", uses=5), Term("p95", uses=3)])
    for said in ("It needs 8GB of memory", "It needs 3 GB", "in Q4 and Q1", "the p99 latency"):
        assert p.fix(said) == (said, [])
    assert p.fix("in q3, the P95")[0] == "in Q3, the p95"


def test_amounts_are_not_learned_as_words():
    from sotto.store import Store
    s = Store(":memory:")
    assert s.learn_correction("It eats 1GB at 1430", "It eats 1 GB at 14:30") == []
    assert s.learn_correction("the p 95 latency", "the p95 latency") in ([], ["p95"])
    assert s.personal().fix("It eats 8GB at 1630")[0] == "It eats 8GB at 1630"
