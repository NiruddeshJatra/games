import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from tictactoe import chalk  # noqa: E402
from tictactoe.ui import COLOR, Button, cell_at, cell_center, cell_size, grid_lines, mark_strokes  # noqa: E402


def setup_module():
    pg.init()
    pg.display.set_mode((1, 1))


@pytest.mark.parametrize("n", [3, 4, 5])
def test_cells_round_trip(n):
    for i in range(n * n):
        assert cell_at(cell_center(i, n), n) == i


def test_three_by_three_unchanged():
    assert cell_size(3) == 150
    assert cell_center(4) == (300, 415) and cell_at((300, 415)) == 4
    assert cell_at((10, 10)) is None


@pytest.mark.parametrize("n", [3, 4, 5])
def test_grid_lines(n):
    assert len(grid_lines(n)) == 2 * (n - 1)


def test_new_marks():
    rng = random.Random(1)
    assert len(mark_strokes("T", (100, 100), rng)) == 3
    assert len(mark_strokes("S", (100, 100), rng, scale=0.6)) == 4
    assert COLOR["T"] == chalk.PINK and COLOR["S"] == chalk.BLUE


def test_button_on_state():
    b = Button("3", (100, 100), lambda: None, size=(110, 48), on=True)
    assert b.on
