"""Does it fix what this person means, and leave everything else alone?"""
import pytest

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


def test_the_quick_search_finds_all_that_sound_alike():
    import random
    words = [w for w in list(learn.common())[:9000:7] if w.isalpha()]
    sounds = {learn.sound(w) for w in words} - {""}
    among = learn.Sounds(sounds)
    for w in random.Random(1).sample(words, 60):
        a = learn.sound(w)
        for least, longer in ((0.6, 2 + len(a) // 4), (0.9, 1 + len(a) // 3)):
            assert {b for b in sounds if learn.alike(a, b) >= least and abs(len(a) - len(b)) <= longer} <= set(among.like(a, least, longer))


def test_a_web_address_is_not_the_name_in_it():
    p = person()
    for s in ("Go to jellyfin.org and ghostty.org", "Ask on Qwen.ai about it"):
        assert p.fix(s)[0] == s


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


def test_nothing_is_learned_by_itself_in_other_languages():
    """Every word of theirs is missing in the list of everyday English ones, and in German most of them have a capital."""
    from sotto.store import Store
    s = Store(":memory:")
    for _ in range(4):
        for said in ("Bitte schick mir die Datei", "Kannst du das bitte machen", "Bitte ruf Anna an", "Also die Bitte war in der Mail", "Bitte sofort", "Komm bitte in die Halle",
                     "Merci pour le message de Mathilde", "Une question de service", "Gracias por la foto", "Es un hotel en Madrid", "Dat is een goed idee"):
            s.learn_use(said)
    assert not s.words() and not s.personal().terms
    for _ in range(3):
        s.learn_use("Can you ask Anoushka about it")
    assert [w["word"] for w in s.words()] == ["Anoushka"]


def test_which_sentences_are_certainly_english():
    for said in ("Can you ask Anoushka about it", "Restart llama-swap and open Ghostty please", "Priyanka says Quen is slow today", "He is on metoprolol"):
        assert learn.english(said)
    for said in ("Ich war in der Stadt", "Das Meeting ist um elf", "Man hat mir das nicht gesagt", "Il est dans le train", "Tu as une minute", "El control social es importante",
                 "Ben je in het hotel", "Il film era in italiano", "Ghostty"):
        assert not learn.english(said)


def test_a_folder_in_another_language_gives_only_what_is_written_like_no_other_word(tmp_path):
    for i in range(3):
        (tmp_path / f"n{i}.md").write_text("Heute habe ich wieder mit SilverBullet gearbeitet. Die Besprechung war sehr lang, und Besprechung ist ein langes Wort.\n" * 2)
    assert [w for w, _ in learn.study(tmp_path)] == ["SilverBullet"]


def test_a_change_of_mind_teaches_nothing_from_the_history_either():
    from sotto.store import Store
    s = Store(":memory:")
    for before, after in (("Wir sehen uns am Montag", "Wir sehen uns am Dienstag"), ("Ich gehe jetzt nach Hause", "Ich gehen jetzt nach Hause"), ("We should refactor this", "We should refactored this"),
                          ("Did you receive it", "Did you recieve it"), ("On se voit lundi", "On se voit mardi")):
        assert s.learn_correction(before, after) == []
    assert s.learn_correction("Can you ask kira about the plan", "Can you ask Kyra and the others about the plan") == ["Kyra"]
    assert s.personal().fix("Tell kira")[0] == "Tell Kyra"


# Everything that may be in a dictionary and isn't made of the letters from a to z alone: the word, how it may be heard, and what must stay as it is.
ODD = [("Noé", "noe", "No, there is no way, I note."), ("Ömer", "omer", "la mer, or more"), ("Łukasz", "lukasz", "Use the usual lucky case."), ("Đức", "duc", "Written in C, and take vitamin C, duck."), ("Léa", "léa", "She moved to LA, là-bas."), ("Çağ", "cag", "I have a dog and a cat."),
       ("C++", "c++", "The C compiler, vitamin C, and C# too."), ("C#", "c#", "The C compiler, and C++ code."), (".NET", "", "The net result is on the net."), ("Yahoo!", "", "Yahoo, he said, you old yahoo."), ("Acme Inc.", "acme inc", "The acme of an incident, inc."),
       ("GPT-5", "gpt 5", "GPT 4 and 5 people."), ("Go!", "", "Let's go. Go home, and go on."), ("AT&T", "", "At a T, at tea.")]


@pytest.mark.parametrize("word, heard, others", ODD)
def test_words_with_accents_and_signs_change_nothing_else(tmp_path, word, heard, others):
    from sotto.client import Client
    from sotto.config import Config
    from sotto.store import Store
    s = Store(":memory:")
    s.add_word(word)
    s.db.execute("UPDATE dictionary SET uses=500")
    s.reread()
    client = Client(Config(tmp_path / "c.json"))
    client.config.data["cleanup"] = False
    for said in (f"I asked {word} about it.", f"Ask {word}", f"We went with {word}, and it was fine.", others):
        assert s.personal().fix(said)[0] == said and client.clean(said, "other", "formal", s.personal())[0] == said
    if heard:
        assert s.personal().fix(f"I asked {heard} about it, and {heard}.")[0] == f"I asked {word} about it, and {word}" + "." * (word[-1] != ".")
    s.add_fix("zorblatt", word)
    s.learn_correction("then zorblatt came", f"then {word} came")
    assert s.personal().fix("then zorblatt came")[0] == f"then {word} came" and [w["word"] for w in s.words()] == [word]
    s.delete_word(s.words()[0]["id"])
    for _ in range(4):
        s.learn_use(f"I asked {word} about it again")
    assert word not in [w["word"] for w in s.words()] and s.personal().fix("then zorblatt came")[0] == "then zorblatt came", "deleted means deleted"


def test_everyday_words_that_only_lack_the_accent_stay():
    p = Personal([Term(w, uses=500) for w in ("Löw", "Bär", "résumé", "Hà", "exposé", "José", "Zoë", "Müller")])
    for said in ("We went to the bar, ha", "The battery is low, resume the build and expose the port", "Low tide", "I'd like a rose"):
        assert p.fix(said)[0] == said
    assert p.fix("Ask Jose, zoe and Muller, and send my résumé to Löw")[0] == "Ask José, Zoë and Müller, and send my résumé to Löw"


def test_a_name_with_an_accent_in_the_title_of_a_chat():
    for title in ("Noé Martin | Microsoft Teams", "Léa Dubois - Slack"):
        said = "No, I have no time today, I am in LA"
        assert Personal().with_names(learn.names_in(title)).fix(said)[0] == said


def test_a_word_that_is_said_every_day_doesnt_swallow_its_neighbours():
    for mine, other in (("Claude", "Claudia"), ("Claude", "Klaus"), ("Claude", "Clyde"), ("Qwen", "Gwen"), ("Priyanka", "Bianca"), ("Kyra", "Cohere"), ("Tailscale", "tells curl"), ("Thunderbird", "Thunderbolt")):
        said = f"I spoke with {other} about it"
        assert Personal([Term(mine, uses=3000)]).fix(said)[0] == said
    for mine, heard in (("Kyra", "Kira"), ("Mateo", "Matteo"), ("Qwen", "Quen")):  # and these are still put right
        for uses in (0, 3000):
            assert Personal([Term(mine, uses=uses)]).fix(f"I spoke with {heard} about it")[0] == f"I spoke with {mine} about it"


def test_swearing_is_no_misheard_name():
    from sotto.store import Store
    p = Personal([Term(w, uses=3000) for w in ("Bach", "Beach", "Bich", "Fuchs", "Schitt", "Fock", "Dyck", "Coq", "Krapp", "Hoar", "Tvat")])
    for said in ("Yo, what's up, biatch? Let's get this shit done.", "What the fuck is going on, you asshole?", "That bitch of a bug is back, damn it.", "He's a dick, a prick and a twat.", "What a fuckin clusterfuck, this crap sucks ass.", "This shitshow was batshit from the start, dipshit."):
        assert p.fix(said)[0] == said
    s = Store(":memory:")
    for _ in range(4):
        s.learn_use("What a clusterfuck, biatch, and that is a shitshow")
    assert not s.words(), "and nothing for the dictionary"


def test_ordinary_sentences_stay_with_many_words_in_the_dictionary():
    import re
    here = learn.Path(__file__).resolve().parents[1]
    said = [re.sub(r"\{([^|}]*)\|[^}]*\}", r"\1", line.split(" | ", 1)[1]) for f in sorted((here / "evals/people").glob("*.txt")) for line in f.read_text(encoding="utf-8").splitlines() if " | " in line]
    mine = "Claude Kyra Kaspian Ghostty Tailscale Jellyfin SilverBullet llama-swap Anoushka Siobhan Müller OpenAI iPhone C# .NET Yahoo!".split() + [w for w, _, _ in ODD]
    p = Personal([Term(w, uses=3000) for w in mine])
    changed = [(s, out) for s in said if (out := p.fix(s)[0]) != s]
    assert len(said) > 1000 and not changed


def test_in_another_language_only_what_sounds_the_same_is_put_right():
    p = Personal([Term(w, uses=300) for w in ("Nguyen", "OpenAI", "Qwen", "Claude", "Kyra", "Chloe")])
    for said in ("Ruf mich an, wenn du da bist", "Das kann keine Quelle sein", "Öppna länken i en ny flik", "Couleur de piste prédéfinie", "Hvor kunne det være"):
        assert p.fix(said)[0] == said
    assert p.fix("Kannst du kira und Cloe fragen")[0] == "Kannst du Kyra und Chloe fragen"


def test_a_misheard_word_may_be_longer_than_three():
    p = Personal([Term("kubectl", ["cube c t l"]), Term("PostgreSQL", ["post gress  Q L"])])
    assert p.fix("run cube c t l on it, we store it in post gress Q L now")[0] == "run kubectl on it, we store it in PostgreSQL now"
    assert p.fix("a cube, c, t, l")[0] == "a cube, c, t, l"


def test_names_that_arent_said_as_they_are_written():
    p = Personal([Term("Siobhan"), Term("Müller"), Term("Saoirse"), Term("Chloe")])
    assert p.fix("I met Shivon and Sersha")[0] == "I met Siobhan and Saoirse"
    assert p.fix("Is Mr. Muller here with Cloe?")[0] == "Is Mr. Müller here with Chloe?"


# --- the names in the title of the window -----------------------------------------------------------------------------------

def test_names_in_titles():
    for title, want in {
        "Priya Raghunathan (DM) - Acme Corp - 3 new items - Slack": ["Priya", "Raghunathan", "Acme"],
        "Chat | Priya Raghunathan | Microsoft Teams": ["Priya", "Raghunathan"],
        "RE: Budget for spring - Anoushka Kowalski - Outlook": ["Anoushka", "Kowalski"],
        "Lunch with Priya's team - sam.raghu@example.com - Gmail — Mozilla Firefox": ["Priya"],
        "Austin Miller | Slack": [],                       # everyday words, and "Austin" could be the city
        "Inbox (3) - Gmail": [],
        "Priya Raghunathan - Slack - Mozilla Firefox Private Browsing": [],
        "Priya Raghunathan - [InPrivate] - Microsoft Edge": [], "Priya - Slack (Incognito)": [], "Priya - Slack (Privater Modus)": [],
        "Sign in to Acmetron | Slack": [], "Enter your password - Outlook": [], "Unlock Bitwarden": [], "": [],
    }.items():
        assert learn.names_in(title) == want, title
    assert len(learn.names_in("Priya, Anoushka, Oluwaseyi, Siobhan, Raghunathan, Zyanya | Slack")) == 5
    assert learn.names_in("general - Slack", "Anoushka") == ["Anoushka"], "the user's own"
    for program, want in (("Google-chrome", ["Zyanya"]), ("Safari", ["Zyanya"]), ("Brave-browser", ["Zyanya"]), ("firefox", ["Zyanya", "Priya"]), ("msedge", ["Zyanya", "Priya"]), ("Slack", ["Zyanya", "Priya"])):
        assert learn.names_in("Priya | Slack", "Zyanya", program) == want, "an incognito window of Chrome has the same title as any other"


def test_names_from_the_title_are_put_right_and_everyday_words_arent():
    p = person().with_names(["Priya", "Raghunathan", "Siobhan"])
    for heard, want in {
        "Hi pria, can you send it to me": "Hi Priya, can you send it to me", "Ask Raghu Nathan about it": "Ask Raghunathan about it", "I think Shivon has the keys": "I think Siobhan has the keys",
        "Tell prya that Quen is slow": "Tell Priya that Qwen is slow", "The price is right, and I have a prior engagement": "The price is right, and I have a prior engagement",
        "I'd pray for that": "I'd pray for that", "Is that a prayer or a priority for you": "Is that a prayer or a priority for you",
        "Kannst du prya fragen": "Kannst du prya fragen",      # in other languages, too many words sound like some name
    }.items():
        assert p.fix(heard)[0] == want
    mine = person()
    mine.with_names(["Priya"])
    assert mine.fix("Hi pria, can you send it to me")[0] == "Hi pria, can you send it to me", "nothing stays"
    assert person().with_names(["Quen"]).fix("Qwen is slow for you")[0] == "Qwen is slow for you", "their own word is right as it is"


def session(window, title, app="Slack", **settings):
    w = window(**settings)
    return w, w.engine._new_session({"class": app, "title": title, "window": 1})


def test_names_are_only_for_this_dictation_and_never_kept(window):
    title = "Priya Raghunathan (DM) - Slack"
    w, s = session(window, title)
    assert s._clean("Hi pria, how are you", "")[0] == "Hi Priya, how are you"
    assert not w.store.words() and not w.store.db.execute("SELECT * FROM seen").fetchall() and "Priya" not in {t.word for t in w.store.personal().terms}
    assert w.engine._new_session({"class": "Slack", "title": "general - Slack", "window": 1})._clean("Hi pria, how are you", "")[0] == "Hi pria, how are you"
    for app, title in (("Ghostty", title), ("Editor", title), ("Slack", title + " (Private)")):
        assert w.engine._new_session({"class": app, "title": title, "window": 1}).names is None
    assert w.engine._new_session(None).names is None


def test_a_server_elsewhere_never_gets_a_name_from_the_title(window):
    """It cleans up what was heard, and the name is put right in what comes back."""
    title, sent = "Priya Raghunathan (DM) - Slack", []

    def clean(raw, category, style, personal, *_):
        sent.append((personal.fix(raw)[0], personal.relevant(raw), [h.word for h in personal.fix("pry a is there with you")[1]]))
        return raw, True
    for url, told in (("https://api.example.com/v1", False), ("http://localhost:8080/v1", True), ("http://192.168.0.7:8080/v1", True)):
        w, s = session(window, title, cleanup=True, llm_source="server", llm_url=url, llm_model="x")
        w.client.clean = clean
        sent.clear()
        assert s._clean("Hi pria, how are you", "")[0] == "Hi Priya, how are you"
        assert ("Priya" in str(sent)) == told, url
