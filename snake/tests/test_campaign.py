"""The solo campaign: wall layouts, the speed ramp, bonus food and stars."""
import random
from collections import deque

import pytest

from lcd import campaign, logic


def _reachable(level):
    walls = campaign.walls(level)
    free = {(x, y) for x in range(logic.SIZE) for y in range(logic.SIZE)} - walls
    start = tuple(logic.STARTS[0][0])
    seen, todo = {start}, deque([start])
    while todo:
        x, y = todo.popleft()
        for dx, dy in logic.DIRS:
            c = (x + dx, y + dy)
            if c in free and c not in seen:
                seen.add(c)
                todo.append(c)
    return seen, free


def test_ten_levels_each_with_a_goal_that_grows_and_a_par_time():
    assert len(campaign.LEVELS) == 10
    goals = [campaign.LEVELS[k]["goal"] for k in range(10)]
    assert goals == sorted(goals) and goals[0] >= 10
    assert all(campaign.LEVELS[k]["par"] > 0 and campaign.LEVELS[k]["name"] for k in range(10))
    assert campaign.walls(0) == set()                      # the first one is an open box


@pytest.mark.parametrize("level", range(10))
def test_every_layout_is_fair(level):
    walls = campaign.walls(level)
    assert all(0 <= x < logic.SIZE and 0 <= y < logic.SIZE for x, y in walls)
    hx, hy = logic.STARTS[0][0]
    assert not {(x, hy) for x in range(hx - 3, hx + 8)} & walls     # the start and the road ahead are clear
    seen, free = _reachable(level)
    assert seen == free                                    # no walled-off pocket food could land in
    assert len(free) >= 500


def test_layouts_get_busier():
    counts = [len(campaign.walls(k)) for k in range(10)]
    assert counts[0] == 0 and counts[-1] > counts[1]


def test_speed_steps_up_every_five_foods_and_stops_at_a_floor():
    ticks = [campaign.tick(n) for n in range(40)]
    assert ticks[0] == ticks[4] > ticks[5] == ticks[9] > ticks[10]
    assert min(ticks) == campaign.MIN_TICK and ticks[-1] == campaign.MIN_TICK


@pytest.mark.parametrize("cleared, time, shown, got, expect", [
    (False, 10, 1, 1, 0),
    (True, 999, 1, 1, 1),
    (True, 10, 2, 1, 2),
    (True, 10, 2, 2, 3),
])
def test_stars(cleared, time, shown, got, expect):
    assert campaign.stars(cleared, time, 60, shown, got) == expect


def test_walls_kill_and_food_never_lands_on_them():
    rng = random.Random(4)
    state = logic.new_game(1, rng, walls=[[9, 7]])
    assert [9, 7] not in state["food"]
    for _ in range(200):
        state["food"] = []
        logic.add_food(state, rng)
        assert [9, 7] not in state["food"]
    assert logic.step(state, rng) == []                    # head 7 -> 8
    assert logic.step(state, rng) == ["1"]                 # 8 -> 9: the wall


def test_computer_snakes_steer_around_walls():
    state = logic.new_game(1, random.Random(1), walls=[[8, 7]])
    assert logic.bot_dir(state, "1", "hard") != [1, 0]


def _feed(run, rng):
    """Put food right in front of the snake and play one step."""
    s = run.state["snakes"]["1"]
    hx, hy = s["body"][0]
    run.state["food"] = [[hx + s["dir"][0], hy + s["dir"][1]]]
    return run.update(campaign.tick(run.eaten), rng)


def test_a_run_counts_food_and_clears_at_the_goal():
    rng = random.Random(2)
    run = campaign.Run(0, rng)
    goal = campaign.LEVELS[0]["goal"]
    events = []
    for k in range(goal):
        run.state["snakes"]["1"]["body"] = [[5, 15], [4, 15], [3, 15]]      # keep it on open ground
        run.state["snakes"]["1"]["dir"] = run.state["snakes"]["1"]["next"] = [1, 0]
        events = _feed(run, rng)
        if k < goal - 1:
            assert "clear" not in events
    assert "eat" in events and "clear" in events and run.done == "clear" and run.eaten == goal


