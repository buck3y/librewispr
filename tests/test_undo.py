"""Small things in the window: deleting with a moment to think again, finding and changing a word, and what goes on the clipboard."""
import pytest
from PySide6.QtCore import Qt

from sotto import app, rich


@pytest.fixture
def full(window):
    w = window()
    for i, day in enumerate((2, 1, 0)):
        w.store.add(f"said {i}", f"Said {i}.", "", 3, 500, True, True)
        w.store.db.execute("UPDATE history SET ts=ts-? WHERE id=?", (day * 86400, i + 1))
    w.store.add_word("Cloudflare", "cloud flare")
    w.store.add_snippet("my link", "https://cal.example.com")
    w.store.db.commit()
    w.hub.dataChanged.emit()
    w.wait()
    return w


def there(w):
    return len(w.store.history()), len(w.store.words()), len(w.store.snippets())


def test_what_was_deleted_can_be_got_back(full):
    w = full
    assert there(w) == (3, 1, 1) and w.find("Today")
    w.hub.deleteEntry(3)
    w.wait(seconds=0.3)
    assert not w.find("Said 2.") and not w.find("Today") and w.find("Yesterday") and w.find("Deleted")  # its day goes along
    w.hub.deleteWord(1)
    w.hub.deleteSnippet(1)
    w.wait()
    assert w.hub.words == [] and w.hub.snippets == [] and w.find("3 deleted") and there(w) == (3, 1, 1)
    w.find("Undo").click()
    w.wait(seconds=0.4)
    assert w.find("Said 2.") and w.find("Today") and len(w.hub.words) == len(w.hub.snippets) == 1 and not w.find("Undo") and w.complaints == []


def test_after_a_moment_it_is_really_gone(full):
    assert app.UNDO_MS == 6000
    full.hub._bin.setInterval(150)
    full.hub.deleteEntry(1)
    full.hub.deleteWord(1)
    full.hub.deleteSnippet(1)
    assert there(full) == (3, 1, 1) and full.wait(lambda: there(full) == (2, 0, 0), 3)
    full.wait(seconds=0.4)
    full.hub.undoDelete()
    assert there(full) == (2, 0, 0) and not full.find("Undo")


