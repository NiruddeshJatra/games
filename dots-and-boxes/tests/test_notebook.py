"""Notebook: the level shapes, gold boxes, inked lines, and stars."""
import random

from dots import logic, notebook


def test_ten_levels_with_names_and_shapes():
    assert len(notebook.LEVELS) == 10
    for level in notebook.LEVELS:
        n = level["n"]
        assert level["name"] and level["about"] and level["teacher"] in logic.LEVELS and 3 <= n <= 6
        for b in (*level["holes"], *level["gold"]):
            assert 0 <= b < n * n
        assert not set(level["holes"]) & set(level["gold"])


def test_holes_take_their_outside_edges_out_of_play():
    lines, boxes = notebook.setup({"n": 3, "holes": (4,), "gold": (), "inked": ()})
    assert boxes[4] == logic.BLOCK
    # every side of the middle box still borders a real box, so all its edges stay
    assert all(not lines[e] for e in logic.sides(4, 3))
    lines, boxes = notebook.setup({"n": 3, "holes": (0,), "gold": (), "inked": ()})
    top, _, left, _ = logic.sides(0, 3)
    assert lines[top] == lines[left] == logic.BLOCK      # bordering only the hole: gone
    assert not lines[logic.sides(0, 3)[1]]               # shared with box 3: stays


def test_a_hole_is_never_taken_and_never_scored():
    level = {"n": 3, "holes": (0,), "gold": (), "inked": ()}
    lines, boxes = notebook.setup(level)
    _, bottom, _, right = logic.sides(0, 3)
    logic.apply(lines, boxes, bottom, "blue", 3)
    assert logic.apply(lines, boxes, right, "blue", 3) == 0 and boxes[0] == logic.BLOCK
    assert notebook.points(boxes, "blue", level) == 0


def test_gold_boxes_are_worth_two():
    level = {"n": 3, "holes": (), "gold": (4,), "inked": ()}
    boxes = ["blue"] * 9
    assert notebook.points(boxes, "blue", level) == 10
    assert notebook.total(level) == 10


def test_inked_lines_start_drawn():
    level = {"n": 3, "holes": (), "gold": (), "inked": (0, 1)}
    lines, _ = notebook.setup(level)
    assert lines[0] == lines[1] == logic.INKED and lines.count("") == len(lines) - 2


def test_the_computer_never_draws_a_hole_edge_and_finishes_holey_boards():
    rng = random.Random(4)
    for level in notebook.LEVELS:
        n = level["n"]
        lines, boxes = notebook.setup(level)
        mark = "blue"
        while not all(boxes):
            e = logic.choose_edge(lines, boxes, n, level["teacher"], rng)
            assert not lines[e]
            if not logic.apply(lines, boxes, e, mark, n):
                mark = "red" if mark == "blue" else "blue"
        assert boxes.count(logic.BLOCK) == len(level["holes"])


def test_stars_by_share_of_the_points():
    level = {"n": 4, "holes": (), "gold": (), "inked": ()}          # 16 points
    assert notebook.stars(8, 8, level) == 0                          # a tie clears nothing
    assert notebook.stars(9, 7, level) == 1
    assert notebook.stars(10, 6, level) == 2                         # 60% is 9.6: 10 needed
    assert notebook.stars(12, 4, level) == 3
    assert notebook.targets(level) == (10, 12)


def test_every_level_can_be_cleared_by_a_strong_player():
    for level in notebook.LEVELS:
        n, rng, wins = level["n"], random.Random(11), 0
        for game in range(20):
            lines, boxes = notebook.setup(level)
            mark = "blue" if game % 2 == 0 else "red"
            while not all(boxes):
                e = logic.choose_edge(lines, boxes, n, "hard" if mark == "blue" else level["teacher"], rng)
                if not logic.apply(lines, boxes, e, mark, n):
                    mark = "red" if mark == "blue" else "blue"
            wins += notebook.points(boxes, "blue", level) > notebook.points(boxes, "red", level)
        assert wins >= 4, level["name"]
