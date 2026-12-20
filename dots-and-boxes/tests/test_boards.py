import random
from datetime import date, timedelta

from dots import boards, logic
from dots.logic import BLOCK, INKED


def test_week_mode_follows_the_week_from_monday():
    monday = date(2026, 12, 21)
    expected = boards.WEEKLY[(monday - date(1970, 1, 5)).days // 7 % 7]
    assert {boards.week_mode(monday + timedelta(days=k)) for k in range(7)} == {expected}
    assert boards.week_mode(monday + timedelta(days=7)) != expected


def test_where_each_mode_is_open():
    week = boards.week_mode(date.today())
    assert boards.available(2, "quick", date.today()) == ("classic", week)
    assert "teams" in boards.available(4, "room")
    assert "teams" not in boards.available(2, "room") and "teams" not in boards.available(4, "cpu")
    assert "tools" in boards.available(2, "room") and "tools" in boards.available(2, "cpu")
    assert "mixed" not in boards.available(2, "cpu")
    for mode in boards.ORDER:
        assert mode in boards.HOW_TO and mode in boards.NAMES


def _mirror_box(b, n):
    return n * n - 1 - b


def test_gold_boards_have_mirrored_gold_boxes():
    for players, count in ((2, 4), (3, 4), (4, 6)):
        board = boards.make_board("gold", players, random.Random(players))
        n = board["n"]
        assert n == logic.SIZES[players] and len(board["gold"]) == count
        assert all(_mirror_box(b, n) in board["gold"] for b in board["gold"])


def test_shape_boards_cut_boxes_and_their_outside_lines():
    for seed in range(12):
        board = boards.make_board("shapes", 2, random.Random(seed))
        n, lines, boxes = board["n"], board["lines"], board["boxes"]
        assert n == 5 and board["shape"] in ("L", "frame", "cross", "hole")
        assert BLOCK in boxes and boxes.count("") >= 12
        for e in range(logic.edge_count(n)):
            cut = all(boxes[b] == BLOCK for b in logic.boxes_of(e, n))
            assert (lines[e] == BLOCK) == cut


def test_inked_boards_have_mirrored_lines_never_two_on_a_box():
    for players in (2, 3, 4):
        board = boards.make_board("inked", players, random.Random(7))
        n, lines = board["n"], board["lines"]
        inked = [e for e, x in enumerate(lines) if x == INKED]
        assert len(inked) == 2 * (n // 2 + 1)
        assert all(boards.mirror_edge(e, n) in inked for e in inked)
        for b in range(n * n):
            assert sum(lines[e] == INKED for e in logic.sides(b, n)) <= 1


def test_misere_and_blitz_rules():
    assert boards.make_board("misere", 2, random.Random(1))["misere"]
    assert not boards.make_board("classic", 2, random.Random(1))["misere"]
    assert boards.make_board("blitz", 2, random.Random(1))["clock"] == boards.BLITZ
    assert boards.make_board("classic", 3, random.Random(1))["clock"] == boards.CLOCK == 15


def test_points_count_gold_highlight_and_blueprints():
    boxes = ["blue", "blue", "red", boards.BLOT]
    assert boards.points(boxes, "blue", gold={0}, hl=set(), done_cards=[]) == 3
    assert boards.points(boxes, "blue", gold=set(), hl={1}, done_cards=["L"]) == 6
    assert boards.points(boxes, "red", gold=set(), hl=set(), done_cards=[]) == 1


def test_safe_lines_and_double_cross():
    n = 2
    lines, boxes = [""] * logic.edge_count(n), [""] * 4
    assert boards.safe_count(lines, boxes, n) == logic.edge_count(n)
    # boxes 0 and 1 share one open line; every other side of both is drawn
    shared = n * (n + 1) + 1
    for b in (0, 1):
        for e in logic.sides(b, n):
            if e != shared:
                lines[e] = "red"
    assert boards.double_cross(lines, boxes, n)
    lines[shared] = "red"
    assert not boards.double_cross(lines, boxes, n)


def test_early_finish_when_the_leader_cannot_be_caught():
    assert boards.settled({"a": 10, "b": 3}, 6, misere=False)
    assert not boards.settled({"a": 10, "b": 3}, 7, misere=False)
    assert boards.settled({"a": 2, "b": 9}, 6, misere=True)
    assert not boards.settled({"a": 2, "b": 9}, 7, misere=True)
    assert boards.remaining(["", "", "blue", ""], gold={0}, hl={1}, tools_left=1, cards_left=2) == 2 + 2 + 1 + 1 + 6


def test_blueprints_fit_in_any_rotation_and_deal_two_each():
    n = 4
    boxes = [""] * 16
    for r, c in ((1, 3), (2, 3), (3, 3), (3, 2)):        # an L, upright and mirrored
        boxes[r * n + c] = "blue"
    assert boards.fits(boxes, n, "blue", "L")
    assert not boards.fits(boxes, n, "blue", "O") and not boards.fits(boxes, n, "red", "L")
    hands = boards.deal(random.Random(3), 3)
    assert len(hands) == 3 and all(len(h) == 2 and h[0] != h[1] and set(h) <= set(boards.SHAPES) for h in hands)
    assert len(boards.SHAPES["O"]) == 1 and len(boards.SHAPES["I"]) == 2 and len(boards.SHAPES["L"]) == 8
