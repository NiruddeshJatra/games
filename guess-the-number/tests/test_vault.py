"""The vault: ten code locks to crack alone, with gold and silver hints."""
import random
import statistics

from safe import vault


def test_ten_locks():
    assert len(vault.LEVELS) == 10
    for level in vault.LEVELS:
        assert level["name"] and level["about"]
        assert 2 <= level["digits"] <= 5 and level["tries"] >= level["par"] >= 2


def test_gold_is_right_place_and_silver_is_right_digit_wrong_place():
    assert vault.score("1234", "1234") == (4, 0)
    assert vault.score("1234", "4321") == (0, 4)
    assert vault.score("1234", "1325") == (1, 2)
    assert vault.score("1122", "2211") == (0, 4)
    assert vault.score("1123", "1111") == (2, 0)       # a digit is counted once
    assert vault.score("5512", "1555") == (1, 2)


def test_codes_follow_the_lock_rules():
    rng = random.Random(1)
    for level in vault.LEVELS:
        for _ in range(50):
            code = vault.new_run(level, rng)["secret"]
            assert len(code) == level["digits"] and code[0] != "0" and code.isdigit()
            if not level["repeats"]:
                assert len(set(code)) == len(code)


def test_a_guess_is_logged_and_counted():
    level = vault.make("t", "t", digits=3, tries=4, par=3)
    run = vault.new_run(level, random.Random(1), secret="472")
    assert vault.guess(run, level, "427") == (1, 2)
    assert run["used"] == 1 and run["log"] == [("427", 1, 2)] and not vault.over(run, level)
    assert vault.guess(run, level, "472") == (3, 0)
    assert run["cracked"] and vault.over(run, level)


def test_running_out_of_tries_ends_the_run():
    level = vault.make("t", "t", digits=2, tries=2, par=2)
    run = vault.new_run(level, random.Random(1), secret="47")
    vault.guess(run, level, "12")
    vault.guess(run, level, "13")
    assert vault.over(run, level) and not run["cracked"]


def test_a_slow_guess_uses_a_try():
    level = vault.make("t", "t", digits=3, tries=3, par=2, clock=20)
    run = vault.new_run(level, random.Random(1), secret="472")
    vault.too_slow(run)
    assert run["used"] == 1 and run["log"] == [(None, 0, 0)]


def test_stars_by_tries_used():
    level = vault.make("t", "t", digits=4, tries=10, par=6)
    assert vault.stars(6, level) == 3
    assert vault.stars(8, level) == 2
    assert vault.stars(9, level) == 1


def careful(level, rng):
    """A careful player: always guesses a code that fits every hint so far."""
    pool = vault.codes(level)
    run = vault.new_run(level, rng)
    while not vault.over(run, level):
        g = rng.choice(pool)
        hint = vault.guess(run, level, g)
        pool = [c for c in pool if vault.score(c, g) == hint]
    return run


def test_a_careful_player_cracks_every_lock_and_often_makes_par():
    for level in vault.LEVELS:
        rng = random.Random(7)
        runs = [careful(level, rng) for _ in range(12)]
        assert sum(r["cracked"] for r in runs) >= 11, level["name"]
        assert statistics.median(r["used"] for r in runs) <= level["par"], level["name"]
