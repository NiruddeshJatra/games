"""Whole matches against the computer, run without a window."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from safe import game, logic, store  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    return game.App()


def type_number(app, n):
    for ch in str(n):
        app.press(ch)
    app.press("ok")


@pytest.mark.parametrize("players", [2])        # vs computer is one-on-one
def test_a_whole_match_ends_with_someone_on_three(app, players):
    app.players = players
    app.start("cpu", "hard")
    m = app.match
    for _ in range(6000):
        if m.phase == "play":
            type_number(app, logic.bot_guess(m.state, "hard"))
        elif m.phase == "cracked":
            app.new_round()
        app.update(1 / 30)
        app.draw()
        if m.phase == "over":
            break
    assert m.phase == "over"
    assert max(m.state["wins"].values()) == 3
    assert sum(app.data["record"]["hard"].values()) == 1


def test_a_guess_outside_the_range_is_refused_on_screen(app):
    app.start("cpu", "easy")
    m = app.match
    m.secret = 40
    while m.phase != "play":
        app.update(1 / 30)
    type_number(app, 50)
    while m.phase != "cpu":
        app.update(1 / 30)
    assert m.state["hi"] == 49
    m.phase = "play"
    type_number(app, 70)
    assert m.note == "it's between 1 and 49" and m.state["hi"] == 49


def test_keypad_ignores_numbers_over_100(app):
    app.start("cpu", "easy")
    m = app.match
    m.phase = "play"
    for ch in "105":
        app.press(ch)
    assert m.entry == "10"
    app.press("del")
    assert m.entry == "1"


def test_cracking_starts_a_new_round_with_the_next_starter(app):
    app.start("cpu", "easy")
    m = app.match
    m.secret = 33
    while m.phase != "play":
        app.update(1 / 30)
    type_number(app, 33)
    while m.phase != "cracked":
        app.update(1 / 30)
    app.new_round()
    assert m.state["round"] == 2 and m.state["wins"]["1"] == 1
    assert m.state["starter"] == 2 and m.turn == 2


def test_vs_computer_is_always_two_players(app):
    app.players = 4                      # the count picked for online play
    app.go("levels")
    assert not any("players" in b.label or "snakes" in b.label for b in app.buttons)
    app.start("cpu", "easy")
    assert app.match.players == 2