def test_the_keyboard_can_undo(full):
    full.hub.deleteEntry(1)
    full.wait()
    full.press(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert full.hub._gone["history"] == set() and full.find("Said 0.")


def test_closing_the_window_or_quitting_deletes_at_once(full):
    full.hub.deleteEntry(1)
    full.win.close()
    full.wait()
    assert there(full) == (2, 1, 1)  # nobody can press Undo any more
    full.hub.deleteEntry(2)
    full.hub.emptyBin()  # what App.run does last
    assert there(full) == (1, 1, 1)


def test_a_word_added_again_is_not_swept_out(full):
    full.hub.deleteWord(1)
    full.hub.addWord("Cloudflare", "")
    full.hub.emptyBin()
    assert [w["word"] for w in full.store.words()] == ["Cloudflare"]
    full.hub.deleteWord(full.hub.words[0]["id"])
    full.hub.bringList("cloud flair -> Cloudflare")
    full.hub.emptyBin()
    assert [(w["word"], w["sounds"]) for w in full.store.words()] == [("Cloudflare", "cloud flair")]


def test_hidden_rows_dont_shorten_the_list(full, monkeypatch):
    monkeypatch.setattr(app, "PAGE", 2)
    full.hub.search("")
    assert [h["id"] for h in full.hub._rows.rows] == [3, 2]
    full.hub.deleteEntry(3)
    assert [h["id"] for h in full.hub._rows.rows] == [2, 1]


def test_a_search_field_from_fifteen_words_on(window):
    w = window()
    names = ["Achterberg", "Brennan", "Figma", "Ghostty", "Grafana", "Halloran", "Kowalski", "Lindqvist", "Mireille", "Obsidian", "Reykjavik", "Terraform", "Zotero", "Priya"]
    for n in names:
        w.store.add_word(n, "graph anna" if n == "Grafana" else "")
    w.page(2)
    assert not any(c.objectName() == "searchWords" for c in w.items())
    w.hub.addWord("Tailscale", "")
    w.wait()
    w.press(Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert w.win.property("page") == 2  # not Home's
    w.type("ANNA")
    assert w.find("Grafana") and not w.find("Priya")  # by what it's misheard as, whatever the capitals
    w.type("x")
    assert w.find("No word like that")
    w.press(Qt.Key.Key_Escape)
    assert w.find("Priya") and w.win.isVisible() and w.complaints == []


def test_a_word_is_changed_in_the_form(window):
    w = window()
    w.store.add_word("Cloudflair", "cloud flare")
    w.store.add_word("Priya")
    w.store.add_fix("cloud flyer", "Cloudflair")
    w.page(2)
    page = next(c for c in w.items() if c.property("changing") is not None)
    page.change(w.hub.words[0])
    w.wait()
    w.press(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    w.type("Cloudflare")
    w.press(Qt.Key.Key_Return)
    assert [(x["word"], x["sounds"], x["source"]) for x in w.store.words()] == [("Cloudflare", "cloud flare", "you"), ("Priya", "", "you")] and page.property("changing") == 0
    assert w.store.personal().confusions == {("cloud flyer", "Cloudflare"): 1}  # what was learned for it stays with it
    page.change(w.hub.words[0])
    w.press(Qt.Key.Key_Escape)
    assert page.property("changing") == 0 and w.win.isVisible() and w.find("Add word")
    w.hub.changeWord(w.hub.words[0]["id"], "Priya", "")  # there already: one of them stays
    assert [x["word"] for x in w.store.words()] == ["Priya"] and w.complaints == []


def test_renaming_a_snippet_leaves_no_second_one(window):
    w = window()
    w.store.add_snippet("my link", "https://cal.example.com")
    w.page(3)
    page = next(c for c in w.items() if c.property("changing") is not None)
    page.change(w.hub.snippets[0])
    w.wait()
    next(c for c in w.items() if str(c.property("placeholderText")).startswith("When I say")).setProperty("text", "my calendar")
    w.find("Save changes").click()
    w.wait()
    assert [(s["trigger"], s["text"]) for s in w.store.snippets()] == [("my calendar", "https://cal.example.com")] and w.find("Save snippet") and w.complaints == []


def test_what_was_heard_can_be_copied(full):
    row = next(c for c in full.items() if c.property("showRaw") is not None)
    assert not full.find("Copy what was heard")
    row.setProperty("showRaw", True)
    full.wait()
    full.find("Copy what was heard").click()
    assert full.qt.clipboard().text() == "said 2"


NOTES = "It moves by a week & more.\n\n**Decided**\n\n- Launch is on *March 10*\n  - in <Berlin>\n\n**To do**\n\n- [ ] Ask **Dana** ![x](http://example.com/x.png)\n- [x] Book\n\n### The date (0:00)\n\n| a | b |\n|---|---|\n| 1 | **2** |\n\n```\na < b\n```"


def test_notes_become_headings_and_lists():
    assert rich.html(NOTES) == ("<p>It moves by a week &amp; more.</p><h3>Decided</h3><ul><li>Launch is on <i>March 10</i><ul><li>in &lt;Berlin&gt;</li></ul></li></ul>"
                                "<h3>To do</h3><ul><li>\u2610 Ask <b>Dana</b> x</li><li>\u2611 Book</li></ul><h3>The date (0:00)</h3>"
                                '<table border="1"><tr><th>a</th><th>b</th></tr><tr><td>1</td><td><b>2</b></td></tr></table><pre>a &lt; b</pre>')
    assert rich.html("[x](javascript:alert(1)) [y](https://e.com/a)") == '<p>[x](javascript:alert(1)) <a href="https://e.com/a">y</a></p>' and rich.html("") == ""
    assert rich.html("1. one\n\n2. two\nafter") == "<ol><li>one</li><li>two</li></ol><p>after</p>" and rich.html("2 * 3 * 4 and a_b_c") == "<p>2 * 3 * 4 and a_b_c</p>"


def test_copied_notes_have_both_forms(window):
    w = window()
    n = w.store.new_note("meeting")
    w.store.add_part(n, 0, 0, "x", "Launch is on the 10th.")
    w.store.set_note(n, title="Launch", written=NOTES)
    w.hub.dataChanged.emit()
    w.win.setProperty("recording", n)
    w.page(1)
    w.find("Copy notes").click()
    on = w.qt.clipboard().mimeData()
    assert on.text() == NOTES and "<h3>Decided</h3><ul><li>Launch" in on.html() and w.complaints == []
