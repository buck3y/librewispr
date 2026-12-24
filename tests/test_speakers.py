"""Telling voices apart: what comes after the model, with made-up answers from it."""
import json

import numpy as np

from sotto import speakers
from sotto.speakers import CACHE, FIFO, VOICES, Memory, cut, turns


def talk(*who, noise=0.0):
    """[(voice or None, seconds)] as the model's answer, 100 frames a second."""
    out = []
    for voices, seconds in who:
        p = np.full((round(seconds * 100), VOICES), 0.02, np.float32)
        for v in voices:
            p[:, v] = 0.97
        out.append(p)
    return np.concatenate(out)


def test_one_voice_at_a_time():
    assert turns(talk(([0], 5), ([], 1), ([1], 4), ([], 0.5), ([0], 3))) and [w for *_, w in turns(talk(([0], 5), ([1], 4), ([0], 3)))] == [0, 1, 0]
    assert [w for *_, w in turns(talk(([0], 5), ([0, 1], 0.6), ([0], 5)))] == [0], "a murmur while somebody talks on"
    assert [w for *_, w in turns(talk(([0], 5), ([], 0.3), ([1], 0.4), ([], 0.3), ([0], 5)))] == [0], "too short for a paragraph"
    assert [w for *_, w in turns(talk(([0], 5), ([0, 1], 1.5), ([1], 5)))] == [0, 1], "talking at once"
    assert turns(talk(([], 3)), last=4) == [(0, 300, 4)] and turns(talk(([], 0.02)), last=2) == [(0, 2, 2)], "nobody, or hardly any sound"


def test_cuts_are_in_the_pause():
    rng = np.random.default_rng(3)
    p = talk(([0], 4), ([], 0.4), ([2], 4))
    x = rng.normal(0, 0.1, len(p) * 160 + 77).astype(np.float32)
    x[4 * 16000:int(4.4 * 16000)] = 0
    (a, b, one), (c, d, two) = cut(x, p)
    assert (a, d, one, two) == (0, len(x), 0, 2) and b == c and 4 * 16000 < b < 4.4 * 16000


def test_every_sample_is_in_one_stretch_whatever_the_model_says():
    rng = np.random.default_rng(5)
    for _ in range(60):
        n = int(rng.integers(1, 900))
        p = np.repeat(rng.choice([0.01, 0.3, 0.99], (n // 30 + 1, VOICES), p=[0.7, 0.1, 0.2]), 30, 0)[:n].astype(np.float32)
        x = rng.normal(0, 0.1, n * 160 + int(rng.integers(0, 1279))).astype(np.float32)
        got = cut(x, p, int(rng.integers(0, VOICES)))
        assert json.loads(json.dumps(got)) == [list(g) for g in got], "it is sent to another process"
        assert got[0][0] == 0 and got[-1][1] == len(x) and all(b == c for (_, b, _), (c, _, _) in zip(got, got[1:]))
        assert all(b - a > 400 for a, b, _ in got) or len(got) == 1, "none is empty"


def test_the_memory_stays_small_and_keeps_everybody():
    rng, m = np.random.default_rng(4), Memory()
    silence = np.full(512, -1, np.float32)
    for i in range(30):  # the second voice is only heard at the start
        probs = np.full((200, VOICES), 0.01, np.float32)
        probs[:, 1 if i == 1 else 0] = 0.9
        m.add(rng.normal(i, 0.1, (200, 512)).astype(np.float32), np.concatenate([m.heard, np.zeros((len(m.fifo), VOICES), np.float32), probs]), silence)
        m = Memory(m.pack())
        assert len(m.cache) <= CACHE and len(m.fifo) <= FIFO and len(m.heard) == len(m.cache)
    assert (m.heard[:, 1] > 0.5).sum() >= speakers._BUDGET * 0.75 and (m.cache == -1).all(1).sum() >= VOICES
    assert (np.diff(m.heard.argmax(1)[m.heard.max(1) > 0.5]) >= 0).all(), "by speaker, in the order they arrived"


def test_a_piece_shorter_than_a_second():
    """A recording that ends right after it began. This used to end the thread that cuts, and with it the text of everything after."""
    for samples in (0, 100, 320, 15_360, 16_000):
        assert speakers.Voices().split(b"\x10\x20" * samples, "you") == [(0, 2 * samples, "you")]


def test_a_second_of_silence_makes_room_for_the_other_side():
    p = talk(([], 2), ([0], 3), ([], 0.5), ([0], 1), ([], 4), ([0], 2), ([1], 2), ([], 3))
    x = np.zeros(len(p) * 160, np.float32)
    got = speakers.paused(cut(x, p), p.max(1) > 0.3, 160)
    assert [who for *_, who in got] == [0, 0, 1] and got[-1][1] == len(x) and json.dumps(got)
    assert [round(a / 16000, 1) for a, *_ in got[:2]] == [1.7, 10.2], "half a second isn't a pause, and each begins just before the first word"
    assert speakers.paused([(0, 16000, 5)], np.zeros(100, bool), 160) == [(0, 16000, 5)]
