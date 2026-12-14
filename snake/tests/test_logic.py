import json
import random

from lcd import logic


def solo(state, seat):
    """Kill every snake but `seat`, for tests that drive one snake."""
    for k, s in state["snakes"].items():
        if k != seat:
            s["alive"] = False


def test_new_game_places_each_snake_apart_and_serialises():
    for players in (2, 3, 4):
        st = logic.new_game(players, random.Random(1))
        assert sorted(st["snakes"]) == [str(k) for k in range(1, players + 1)]
        cells = [tuple(c) for s in st["snakes"].values() for c in s["body"]]
        assert len(cells) == len(set(cells)) == players * logic.START_LEN
        assert len(st["food"]) == 1             # one food on the board, however many snakes
        assert json.loads(json.dumps(st)) == st


def test_a_snake_moves_and_grows_after_eating():
    st = logic.new_game(2, random.Random(1))
    solo(st, "1")
    s = st["snakes"]["1"]
    hx, hy = s["body"][0]
    dx, dy = s["dir"]
    st["food"] = [[hx + dx, hy + dy]]
    logic.step(st, random.Random(2))
    assert s["body"][0] == [hx + dx, hy + dy] and s["grow"] == logic.GROW
    n = len(s["body"])
    logic.step(st, random.Random(2))
    assert len(s["body"]) == n + 1 and len(st["food"]) == 1


def test_turning_back_on_yourself_is_ignored():
    st = logic.new_game(2, random.Random(1))
    s = st["snakes"]["1"]
    dx, dy = s["dir"]
    logic.turn(st, "1", [-dx, -dy])
    assert s["next"] == [dx, dy]
    logic.turn(st, "1", [dy, dx])
    assert s["next"] == [dy, dx]


def test_hitting_the_wall_kills():
    st = logic.new_game(2, random.Random(1))
    solo(st, "1")
    s = st["snakes"]["1"]
    s["body"] = [[0, 5], [1, 5], [2, 5]]
    s["dir"] = s["next"] = [-1, 0]
    logic.step(st, random.Random(1))
    assert not s["alive"]


def test_head_on_kills_both_and_last_alive_wins():
    st = logic.new_game(3, random.Random(1))
    a, b, c = (st["snakes"][k] for k in "123")
    a["body"], a["dir"], a["next"] = [[5, 5], [4, 5], [3, 5]], [1, 0], [1, 0]
    b["body"], b["dir"], b["next"] = [[7, 5], [8, 5], [9, 5]], [-1, 0], [-1, 0]
    c["body"], c["dir"], c["next"] = [[5, 15], [4, 15], [3, 15]], [1, 0], [1, 0]
    st["food"] = []
    logic.step(st, random.Random(1))
    assert not a["alive"] and not b["alive"] and c["alive"]
    assert logic.winner(st, time_up=False) == 3


def test_running_into_another_body_kills_only_the_runner():
    st = logic.new_game(2, random.Random(1))
    a, b = st["snakes"]["1"], st["snakes"]["2"]
    a["body"], a["dir"], a["next"] = [[5, 4], [4, 4], [3, 4]], [0, 1], [0, 1]
    b["body"], b["dir"], b["next"] = [[7, 5], [6, 5], [5, 5], [4, 5]], [1, 0], [1, 0]
    logic.step(st, random.Random(1))
    assert not a["alive"] and b["alive"]


def test_time_up_goes_to_the_longest_alive_or_a_draw():
    st = logic.new_game(2, random.Random(1))
    assert logic.winner(st, time_up=False) is None
    assert logic.winner(st, time_up=True) == 0
    st["snakes"]["2"]["body"].append([0, 0])
    assert logic.winner(st, time_up=True) == 2


def test_everyone_dead_at_once_is_a_draw():
    st = logic.new_game(2, random.Random(1))
    for s in st["snakes"].values():
        s["alive"] = False
    assert logic.winner(st, time_up=False) == 0


def test_computer_snakes_stay_alive_on_an_open_board():
    rng = random.Random(3)
    for level in ("medium", "hard"):
        st = logic.new_game(2, rng)
        for _ in range(150):
            for seat in st["snakes"]:
                logic.turn(st, seat, logic.bot_dir(st, seat, level, rng))
            logic.step(st, rng)
        alive = [s for s in st["snakes"].values() if s["alive"]]
        assert alive, level
        assert max(len(s["body"]) for s in st["snakes"].values()) > logic.START_LEN


def test_there_is_only_ever_one_food():
    st = logic.new_game(4, random.Random(3))
    rng = random.Random(4)
    for _ in range(400):
        for seat, s in st["snakes"].items():
            if s["alive"]:
                logic.turn(st, seat, logic.bot_dir(st, seat, "hard", rng))
        logic.step(st, rng)
        assert len(st["food"]) <= 1
        if not any(s["alive"] for s in st["snakes"].values()):
            break


def test_the_board_leaves_room_to_move():
    st = logic.new_game(4, random.Random(1))
    assert st["size"] >= 30
    heads = [s["body"][0] for s in st["snakes"].values()]
    for x, y in heads:                    # every snake starts well clear of the walls
        assert 6 <= x < st["size"] - 6 and 6 <= y < st["size"] - 6


def test_practice_board_wraps_round_the_edges():
    state = logic.new_game(1, random.Random(1), wrap=True)
    s = state["snakes"]["1"]
    s["body"] = [[29, 10], [28, 10], [27, 10]]
    s["dir"] = s["next"] = [1, 0]
    state["food"] = [[5, 5]]
    assert logic.step(state) == [] and s["body"][0] == [0, 10]
    s["body"] = [[4, 0], [4, 1], [4, 2]]
    s["dir"] = s["next"] = [0, -1]
    assert logic.step(state) == [] and s["body"][0] == [4, 29]


def test_walls_close_in_a_ring_at_a_time_after_a_minute():
    state = logic.new_game(2, random.Random(2))
    assert logic.close_in(state, logic.CLOSE_AFTER - 0.1) == [] and logic.walls(state) == set()
    logic.close_in(state, logic.CLOSE_AFTER)
    assert state["rings"] == 1 and (0, 0) in logic.walls(state) and (1, 1) not in logic.walls(state)
    logic.close_in(state, logic.CLOSE_AFTER + logic.CLOSE_EVERY)
    assert state["rings"] == 2 and (1, 1) in logic.walls(state)
    logic.close_in(state, 10_000)
    assert state["rings"] == logic.MAX_RINGS                 # a small middle always stays open
    assert len(logic.walls(state)) == logic.SIZE ** 2 - (logic.SIZE - 2 * logic.MAX_RINGS) ** 2


def test_a_closing_ring_crushes_a_head_on_it_and_moves_food_off_it():
    state = logic.new_game(2, random.Random(3))
    state["snakes"]["1"]["body"] = [[0, 10], [1, 10], [2, 10]]
    state["food"] = [[29, 29]]
    dead = logic.close_in(state, logic.CLOSE_AFTER)
    assert dead == ["1"] and not state["snakes"]["1"]["alive"] and state["snakes"]["2"]["alive"]
    assert state["food"] and all((x, y) not in logic.walls(state) for x, y in state["food"])
    assert logic.close_in(state, logic.CLOSE_AFTER) == []    # the same ring is not placed twice
