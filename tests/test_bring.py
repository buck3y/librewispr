from sotto import bring


def test_one_word_per_line_and_words_with_commas():
    for text in ("Priya\nKubernetes\nMaple Avenue", "- Priya\n- Kubernetes\n- Maple Avenue", "1. Priya\n2. Kubernetes\n3. Maple Avenue", "Priya, Kubernetes, Maple Avenue"):
        assert bring.read(text) == ([("Priya", ""), ("Kubernetes", ""), ("Maple Avenue", "")], []), text


def test_a_table_with_replacements_and_snippets():
    got = bring.read('phrase,replacement\ncooper netties,Kubernetes\nbtw,by the way\nmy mail,sam@example.com\nPriya,\n')
    assert got.words == [("Kubernetes", "cooper netties"), ("Priya", "")]
    assert got.snippets == [("btw", "by the way"), ("my mail", "sam@example.com")]


def test_arrows_and_columns_the_other_way_round():
    assert bring.read("pria -> Priya\npreeya → Priya\nsign off -> Best,\\nSam") == ([("Priya", "pria, preeya")], [("sign off", "Best,\nSam")])
    assert bring.read("word,misheard as\nGhostty,ghosty\nXfce,x face").words == [("Ghostty", "ghosty"), ("Xfce", "x face")]


def test_other_columns_and_rubbish_are_ignored():
    assert bring.read("Priya,true\nTom,false") == ([("Priya", ""), ("Tom", "")], [])
    assert bring.read("Priya,2026-01-02\nTom,2026-01-03") == ([("Priya", ""), ("Tom", "")], [])
    assert bring.read("") == ([], []) and bring.read("\0\n,,,\n---\n") == ([], [])
    assert bring.read("This is a whole sentence that somebody pasted by mistake.") == ([], [])


def test_what_goes_out_comes_back_in():
    words = [{"word": "Kubernetes", "sounds": "cooper netties, cuban eighties"}, {"word": "Priya", "sounds": ""}]
    snippets = [{"trigger": "sign off", "text": 'Best,\nSam "the man"'}, {"trigger": "btw", "text": "by the way"}]
    got = bring.read(bring.write(words, snippets))
    assert got.words == [("Kubernetes", "cooper netties, cuban eighties"), ("Priya", "")]
    assert got.snippets == [("sign off", 'Best,\nSam "the man"'), ("btw", "by the way")]
    assert str(got) == "2 words and 2 snippets"
    snippets = [{"trigger": k, "text": v} for k, v in (("arrow", "a -> b"), ("equals", "x = 1"), ("my phone", "+1 555 123 4567"), ("zip", "94110"), ("answer", "yes"), ("my address", "1 Main St, Springfield"), ("tab", "a\tb"))]
    assert dict(bring.read(bring.write(words, snippets)).snippets) == {s["trigger"]: s["text"] for s in snippets}


def test_odd_files_are_no_trouble():
    import time
    t = time.monotonic()
    for text in ("a" * 200_000, "x," + "y" * 200_000, "word" + " " * 40_000 + "x", 'a,"b\n' * 50, "a\rb\rc"):
        bring.read(text)
    assert time.monotonic() - t < 2
    assert bring.read("my phone,+1 555 123 4567\nmy zip code,94110-1234").snippets == [("my phone", "+1 555 123 4567"), ("my zip code", "94110-1234")]


def test_our_own_file_after_a_spreadsheet_had_it():
    for text in ("heard,typed,kind\nKubernetes,Kubernetes,word\narrow,a -> b,snippet\nzip,94110,snippet\n", "heard;typed;kind\nKubernetes;Kubernetes;word\narrow;a -> b;snippet\nzip;94110;snippet\n"):
        assert bring.read(text) == ([("Kubernetes", "")], [("arrow", "a -> b"), ("zip", "94110")])
    assert bring.read("door code -> 4711").snippets == [("door code", "4711")]
    assert bring.read('"hi, there" -> "hello, my friend"').snippets == [("hi, there", "hello, my friend")]


def test_an_abbreviation_is_a_snippet_even_if_it_sounds_like_it():
    got = bring.read("omw -> on my way\nCI -> continuous integration\ncooper netties -> Kubernetes")
    assert got.snippets == [("omw", "on my way"), ("CI", "continuous integration")] and [w[0] for w in got.words] == ["Kubernetes"]


def test_the_two_files_that_flow_imports():
    got = bring.read("btw,by the way\nKubernetes\nkoolify,Coolify\n,Priya\nMaple Avenue,\nghosty,Ghostty,\n")  # words alone and corrections, mixed
    assert got.words == [("Kubernetes", ""), ("Coolify", "koolify"), ("Priya", ""), ("Maple Avenue", ""), ("Ghostty", "ghosty")] and got.snippets == [("btw", "by the way")]
    got = bring.read('[{"name":"signature","text":"Best,\\nAlex"},{"name":" my address ","text":"1 Main St -> Springfield"},{"name":"Signature","text":"twice"},{"name":"","text":"x"},{"name":"no text"},{"name":"number","text":5},7]')
    assert got == ([], [("signature", "Best,\nAlex"), ("my address", "1 Main St -> Springfield")])
    assert bring.read('["Priya", "Kubernetes"]').words == [("Priya", ""), ("Kubernetes", "")]
    assert bring.read('{"version": 1}') == ([], []) and bring.read("[]") == ([], [])
    assert bring.read("[draft] notes\nPriya").words[-1] == ("Priya", "")  # only looks like it
    assert bring.read("[" * 100_000) == ([], [])


def test_a_list_with_one_comma_somewhere_is_still_a_list():
    assert bring.read("Priya\nKubernetes\nTom").words == [("Priya", ""), ("Kubernetes", ""), ("Tom", "")]


def test_files_from_windows_keep_their_letters(window, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog
    w, words = window(), "Müller\nJürgen Groß\nAnaïs\nKyra"
    for how in ("utf-8", "utf-8-sig", "cp1252", "utf-16"):
        (tmp_path / "list.txt").write_bytes(words.encode(how))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(tmp_path / "list.txt"), ""))
        assert w.hub.readList() == words, how
    w.store.bring(words)
    assert w.store.personal().fix("Ask Müller about it")[0] == "Ask Müller about it"
    assert bring.read("M\ufffdller\nKyra").words == [("Kyra", "")], "what can't be read any more is no word"


def test_a_table_with_semicolons():
    assert bring.read("kira;Kyra\npria;Priya").words == [("Kyra", "kira"), ("Priya", "pria")]
    assert bring.read("Kyra;\nPriya;").words == [("Kyra", ""), ("Priya", "")]


def test_a_long_list_comes_in_quickly():
    import time

    from sotto.store import Store
    s = Store(":memory:")
    for w in ("Kaspian", "Keyboardio"):
        s._learn_word(w, "used", 3)
    begun = time.process_time()
    s.bring("heard,typed\n" + "\n".join(f"{a}{b}x{c},{a.capitalize()}{b}ks{c}" for a in ("alpha", "render", "stock") for b in ("shelf", "cloud", "paper") for c in "abcdefghijklmnopqrstuvwxyz"))
    assert len(s.words()) == 236 and time.process_time() - begun < 2
