"""On the web, the tap that started the game must not also press a menu button."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from tictactoe import game, store  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    a = game.App()
    a.clicks = []
    monkeypatch.setattr(a, "click", lambda pos: a.clicks.append(pos))
    return a


def tap(app):
    app.handle(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=(300, 300)))


def test_start_tap_in_the_first_moment_is_ignored_once(app):
    app.first_tap = game.START_TAP
    app.update(0.1)
    tap(app)
    assert app.clicks == []
    tap(app)
    assert len(app.clicks) == 1


def test_later_first_click_counts(app):
    app.first_tap = game.START_TAP      # the tap came during loading: no start tap will arrive
    app.update(game.START_TAP + 0.5)
    tap(app)
    assert len(app.clicks) == 1
