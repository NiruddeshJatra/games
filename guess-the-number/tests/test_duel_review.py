"""What the round card says about a duel round."""
import random

from safe import duel, duelreview
from test_duel import play, started

NAMES = {1: "you", 2: "Mira"}


def test_codes_left_after_each_move():
    d = started()
    play(d, {"ask": "sum"}, {"guess": "7189"})
    play(d, {"guess": "4812"}, {"guess": "9876"})
    mine, theirs = duelreview.trail(d["reveal"], 1), duelreview.trail(d["reveal"], 2)
    assert mine == [len([c for c in duel.CODES if duel.ask("sum", c) == "15"]), 1]
    assert len(theirs) == 2 and theirs[0] > theirs[1] > 1


def test_tricks_are_told_afterwards():
    d = started()
    play(d, {"guess": "1234"}, {"guess": "7189"})
    play(d, {"guess": "5678", "trick": "fake"}, {"guess": "7346", "trick": "move", "code": duel.other_codes(d, 2)[0]})
    d["left"] = {"1": 1, "2": 1}
    duel.liar(d, 2, 1)
    d["left"]["2"] = 1
    play(d, {"guess": "9876"}, {"guess": "9875"})
    words = " / ".join(duelreview.lines(d["reveal"], 1, NAMES, random.Random(1)))
    assert "your code 7305" in words and "Mira's code" in words
    assert "you faked the hint for 7346" in words and "Mira moved the lock on turn 2, from 4812" in words
    assert "Mira called your bluff" in words


def test_a_weak_guess_gets_a_stronger_one_named():
    d = started()
    play(d, {"guess": "9876"}, {"guess": "7189"})
    play(d, {"guess": "9876"}, {"guess": "7189"})              # the same guess again tells nothing
    play(d, {"guess": "9875"}, {"guess": "7305"})
    line = duelreview.advice(d["reveal"], 1, random.Random(1))
    assert line.startswith("turn 2: 9876 left ") and "would usually have left about" in line


def test_nothing_to_say_about_a_good_round():
    d = started()
    play(d, {"guess": "4812"}, {"guess": "7189"})
    assert duelreview.advice(d["reveal"], 1, random.Random(1)) == ""
