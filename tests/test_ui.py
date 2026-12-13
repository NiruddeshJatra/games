import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from dots import logic as L  # noqa: E402
from dots import paper  # noqa: E402
from dots.ui import INK, box_rect, dot_pos, edge_at, edge_ends  # noqa: E402


def setup_module():
    pg.init()
    pg.display.set_mode((1, 1))


@pytest.mark.parametrize("n", [4, 5, 6])
def test_tapping_a_line_picks_it(n):
    for e in range(L.edge_count(n)):
        (x1, y1), (x2, y2) = edge_ends(e, n)
        assert edge_at(((x1 + x2) // 2, (y1 + y2) // 2), n) == e


@pytest.mark.parametrize("n", [4, 5, 6])
def test_box_middle_and_far_away_pick_nothing(n):
    for b in range(n * n):
        assert edge_at(box_rect(b, n).center, n) is None
    assert edge_at((5, 5), n) is None


def test_edge_ends_are_dots():
    n = 5
    dots = {dot_pos(r, c, n) for r in range(n + 1) for c in range(n + 1)}
    for e in range(L.edge_count(n)):
        assert set(edge_ends(e, n)) <= dots


def far(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) > 60


def test_paper_not_brown():
    page = paper.background()
    for xy in ((2, 2), (597, 797), (300, 400)):
        c = page.get_at(xy)[:3]
        assert far(c, (120, 80, 46)) and sum(c) > 600, c


def test_inks_and_icon():
    assert set(INK) == set(L.INKS)
    assert paper.icon(64).get_size() == (64, 64)
