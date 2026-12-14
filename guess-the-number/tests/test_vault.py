"""The vault: ten safes to crack alone, each with fewer tries or a twist."""
import random
import statistics

from safe import vault


def test_ten_safes_on_the_dial():
    assert len(vault.LEVELS) == 10
    for level in vault.LEVELS:
        assert level["name"] and level["about"]
        assert 10 <= level["hi"] <= 100 and level["tries"] >= level["par"] >= 2


def test_hints_narrow_the_range_and_count_tries():
    level = vault.make("t", "t", hi=20, tries=5, par=3)
    run = vault.new_run(level, random.Random(1), secret=13)
    assert vault.guess(run, level, 10, random.Random(1)) == "up"
    assert (run["lo"], run["hi"], run["used"]) == (11, 20, 1)
    assert vault.guess(run, level, 15, random.Random(1)) == "down"
    assert (run["lo"], run["hi"]) == (11, 14)
    assert vault.guess(run, level, 13, random.Random(1)) == "hit"
    assert run["used"] == 3 and run["cracked"] and vault.over(run, level)


def test_running_out_of_tries_ends_the_run():
    level = vault.make("t", "t", hi=10, tries=2, par=2)
    run = vault.new_run(level, random.Random(1), secret=7)
    vault.guess(run, level, 1, random.Random(1))
    assert not vault.over(run, level)
    vault.guess(run, level, 2, random.Random(1))
    assert vault.over(run, level) and not run["cracked"]


def test_a_moving_number_stays_inside_the_widened_range():
    level = vault.make("t", "t", hi=50, tries=40, par=9, moves=1)
    rng = random.Random(3)
    for seed in range(40):
        run = vault.new_run(level, random.Random(seed))
        for g in (25, 12, 40, 30, 5, 48):
            if vault.guess(run, level, g, rng) == "hit":
                break
            assert run["moved"]
            assert 1 <= run["lo"] <= run["secret"] <= run["hi"] <= 50


def test_a_slow_guess_uses_a_try():
    level = vault.make("t", "t", hi=10, tries=3, par=2, clock=5)
    run = vault.new_run(level, random.Random(1), secret=4)
    vault.too_slow(run, level, random.Random(1))
    assert run["used"] == 1 and (run["lo"], run["hi"]) == (1, 10)


def test_stars_by_tries_used():
    level = vault.make("t", "t", hi=100, tries=9, par=6)
    assert vault.stars(6, level) == 3
    assert vault.stars(8, level) == 2
    assert vault.stars(9, level) == 1


def halving(run, level, rng):
    while not vault.over(run, level):
        vault.guess(run, level, (run["lo"] + run["hi"]) // 2, rng)
    return run


def test_careful_halving_cracks_every_safe_and_often_makes_par():
    for level in vault.LEVELS:
        rng, used, cracked = random.Random(5), [], 0
        for seed in range(200):
            run = halving(vault.new_run(level, random.Random(seed)), level, rng)
            cracked += run["cracked"]
            used.append(run["used"])
        assert cracked >= 190, level["name"]
        assert statistics.median(used) <= level["par"], level["name"]
