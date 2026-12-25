from sotto.rows import Rows


def row(id_, text="x"):
    return {"id": id_, "text": text}


def watch(rows):
    seen = []
    rows.rowsInserted.connect(lambda _, a, b: seen.append(("in", a, b)))
    rows.rowsRemoved.connect(lambda _, a, b: seen.append(("out", a, b)))
    rows.dataChanged.connect(lambda a, b, *_: seen.append(("new", a.row(), b.row())))
    return seen


def test_only_what_changed_is_built_again():
    r = Rows()
    r.show([row(3), row(2), row(1)])
    seen = watch(r)
    r.show([row(4), row(3), row(2)])  # one more, and the oldest falls off the end
    assert seen == [("out", 2, 2), ("in", 0, 0)] and [x["id"] for x in r.rows] == [4, 3, 2]
    seen.clear()
    r.show([row(4), row(3, "y"), row(2)])
    assert seen == [("new", 1, 1)] and r.rows[1]["text"] == "y"
    seen.clear()
    r.show([row(4), row(3, "y"), row(2)])
    assert seen == []


def test_searching_and_back():
    r = Rows()
    r.show([row(i) for i in (5, 4, 3, 2, 1)])
    r.show([row(4), row(1)])
    assert [x["id"] for x in r.rows] == [4, 1] and r.count == 2
    r.show([row(i) for i in (5, 4, 3, 2, 1)])
    assert [x["id"] for x in r.rows] == [5, 4, 3, 2, 1]
    r.show([])
    assert r.count == 0


def test_a_session_that_goes_on_comes_to_the_top():
    r = Rows()
    r.show([row(i) for i in (3, 2, 1)])
    seen = watch(r)
    moved = []
    r.rowsMoved.connect(lambda _, a, b, __, to: moved.append((a, b, to)))
    r.show([row(1, "more"), row(3), row(2)])
    assert [x["id"] for x in r.rows] == [1, 3, 2] and moved == [(2, 2, 0)] and seen == [("new", 0, 0)]
