"""Listening for someone's own words: with a stand-in for the speech model, whose opinion is a table."""
from collections import defaultdict

import numpy as np

from sotto.cohere import _END, Cohere

PIECES = {4: " take", 5: " amber", 6: " upon", 7: " am", 8: "lo", 9: "dipine", 10: " now", 11: "ish"}


def model(table):
    """table: what was written so far -> {next piece: how likely}. Everything else is very unlikely."""
    c = Cohere.__new__(Cohere)
    c._words, c._next, c._pieces, c._starts = [], {}, dict(PIECES), defaultdict(list)
    for i, t in PIECES.items():
        c._starts[t[:2]].append(i)
    c.asked = 0

    def step(ids, k, v, at):
        c.asked += 1
        said = (*k, *ids)
        odds = np.full(12, -20.0)
        for i, p in table.get("".join(PIECES.get(i, "") for i in said), {_END: 0.0}).items():
            odds[i] = p
        return odds, said, v
    return c, step


def hear(table, words):
    c, step = model(table)
    ids = c._listen_for(words, [0], (), step, 20) if words else c._first_choice([0], (), step, 20)
    return "".join(PIECES[i] for i in ids).strip(), c.asked


UNSURE = {"": {4: 0.0}, " take": {5: -0.3, 7: -2.5}, " take amber": {6: -0.1}, " take amber upon": {10: 0.0}, " take am": {8: -0.7}, " take amlo": {9: -0.1}, " take amlodipine": {10: 0.0}}


def test_a_word_they_use_wins_when_it_nearly_fits():
    assert hear(UNSURE, [])[0] == "take amber upon now"
    assert hear(UNSURE, ["Amlodipine"])[0] == "take amlodipine now"
    assert hear(UNSURE, ["Ramipril", "Kavita"])[0] == "take amber upon now"


def test_it_is_not_imagined_where_the_sound_is_clear():
    clear = {**UNSURE, " take": {5: 0.0, 7: -9.0}}
    text, asked = hear(clear, ["Amlodipine"])
    assert text == "take amber upon now" and asked == hear(clear, [])[1]  # and costs nothing


def test_half_a_word_gives_its_credit_back():
    other = {**UNSURE, " take amlo": {11: 0.0, 9: -20.0}, " take amloish": {10: 0.0}}
    assert hear(other, ["Amlodipine"])[0] == "take amber upon now"


def test_an_ending_is_still_an_ending():
    assert hear({"": {4: 0.0}, " take": {10: -0.1, _END: -3.0}}, ["Kavita"])[0] == "take now"
