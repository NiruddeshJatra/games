"""The rules of the Safecracker Duel."""
import random

import pytest

from safe import duel


def started(a="7305", b="4812", best=3, cards=("sum", "high", "parity"), seed=1):
    d = duel.new_match(best, random.Random(seed))
    d["cards"] = list(cards)
    duel.hide(d, 1, a)
    duel.hide(d, 2, b)
    assert d["phase"] == "play" and d["turn"] == 1 and d["locked"] == []
    return d


def play(d, one, two, seed=1):
    duel.lock_in(d, 1, one)
    duel.lock_in(d, 2, two)
    return duel.settle(d, random.Random(seed))


def test_codes_have_four_different_digits_and_no_leading_zero():
    assert len(duel.CODES) == 4536
    d = duel.new_match(3, random.Random(1))
    for bad in ("0123", "1123", "123", "12a4", "", None):
        with pytest.raises(duel.Refused):
            duel.hide(d, 1, bad)


@pytest.mark.parametrize("code,guess,golds,silvers",
                         [("7305", "7305", 4, 0), ("7305", "5037", 0, 4), ("7305", "7350", 2, 2), ("7305", "1246", 0, 0)])
def test_hints(code, guess, golds, silvers):
    assert duel.hint(code, guess) == [golds, silvers]


def test_every_card():
    want = {"sum": "15", "even": "1", "big": "2", "high": "7", "low": "0", "spread": "7", "first": "10", "last": "5",
            "parity": "ooeo", "climb": "ddu", "outer": "9"}
    assert {k: duel.ask(k, "7305") for k in duel.CARDS} == want
    assert duel.ask("outer", "1892") == "-14"


def test_a_turn_is_kept_secret_until_both_are_in():
    d = started()
    duel.lock_in(d, 1, {"ask": "sum"})
    assert d["locked"] == [1] and d["tries"] == {"1": [], "2": []} and not duel.ready(d)
    with pytest.raises(duel.Refused):
        duel.lock_in(d, 1, {"guess": "1234"})
    duel.lock_in(d, 2, {"guess": "1350"})
    duel.settle(d, random.Random(1))
    assert d["tries"]["1"] == [{"t": 1, "k": "ask", "q": "sum"}]
    assert d["tries"]["2"] == [{"t": 1, "k": "guess", "g": "1350", "h": [1, 2]}]
    assert duel.mine(d, 1)["answers"] == {"0": "15"} and duel.mine(d, 2)["answers"] == {}
    assert d["left"] == {"1": 6, "2": 6} and d["asks"] == {"1": 1, "2": 0} and d["turn"] == 2
    assert "sum" not in d["cards"] and len(set(d["cards"])) == 3
    assert "secret" not in duel.public(d)


def test_refused_moves():
    d = started()
    for bad in ({"ask": "low"}, {"guess": "0123"}, {"guess": "1123"}, {}, {"ask": "sum", "trick": "steal"},
                {"guess": "1234", "trick": "move", "code": "7305"}, {"guess": "1234", "trick": "move", "code": "7733"}):
        with pytest.raises(duel.Refused):
            duel.lock_in(d, 1, bad)
    d["asks"]["1"] = 3
    with pytest.raises(duel.Refused):
        duel.lock_in(d, 1, {"ask": "sum"})


def test_cracking_wins_the_round_and_the_next_one_begins():
    d = started()
    out = play(d, {"guess": "4812"}, {"guess": "1234"})
    assert out == {"round": 1} and d["wins"] == {"1": 1, "2": 0} and d["round"] == 2 and d["phase"] == "hide"
    r = d["reveal"]
    assert r["codes"] == {"1": "7305", "2": "4812"} and r["winner"] == 1 and r["why"] == "crack"
    assert d["rounds"][-1]["w"] == 1 and d["tries"] == {"1": [], "2": []} and d["left"] == {"1": 7, "2": 7}
    duel.hide(d, 1, "1234")
    duel.hide(d, 2, "5678")
    assert play(d, {"guess": "5678"}, {"guess": "9876"}) == {"round": 1, "match": 1}


def test_same_turn_crack_goes_to_fewer_questions():
    d = started()
    d["asks"] = {"1": 2, "2": 1}
    assert play(d, {"guess": "4812"}, {"guess": "7305"}) == {"round": 2} and d["reveal"]["why"] == "asks"
    d = started()
    assert play(d, {"guess": "4812"}, {"guess": "7305"}) == {"round": 0} and d["reveal"]["why"] == "level"


def test_a_level_crack_goes_to_whoever_was_closer_before():
    d = started()
    play(d, {"guess": "4821"}, {"guess": "1246"})            # 1 knows far more than 2
    play(d, {"guess": "9876"}, {"guess": "9841"})
    assert play(d, {"guess": "4812"}, {"guess": "7305"}) == {"round": 1} and d["reveal"]["why"] == "closer"


def test_out_of_moves_fewer_codes_left_wins():
    d = started()
    d["left"] = {"1": 1, "2": 1}
    assert play(d, {"guess": "4821"}, {"guess": "4896"}) == {"round": 1}
    assert d["reveal"]["why"] == "left" and d["reveal"]["left"]["1"] < d["reveal"]["left"]["2"]


