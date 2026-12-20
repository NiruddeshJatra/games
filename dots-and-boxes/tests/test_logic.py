import random

import pytest

from dots import logic as L
from dots import logic


def blank(n):
    return [""] * L.edge_count(n), [""] * (n * n)


def test_counts():
    assert L.SIZES == {2: 4, 3: 5, 4: 6}
    assert [L.edge_count(n) for n in (4, 5, 6)] == [40, 60, 84]


def test_boxes_of():
    n = 4
    assert L.boxes_of(0, n) == [0]                       # top edge of the board
    assert L.boxes_of(n + 1, n) == [1, 5]                # horizontal line between rows 0 and 1
    assert L.boxes_of(n * (n + 1), n) == [0]             # left edge of the board
    assert L.boxes_of(n * (n + 1) + 1, n) == [0, 1]      # vertical line between boxes 0 and 1


def test_sides_round_trip():
    for n in (4, 5, 6):
        for b in range(n * n):
            assert all(b in L.boxes_of(e, n) for e in L.sides(b, n))


def test_apply_takes_zero_one_or_two_boxes():
    n = 4
    lines, boxes = blank(n)
    for e in (0, 4, 20, 1, 5, 22):
        assert L.apply(lines, boxes, e, "blue", n) == 0
    assert L.apply(lines, boxes, 21, "red", n) == 2
    assert boxes[:2] == ["red", "red"]
    for e in (L.sides(15, n)[:3]):
        L.apply(lines, boxes, e, "blue", n)
    assert L.apply(lines, boxes, L.sides(15, n)[3], "blue", n) == 1


def test_medium_takes_a_free_box():
    n = 4
    lines, boxes = blank(n)
    for e in L.sides(6, n)[:3]:
        L.apply(lines, boxes, e, "blue", n)
    assert L.choose_edge(lines, boxes, n, "medium", random.Random(1)) == L.sides(6, n)[3]


def test_medium_never_offers_a_third_side_when_safe():
    n = 4
    rng = random.Random(3)
    for _ in range(50):
        lines, boxes = blank(n)
        for e in rng.sample(range(L.edge_count(n)), 8):
            if L.apply(lines, boxes, e, "blue", n) == 0 and any(L.drawn(lines, b, n) == 3 for b in range(n * n)):
                lines[e] = ""                            # keep the board free of 3-sided boxes
        safe = [e for e in L.free(lines) if all(L.drawn(lines, b, n) < 2 for b in L.boxes_of(e, n))]
        if safe:
            e = L.choose_edge(lines, boxes, n, "medium", rng)
            assert all(L.drawn(lines, b, n) < 2 for b in L.boxes_of(e, n))


def test_hard_gives_the_shortest_chain():
    # Every box gets exactly two sides, so any line gives something away.
    # Rows 0 and 1 join at the right into one chain of 8; rows 2 and 3 are chains of 4.
    n = 4
    lines, boxes = blank(n)
    v = lambda r, c: n * (n + 1) + r * (n + 1) + c
    for e in range(n * (n + 1)):
        if e != n + 3:                       # leave the line between boxes 3 and 7 open
            L.apply(lines, boxes, e, "blue", n)
    L.apply(lines, boxes, v(0, n), "blue", n)
    L.apply(lines, boxes, v(1, n), "blue", n)
    assert all(L.drawn(lines, b, n) == 2 for b in range(n * n))
    e = L.choose_edge(lines, boxes, n, "hard", random.Random(0))
    assert set(L.boxes_of(e, n)) <= set(range(8, 16)), "hard opens a chain of 4, not the 8"


@pytest.mark.parametrize("level", L.LEVELS)
def test_every_level_picks_a_free_edge(level):
    for seed in range(200):
        rng = random.Random(seed)
        n = rng.choice((4, 5, 6))
        lines, boxes = blank(n)
        for e in rng.sample(range(L.edge_count(n)), rng.randrange(L.edge_count(n))):
            L.apply(lines, boxes, e, "red", n)
        if L.free(lines):
            assert lines[L.choose_edge(lines, boxes, n, level, rng)] == ""


# ---- the stronger computer (hard), the timeout line and misère

def _page(cut, drawn_lines, n=4):
    """A page with `cut` boxes cut out and `drawn_lines` drawn in red."""
    boxes = [logic.BLOCK if b in cut else "" for b in range(n * n)]
    lines = [logic.BLOCK if all(boxes[b] == logic.BLOCK for b in logic.boxes_of(e, n)) else ""
             for e in range(logic.edge_count(n))]
    for e in drawn_lines:
        assert lines[e] == ""
        lines[e] = "red"
    return lines, boxes


ROW0_DOMINO = (0, 20, 4, 1, 5)            # box 0 has three sides; box 1 has top and bottom
ROW2_CHAIN4 = (8, 9, 10, 11, 12, 13, 14, 15)   # boxes 8-11: tops and bottoms, both ends open


def test_a_cut_box_is_never_finished_by_its_one_live_side():
    lines, boxes = _page({1}, ())
    for e in (0, 20, 4):
        logic.apply(lines, boxes, e, "blue", 4)
    assert logic.apply(lines, boxes, 21, "blue", 4) == 1      # box 0 only, box 1 is cut
    assert boxes[1] == logic.BLOCK


def test_hard_leaves_the_last_two_when_a_long_chain_is_still_to_come():
    lines, boxes = _page({2, 3, 4, 5, 6, 7, 12, 13, 14, 15}, ROW0_DOMINO + ROW2_CHAIN4)
    assert logic.choose_edge(lines, boxes, 4, "hard", random.Random(1)) == 22


def test_hard_takes_the_whole_chain_when_nothing_long_is_left():
    lines, boxes = _page({2, 3, 4, 5, 6, 7, 10, 11, 12, 13, 14, 15}, ROW0_DOMINO + (8, 9, 12, 13))
    assert logic.choose_edge(lines, boxes, 4, "hard", random.Random(1)) == 21


def test_hard_opens_the_chain_that_gives_away_least():
    lines, boxes = _page({2, 3, 4, 5, 6, 7, 12, 13, 14, 15}, (0, 4, 1, 5) + ROW2_CHAIN4)
    assert logic.handout(lines, boxes, 4, 20) == 2 and logic.handout(lines, boxes, 4, 30) == 4
    for seed in range(5):
        assert logic.choose_edge(lines, boxes, 4, "hard", random.Random(seed)) in (20, 21, 22)


def test_the_timeout_line_is_legal_even_with_no_safe_lines():
    lines, boxes = _page({2, 3, 4, 5, 6, 7, 12, 13, 14, 15}, (0, 4, 1, 5) + ROW2_CHAIN4)
    for seed in range(5):
        assert logic.auto_edge(lines, boxes, 4, random.Random(seed)) in (20, 21, 22)
    lines, boxes = _page({2, 3, 4, 5, 6, 7, 12, 13, 14, 15}, ROW0_DOMINO + ROW2_CHAIN4)
    assert logic.auto_edge(lines, boxes, 4, random.Random(1)) == 21     # a box is there: take it


def test_misere_computer_does_not_take_a_box_when_it_can_help_it():
    lines, boxes = _page({2, 3, 4, 5, 6, 7, 12, 13, 14, 15}, ROW0_DOMINO + ROW2_CHAIN4)
    for level in ("medium", "hard"):
        assert logic.choose_edge(lines, boxes, 4, level, random.Random(2), misere=True) != 21
