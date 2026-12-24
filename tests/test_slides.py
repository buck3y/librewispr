"""Telling slides apart: a new one, the same one with another bullet, and everything that isn't a slide."""
import numpy as np

from sotto import slides

rng = np.random.default_rng(3)


def slide(seed, bullets, camera=False):
    """Paper with a title and lines of "text", as the watcher sees it."""
    p = np.full((54, 96), 245, np.int16)
    def write(top, tall, seed, most=40):  # words, blurred: every line has its own greys
        q = np.random.default_rng(seed)
        wide = q.integers(22, most)
        p[top:top + tall, 8:8 + wide] = q.integers(60, 200, (tall, wide))
    write(3, 4, seed)
    for i in range(bullets):
        write(12 + i * 6, 2, seed * 100 + i)
    if camera:
        p[38:54, 76:96] = rng.integers(40, 200, (16, 20))
    return p + rng.integers(-3, 4, p.shape).astype(np.int16)


def watch(w, seed, bullets, looks=6, camera=False):
    return [a for a in (w.look(slide(seed, bullets, camera)) for _ in range(looks)) if a]


def test_each_slide_once():
    w = slides.Watcher()
    assert watch(w, 1, 3) == ["new"] and watch(w, 2, 4) == ["new"] and watch(w, 2, 4, 20) == []
    assert watch(w, 3, 2, looks=2) == [], "skipped over quickly"
    assert watch(w, 4, 5) == ["new"]


def test_bullets_appearing_are_the_same_slide():
    w = slides.Watcher()
    assert watch(w, 1, 1) == ["new"]
    assert watch(w, 1, 3) == ["more"] and watch(w, 1, 5) == ["more"]
    assert watch(w, 5, 5) == ["new"]


def test_a_camera_in_the_corner_is_ignored():
    w = slides.Watcher()
    assert watch(w, 1, 4, 14, camera=True) == ["new"]
    assert watch(w, 2, 3, 14, camera=True) == ["new"]
    assert watch(w, 2, 3, 30, camera=True) == []


def test_a_pointer_or_a_clock_is_not_a_new_slide():
    w = slides.Watcher()
    assert watch(w, 1, 4) == ["new"]
    for i in range(20):
        p = slide(1, 4)
        p[20 + i:22 + i, 60:62] = 0
        p[52:53, 88:88 + 3 + i % 2] = 120
        assert w.look(p) == ""


def test_video_and_blank_screens_are_not_slides():
    w = slides.Watcher()
    assert not [a for _ in range(30) if (a := w.look(rng.integers(0, 255, (54, 96)).astype(np.int16)))]
    w = slides.Watcher()
    assert not [a for _ in range(10) if (a := w.look(np.full((54, 96), 20, np.int16)))]


def test_answers_are_unwrapped():
    assert slides.tidy("```markdown\n# Metrics\n\n- a\n```") == "# Metrics\n\n- a"
    assert slides.tidy("```markdown\n# Metrics\n```\nThe chart shows a river.") == "# Metrics\n\nThe chart shows a river."
    assert slides.tidy("Run this:\n```sh\nls\n```") == "Run this:\n```sh\nls\n```", "code on a slide stays code"
    assert slides.tidy("NOTHING.") == "" == slides.tidy("  ")


def test_the_same_words_are_the_same_slide():
    before = "ETH zurich\n\n# It's time for\nOperating Systems to\nrediscover Hardware\n\nTimothy Roscoe (Molty)\n\nThe image shows a slide with a view of a city from above."
    assert slides.says_nothing_new("It's time for Operating Systems to rediscover Hardware\n\n**Timothy Roscoe (Mothy)**\n\nThe slide has a photo of Zurich.", before), "one letter was misread"
    assert not slides.says_nothing_new(before, "ETH zurich"), "too few words to tell"
    code = "lock = threading.Lock()\nlock.acquire()\ncounter += 1\nlock.release()"
    assert not slides.says_nothing_new(code.replace("Lock()", "RLock()"), code), "small changes in code matter"
    results = "Results of the run in 2025\n\nThroughput: 450 jobs per second"
    assert not slides.says_nothing_new(results.replace("450", "470"), results) and not slides.says_nothing_new(results.replace("2025", "2026"), results)
    assert not slides.says_nothing_new(results + "\n\nLatency went down as well", results)
