"""Picking the slide out of a window: faces, chats and an app's own controls stay out of the picture."""
import screens

from sotto import shared, slides


def boxes(image):
    step = shared._step(image)
    a = shared.pixels(image, step)
    return [tuple(v * step for v in b) for b in shared.panes(a, step)[0]]


def near(b, r, by=8):
    return b and all(abs(p - q) <= by for p, q in zip(b, (r.x(), r.y(), r.right() + 1, r.bottom() + 1)))


def watch(w, frames):
    return [(what, picture) for what, picture in map(w.look, frames) if what]


def test_panes_are_found():
    image, r = screens.side_by_side(0, 0)
    found = boxes(image)
    assert len(found) == 5 and any(near(b, r) for b in found), found
    image, r = screens.side_by_side(0, 1, with_chat=True)
    assert any(near(b, r) for b in boxes(image)), boxes(image)
    for ground in ("#FFFFFF", "#0F0F0F"):
        image, r = screens.video_page(0, 1, ground)
        assert any(near(b, r) for b in boxes(image)), boxes(image)
    assert len(boxes(screens.gallery(0))) == 6
    assert len(boxes(screens.full(0, 0))) == 1, "only the camera in the corner"


def test_only_the_shared_slide_is_kept():
    w = shared.Watcher()
    got = watch(w, [screens.side_by_side(t, 0)[0] for t in range(12)])
    assert [g[0] for g in got] == ["new"]
    r = screens.side_by_side(0, 0)[1]
    assert abs(got[0][1].width() - r.width()) <= 8 and abs(got[0][1].height() - r.height()) <= 8
    assert [g[0] for g in watch(w, [screens.side_by_side(t, 1)[0] for t in range(12, 22)])] == ["new"]


def test_faces_are_not_slides():
    assert watch(shared.Watcher(), [screens.gallery(t) for t in range(20)]) == []
    assert watch(shared.Watcher(), [screens.gallery(t, cameras_off=(1, 4)) for t in range(20)]) == []
    assert watch(shared.Watcher(), [screens.gallery(t, cameras_off=(0, 1, 2, 3, 4)) for t in range(20)]) == []


def test_a_chat_that_scrolls_makes_no_slides():
    got = watch(shared.Watcher(), [screens.side_by_side(t, 2, with_chat=True)[0] for t in range(40)])
    assert [g[0] for g in got] == ["new"]
    r = screens.side_by_side(0, 2, with_chat=True)[1]
    assert abs(got[0][1].width() - r.width()) <= 8 and abs(got[0][1].height() - r.height()) <= 8


def test_going_back_and_forth_between_views():
    w, t, kept = shared.Watcher(), 0, []
    for view in (lambda t: screens.gallery(t), lambda t: screens.side_by_side(t, 0)[0], lambda t: screens.gallery(t), lambda t: screens.side_by_side(t, 0)[0],
                 lambda t: screens.side_by_side(t, 0, with_chat=True)[0], lambda t: screens.side_by_side(t, 1, with_chat=True)[0], lambda t: screens.side_by_side(t, 1)[0],
                 lambda t: screens.side_by_side(t, 0)[0], lambda t: screens.side_by_side(t, 3)[0], lambda t: screens.gallery(t, (2,))):
        kept.append([g[0] for g in watch(w, [view(t + i) for i in range(12)])])
        t += 12
    assert kept == [[], ["new"], [], [], [], ["new"], [], [], ["new"], []], kept


def test_bullets_that_appear():
    w = shared.Watcher()
    got = [g[0] for b in (1, 2, 3) for g in watch(w, [screens.side_by_side(t + b * 10, 0, b)[0] for t in range(8)])]
    assert got == ["new", "more", "more"]
    w = shared.Watcher()  # going back to a slide and adding to it must not replace the one before
    got = [g[0] for n, b in ((0, 2), (1, 3), (0, 2), (0, 3)) for g in watch(w, [screens.side_by_side(t, n, b)[0] for t in range(8)])]
    assert got == ["new", "new", "new"]


def test_video_pages_and_whole_slides():
    w = shared.Watcher()
    got = [g for n in range(3) for g in watch(w, [screens.video_page(t + n * 10, n)[0] for t in range(10)])]
    assert [g[0] for g in got] == ["new"] * 3 and abs(got[0][1].width() - 820) <= 8
    w = shared.Watcher()
    got = [g for n in range(3) for g in watch(w, [screens.full(t + n * 10, n) for t in range(14)])]
    assert [g[0] for g in got] == ["new"] * 3 and got[0][1].width() == 960