def test_a_crash_ends_the_run():
    rng = random.Random(3)
    run = campaign.Run(0, rng)
    run.state["snakes"]["1"]["body"] = [[29, 15], [28, 15], [27, 15]]
    run.state["snakes"]["1"]["dir"] = run.state["snakes"]["1"]["next"] = [1, 0]
    run.state["food"] = [[0, 0]]
    assert "crash" in run.update(1.0, rng) and run.done == "crash"
    assert run.update(1.0, rng) == []                      # nothing moves after the end


def test_bonus_food_comes_every_seventh_bite_and_goes_after_a_while():
    rng = random.Random(5)
    run = campaign.Run(0, rng)
    for _ in range(campaign.BONUS_EVERY):
        run.state["snakes"]["1"]["body"] = [[5, 15], [4, 15], [3, 15]]
        run.state["snakes"]["1"]["dir"] = run.state["snakes"]["1"]["next"] = [1, 0]
        _feed(run, rng)
    assert run.bonus is not None and run.bonus_shown == 1
    assert run.bonus not in run.state["food"]
    run.state["snakes"]["1"]["body"] = [[5, 2], [4, 2], [3, 2]]
    run.state["food"] = [[0, 29]]
    run.bonus = [20, 25]
    left = campaign.BONUS_TIME + 0.05
    while left > 0:                                        # steer clear of edges while the bonus fades
        logic.turn(run.state, "1", logic.bot_dir(run.state, "1", "hard"))
        run.update(0.05, rng)
        left -= 0.05
    assert run.done is None
    assert run.bonus is None and run.bonus_got == 0


def test_eating_the_bonus_counts_but_does_not_grow_the_snake():
    rng = random.Random(6)
    run = campaign.Run(0, rng)
    s = run.state["snakes"]["1"]
    s["body"] = [[5, 15], [4, 15], [3, 15]]
    s["dir"] = s["next"] = [1, 0]
    run.state["food"] = [[0, 0]]
    run.bonus, run.bonus_left, run.bonus_shown = [6, 15], campaign.BONUS_TIME, 1
    events = run.update(campaign.tick(0), rng)
    assert "bonus" in events and run.bonus_got == 1 and run.bonus is None
    assert len(s["body"]) == 3 and s["grow"] == 0


def test_stars_for_a_finished_run():
    rng = random.Random(7)
    run = campaign.Run(0, rng)
    run.done, run.elapsed, run.bonus_shown, run.bonus_got = "clear", 1.0, 1, 1
    assert run.stars() == 3
    run.done = "crash"
    assert run.stars() == 0


def _feed_open(run, rng):
    s = run.state["snakes"]["1"]
    s["body"] = [[5, 15], [4, 15], [3, 15]] + s["body"][3:]
    s["dir"] = s["next"] = [1, 0]
    return _feed(run, rng)


def test_a_shrink_pill_comes_every_fifth_bite_from_level_four():
    for level, expect in ((2, False), (3, True)):
        rng = random.Random(8)
        run = campaign.Run(level, rng)
        for _ in range(5):
            _feed_open(run, rng)
        assert (run.pill is not None) is expect
    assert run.pill not in run.state["food"] and tuple(run.pill) not in logic.walls(run.state)


def test_the_pill_cuts_three_off_the_tail_but_never_below_three():
    rng = random.Random(9)
    run = campaign.Run(3, rng)
    s = run.state["snakes"]["1"]
    s["body"] = [[5, 15]] + [[4 - k, 15] for k in range(3)] + [[1, 16 + k] for k in range(3)]   # 7 long
    s["dir"] = s["next"] = [1, 0]
    run.state["food"] = [[0, 0]]
    run.pill, run.pill_left = [6, 15], campaign.PILL_TIME
    events = run.update(campaign.tick(0), rng)
    assert "shrink" in events and len(s["body"]) == 4 and run.pill is None
    s["body"] = [[6, 15], [5, 15], [4, 15]]
    run.pill, run.pill_left = [7, 15], campaign.PILL_TIME
    run.update(campaign.tick(0), rng)
    assert len(s["body"]) == 3


def test_the_pill_fades():
    rng = random.Random(10)
    run = campaign.Run(3, rng)
    run.pill, run.pill_left = [20, 20], 0.05
    run.update(0.06, rng)
    assert run.pill is None