def test_a_match_is_drawn_after_best_plus_two_level_rounds():
    d = started(best=1)
    for k in range(3):
        out = play(d, {"guess": d["secret"]["codes"]["2"]}, {"guess": d["secret"]["codes"]["1"]})
        if k < 2:
            assert out == {"round": 0}
            duel.hide(d, 1, "1234")
            duel.hide(d, 2, "5678")
    assert out == {"round": 0, "match": 0}


# ---------------------------------------------------------------- tricks

def test_a_fake_hint_is_wrong_fits_what_was_shown_and_can_be_called():
    d = started()
    play(d, {"guess": "1234"}, {"guess": "7189"})
    play(d, {"guess": "5678", "trick": "fake"}, {"guess": "7346"})
    shown, true = d["tries"]["2"][1]["h"], duel.hint("7305", "7346")
    assert shown != true and shown != [4, 0] and abs(shown[0] - true[0]) + abs(shown[1] - true[1]) <= 2
    assert duel.fitting(duel.clues(d, 2))                    # nothing looks wrong yet
    assert "trick" not in str(duel.public(d)) and duel.mine(d, 1)["trick"]["k"] == "fake"
    assert duel.mine(d, 2)["trick"] is None
    with pytest.raises(duel.Refused):
        duel.lock_in(d, 1, {"guess": "9876", "trick": "fake"})
    assert duel.liar(d, 2, 1) is True
    assert d["tries"]["2"][1]["h"] == true and d["tries"]["2"][1]["was"] == shown and d["left"]["2"] == 5
    assert d["liar"] == {"2": {"i": 1, "right": True}}
    with pytest.raises(duel.Refused):
        duel.liar(d, 2, 0)


def test_a_wrong_liar_call_costs_a_move():
    d = started()
    play(d, {"guess": "1234"}, {"guess": "7189"})
    assert duel.liar(d, 1, 0) is False and d["left"]["1"] == 5
    d["left"] = {"1": 1, "2": 2}
    d["liar"] = {}
    duel.liar(d, 1, 0)
    assert d["left"]["1"] == 0
    duel.lock_in(d, 2, {"guess": "1234"})
    assert duel.ready(d)                                     # nobody waits for a player with no moves
    duel.settle(d, random.Random(1))
    assert len(d["tries"]["1"]) == 1 and d["left"] == {"1": 0, "2": 1}


def test_the_last_move_lost_to_a_wrong_call_ends_the_round():
    d = started()
    play(d, {"guess": "1234"}, {"guess": "7189"})
    d["left"] = {"1": 1, "2": 0}
    duel.liar(d, 1, 0)
    assert duel.ready(d) and "round" in duel.settle(d, random.Random(1))


def test_a_fake_waits_for_a_guess_and_cannot_hide_a_crack():
    d = started()
    play(d, {"guess": "1234", "trick": "fake"}, {"ask": "sum"})
    assert duel.mine(d, 1)["trick"] == {"k": "fake", "t": 1, "i": None}
    assert play(d, {"guess": "1235"}, {"guess": "7305"}) == {"round": 2}


def test_a_fake_nobody_would_believe_is_given_back():
    d = started()
    d["tries"]["2"] = [{"t": 1, "k": "guess", "g": g, "h": duel.hint("7305", g)} for g in ("7350", "7035", "3705", "7304")]
    d["left"]["2"] = 4
    assert duel.fitting(duel.clues(d, 2)) == ["7305"]
    play(d, {"guess": "1234", "trick": "fake"}, {"guess": "7315"})
    assert d["tries"]["2"][-1]["h"] == duel.hint("7305", "7315") and duel.mine(d, 1)["trick"] is None


def test_moving_the_lock_must_fit_and_dodges_this_turns_guess():
    d = started()
    play(d, {"guess": "1234"}, {"guess": "7189"})            # 7305 gave one gold
    with pytest.raises(duel.Refused):
        duel.lock_in(d, 1, {"guess": "1234", "trick": "move", "code": "9305"})
    options = duel.other_codes(d, 1)
    assert "7346" in options and "7305" not in options
    out = play(d, {"guess": "1235", "trick": "move", "code": "7346"}, {"guess": "7305"})
    assert out == {} and d["tries"]["2"][1]["h"] == duel.hint("7346", "7305") and duel.mine(d, 1)["code"] == "7346"
    play(d, {"guess": "4812"}, {"guess": "9876"})
    assert d["reveal"]["tricks"]["1"] == {"k": "move", "t": 2, "from": "7305"}


def test_time_up():
    d = duel.new_match(3, random.Random(1))
    duel.hide(d, 1, "7305")
    assert duel.time_up(d, random.Random(1)) == [] and d["phase"] == "play"
    assert d["secret"]["codes"]["2"] in duel.CODES
    for k in range(3):
        duel.lock_in(d, 1, {"guess": "1234"})
        out = duel.time_up(d, random.Random(1))
        assert out == ([2] if k == 2 else [])
        duel.settle(d, random.Random(1))
    assert [t["k"] for t in d["tries"]["2"]] == ["miss"] * 3 and d["left"]["2"] == 4


def test_a_move_clears_missed_turns():
    d = started()
    duel.time_up(d, random.Random(1))
    duel.settle(d, random.Random(1))
    play(d, {"guess": "1234"}, {"guess": "1234"})
    assert d["miss"] == {"1": 0, "2": 0}