def test_a_talk_in_a_browser():
    """Only the player is kept, and each slide once: not again for every subtitle, for the player's buttons, or because the speaker moved."""
    image, r = screens.talk_page(0, 0)
    assert any(near(b, r) for b in boxes(image)), boxes(image)
    w, t, kept = shared.Watcher(), 0, []
    for n, looks, how in ((0, 8, {}), (0, 6, {"buttons": True}), (0, 12, {}), (0, 6, {"stands": 25}), (0, 6, {"buttons": True, "stands": -30}), (0, 10, {}),
                          (1, 8, {}), (1, 8, {"buttons": True}), (2, 6, {"stands": 0}), (2, 12, {}), (0, 10, {})):
        kept.append([(what, picture.width(), picture.height()) for what, picture in watch(w, [screens.talk_page(t + i, n, **how)[0] for i in range(looks)])])
        t += looks
    assert [sum(g[0] == "new" for g in k) for k in kept] == [1, 0, 0, 0, 0, 0, 1, 0, 1, 0, 0], kept
    assert all(abs(g[1] - r.width()) <= 8 and abs(g[2] - r.height()) <= 8 for k in kept for g in k), kept
    assert sum(len(k) for k in kept) <= 6, "and its picture isn't replaced all the time"


def test_buttons_at_the_beginning_go_away():
    w = shared.Watcher()
    first = watch(w, [screens.talk_page(t, 1, buttons=True)[0] for t in range(6)])
    then = watch(w, [screens.talk_page(t, 1)[0] for t in range(6, 16)])
    assert [g[0] for g in first] == ["new"] and [g[0] for g in then][:1] == ["more"], "the picture without the player's buttons is the better one"
    seen = [slides.small(g[1]).mean() for g in (first[0], then[0])]
    assert seen[1] > seen[0] + 50


def test_a_slide_is_not_a_face_because_everything_changed():
    """A new slide and a player's buttons that vanish change the whole player at once, as a film does all the time."""
    w = shared.Watcher()
    watch(w, [screens.talk_page(t, 0)[0] for t in range(6)])
    watch(w, [screens.talk_page(t, 0, buttons=True)[0] for t in range(6, 8)])
    assert [g[0] for g in watch(w, [screens.talk_page(t, 3)[0] for t in range(8, 13)])] == ["new"], "seen within a few looks"


def test_a_picture_on_a_slide_is_not_the_slide():
    frames = [screens.with_picture(n) for n in range(3) for _ in range(6)]
    got = watch(shared.Watcher(), frames)
    assert [g[0] for g in got] == ["new"] * 3 and all(g[1].width() == 960 for g in got), "the title is part of it"


def test_a_slide_with_a_blurred_copy_around_it():
    """Jitsi Meet has no plain background to cut along. The slide is found all the same, also while the app's buttons are over its edge."""
    for n in range(3):
        for bar in (False, True):
            image, r = screens.in_blur(0, n, bar=bar)
            step = shared._step(image)
            assert near([v * step for v in shared.in_blur(shared.pixels(image, step)) or ()], r), (n, bar)
    w, t, kept = shared.Watcher(), 0, []
    w.blurred = True
    for n, looks, buttons in ((0, 8, False), (0, 3, True), (0, 8, False), (1, 8, False), (1, 3, True), (0, 8, False)):
        kept.append([(what, picture.width(), picture.height()) for what, picture in watch(w, [screens.in_blur(t + i, n, buttons)[0] for i in range(looks)])])
        t += looks
    assert [[g[0] for g in k] for k in kept] == [["new"], [], [], ["new"], [], []], kept
    assert all(abs(g[1] - r.width()) <= 8 and abs(g[2] - r.height()) <= 8 for k in kept for g in k), kept
    for other in (screens.with_picture(0), screens.full(0, 0), screens.gallery(0), screens.video_page(0, 0)[0], screens.side_by_side(0, 0)[0]):
        assert shared.in_blur(shared.pixels(other, shared._step(other))) is None


def test_words_on_slides_help_the_spelling():
    seen = {w: 1 for w in shared.names("# The Dijkstra algorithm\n\n- sched_setscheduler(2) sets the policy\n- Priority inversion, see Lampson 1980")}
    assert "Dijkstra" in seen and "sched_setscheduler" in seen and "Lampson" in seen and "Priority" not in seen
    from sotto.learn import Personal
    known = Personal(shared.terms(seen, Personal()))
    assert known.fix("this is what Dykstra said")[0] == "this is what Dijkstra said"
    assert "sched_setscheduler" in shared.spelled(seen).fix("you call sched set scheduler with a policy")
