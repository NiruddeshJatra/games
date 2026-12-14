import random

import pytest

from safe import logic


def test_new_state_matches_the_server():
    s = logic.new_state(3)
    assert (s["lo"], s["hi"], s["round"], s["need"], s["starter"]) == (1, 100, 1, 3, 1)
    assert s["wins"] == {"1": 0, "2": 0, "3": 0}
    assert s["marks"] == {"1": "red", "2": "blue", "3": "green"}
    assert s["log"] == [] and s["reveal"] is None


def test_wrong_guesses_close_the_range():
    s = logic.new_state(2)
    out = logic.apply(s, 40, 1, 50)
    assert out["state"]["hi"] == 49 and out["result"] is None and not out["newround"]
    out = logic.apply(out["state"], 40, 2, 20)
    assert out["state"]["lo"] == 21
    assert [e["r"] for e in out["state"]["log"]] == ["down", "up"]


def test_a_guess_outside_the_range_is_refused():
    s = logic.new_state(2)
    s = logic.apply(s, 40, 1, 50)["state"]
    with pytest.raises(ValueError):
        logic.apply(s, 40, 2, 70)


def test_cracking_it_wins_the_round_and_starts_the_next():
    s = logic.new_state(3)
    out = logic.apply(s, 40, 2, 40)
    assert out["newround"] and out["result"] is None
    t = out["state"]
    assert t["wins"]["2"] == 1 and t["round"] == 2 and (t["lo"], t["hi"]) == (1, 100) and t["log"] == []
    assert t["reveal"] == {"round": 1, "secret": 40, "seat": 2, "log": [{"s": 2, "g": 40, "r": "hit"}]}
    assert logic.next_starter(t, 3) == 2


def test_third_round_won_ends_the_match():
    s = logic.new_state(2)
    s["wins"]["1"] = 2
    out = logic.apply(s, 7, 1, 7)
    assert out["result"] == 1 and not out["newround"]


def test_computers_guess_inside_the_range():
    rng = random.Random(1)
    s = logic.new_state(2) | {"lo": 21, "hi": 49}
    for level in logic.LEVELS:
        for _ in range(200):
            assert 21 <= logic.bot_guess(s, level, rng) <= 49
    assert logic.bot_guess(s, "hard", rng) == 35


def test_hard_computer_cracks_it_within_seven_guesses():
    rng = random.Random(2)
    for secret in range(1, 101):
        s, n = logic.new_state(2), 0
        while True:
            n += 1
            out = logic.apply(s, secret, 1, logic.bot_guess(s, "hard", rng))
            if out["newround"]:
                break
            s = out["state"]
        assert n <= 7
