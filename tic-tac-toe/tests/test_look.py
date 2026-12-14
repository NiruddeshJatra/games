import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame as pg  # noqa: E402

from tictactoe import chalk  # noqa: E402

WOODS = [(120, 80, 46), (78, 50, 27), (156, 112, 70)]


def close(a, b, tol):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def setup_module():
    pg.init()
    pg.display.set_mode((1, 1))


def test_board_has_no_wood():
    b = chalk.blackboard()
    for pos in ((5, 5), (595, 795), (300, 795), (3, 400), (597, 400)):
        px = tuple(b.get_at(pos))[:3]
        assert close(px, chalk.SLATE, 40), (pos, px)
        assert not any(close(px, w, 20) for w in WOODS), (pos, px)


def test_icon_has_no_wood():
    """The old icon had a wooden rim; its rim is now slate or chalk."""
    icon = chalk.icon(64)
    for pos in ((4, 32), (32, 4), (59, 32), (32, 59)):
        px = tuple(icon.get_at(pos))[:3]
        assert not any(close(px, w, 30) for w in WOODS), (pos, px)


def test_backdrop_is_dark_slate():
    assert chalk.BACKDROP == (20, 28, 25)
    assert chalk.BLUE == (120, 180, 240)
