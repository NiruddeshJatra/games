"""Whole matches against the computer, run without a window."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from dots import game, logic, store  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    return game.App()      # pygame stays up: fonts are cached for the whole run


def test_match_setup_for_three():
    m = game.Match("cpu", "easy", players=3)
    assert m.n == 5 and len(m.lines) == 60 and len(m.boxes) == 25
    assert m.marks == ("blue", "red", "green")
    assert [m.name(k) for k in m.marks] == ["you", "computer 1", "computer 2"]
    assert m.score == {"blue": 0, "red": 0, "green": 0, "draw": 0}


def play_round(app, players):
    app.players = players
    app.start("cpu", "easy")
    m = app.match
    for _ in range(40000):
        if m.phase == "play":
            app.place(logic.free(m.lines)[0])
        app.update(1 / 30)
        app.draw()
        if m.phase == "over":
            return m
    raise AssertionError(f"round never ended: phase {m.phase}")


@pytest.mark.parametrize("players", [2])        # vs computer is one-on-one; 3-4 boards: test_match_setup_for_three
def test_a_whole_round(app, players):
    m = play_round(app, players)
    n = {2: 4, 3: 5, 4: 6}[players]
    assert len(m.boxes) == n * n
    if m.early:                                  # ended once the leader could not be caught
        assert not all(m.boxes) and "can't be caught" in m.hint
    else:
        assert all(m.lines) and all(m.boxes) and sum(m.taken.values()) == n * n
    assert sum(m.score.values()) == 1
    app.next_round()
    for _ in range(300):
        app.update(1 / 30)
    assert m.round == 2 and m.starter == "red"


def test_finishing_a_box_keeps_the_turn(app):
    app.players = 2
    app.start("cpu", "easy")
    m = app.match
    for _ in range(300):
        app.update(1 / 30)
        if m.phase == "play":
            break
    assert m.turn == "blue"
    for e in logic.sides(5, m.n)[:3]:
        m.lines[e] = "red"
    app.place(logic.sides(5, m.n)[3])
    for _ in range(60):
        app.update(1 / 30)
    assert m.boxes[5] == "blue" and m.turn == "blue" and m.phase == "play"


def test_arrow_keys_walk_between_lines(app):
    app.players = 2
    app.start("cpu", "easy")
    m = app.match
    for _ in range(300):
        app.update(1 / 30)
        if m.phase == "play":
            break
    assert app.cursor == 0                   # top-left line, across
    app.key(pg.K_RIGHT)
    assert app.cursor == 1 and app.keyboard
    app.key(pg.K_LEFT)
    app.key(pg.K_DOWN)
    assert app.cursor == m.n                 # the line straight below, not a side line
    app.key(pg.K_UP)
    app.key(pg.K_UP)
    assert app.cursor == 0                   # nothing above the top line: stays put
    app.key(pg.K_RETURN)
    assert m.lines[0] == "blue"


def test_vs_computer_is_always_two_players(app):
    app.players = 4                      # the count picked for online play
    app.go("levels")
    assert not any("players" in b.label or "snakes" in b.label for b in app.buttons)
    app.start("cpu", "easy")
    assert app.match.players == 2
