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
