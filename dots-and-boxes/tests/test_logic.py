import random

import pytest

from dots import logic as L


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
    assert sorted(len(c) for c in L.chains(lines, n)) == [4, 4, 8]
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
