"""Whole matches against the computer, run without a window."""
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
    return game.App()      # pygame stays up: chalk caches fonts for the whole run


def test_match_setup_for_three():
    m = game.Match("cpu", "easy", players=3)
    assert m.n == 4 and len(m.board) == 16 and m.marks == ("X", "O", "T")
    assert [m.name(k) for k in m.marks] == ["you", "computer 1", "computer 2"]
    assert [m.next_mark(k) for k in m.marks] == ["O", "T", "X"]
    assert m.score == {"X": 0, "O": 0, "T": 0, "draw": 0}


def test_two_player_names_unchanged():
    m = game.Match("cpu", "hard")
    assert m.n == 3 and m.name("O") == "computer"


def play_round(app, players):
    app.players = players
    app.start("cpu", "easy")
    m = app.match
    for _ in range(20000):
        if m.phase == "play":
            app.place(next(i for i, c in enumerate(m.board) if not c))
        app.update(1 / 30)
        app.draw()
        if m.phase == "over":
            return m
    raise AssertionError(f"round never ended: phase {m.phase}")


@pytest.mark.parametrize("players", [2, 3, 4])
def test_a_whole_round(app, players):
    m = play_round(app, players)
    assert len(m.board) == {2: 9, 3: 16, 4: 25}[players]
    assert m.result is not None
    assert sum(m.score.values()) == 1
    app.next_round()
    for _ in range(200):
        app.update(1 / 30)
    assert m.round == 2 and m.starter == "O"
