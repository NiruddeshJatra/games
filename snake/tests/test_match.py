"""Whole rounds against computer snakes, run without a window."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from lcd import game, logic, store  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    return game.App()


@pytest.mark.parametrize("players", [2])        # vs computer is one-on-one
def test_a_round_ends_with_a_result_and_is_recorded(app, players):
    app.players = players
    app.start("cpu", "medium")
    m = app.match
    for _ in range(30 * 400):
        if m.phase == "play":
            app.steer(logic.bot_dir(m.state, "1", "hard"))
        app.update(1 / 30)
        if m.phase == "over":
            break
    app.draw()
    assert m.phase == "over" and m.result in range(0, players + 1)
    assert sum(app.data["record"]["medium"].values()) == 1


def test_nothing_moves_during_the_countdown(app):
    app.start("cpu", "easy")
    m = app.match
    head = list(m.state["snakes"]["1"]["body"][0])
    for _ in range(60):
        app.update(1 / 30)
    assert m.phase == "count" and m.state["snakes"]["1"]["body"][0] == head


def test_arrow_keys_and_swipes_steer(app):
    app.start("cpu", "easy")
    m = app.match
    app.key(pg.K_UP)
    assert m.state["snakes"]["1"]["next"] == [0, -1]
    app.click((300, 400))
    app.pointer((300, 460))                                 # swipe down
    assert m.state["snakes"]["1"]["next"] == [0, 1]
    app.pointer((240, 460))                                 # swipe left: straight back, ignored
    assert m.state["snakes"]["1"]["next"] == [0, 1]


def test_time_up_ends_the_round(app):
    app.start("cpu", "hard")
    m = app.match
    m.phase, m.clock = "play", 0.05
    for _ in range(10):
        app.update(1 / 30)
    assert m.phase == "over"


def test_vs_computer_is_always_two_players(app):
    app.players = 4                      # the count picked for online play
    app.go("levels")
    assert not any("players" in b.label or "snakes" in b.label for b in app.buttons)
    app.start("cpu", "easy")
    assert app.match.players == 2
