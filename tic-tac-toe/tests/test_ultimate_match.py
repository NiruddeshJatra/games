"""Ultimate inside the app: the menu, a whole game, sending, and two players on one device."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from tictactoe import game, store, ultimate  # noqa: E402
from tictactoe.ui import cell_center  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    return game.App()


def run_until(app, *phases, limit=4000):
    for _ in range(limit):
        if app.match.phase in phases:
            return
        app.update(1 / 30)
        app.draw()
    raise AssertionError(f"never reached {phases}: {app.match.phase}")


def test_ultimate_is_on_the_menu_with_three_computers_and_two_players(app):
    labels = [b.label for b in app.buttons]
    assert "ultimate" in labels
    app.press(app.buttons[labels.index("ultimate")])
    assert app.scene == "ultimate"
    assert [b.label for b in app.buttons] == ["Easy", "Medium", "Hard", "2 players", "back"]
    app.draw()
    app.press(app.buttons[1])
    m = app.match
    assert m.mode == "ultimate" and m.level == "medium" and m.n == 9 and len(m.board) == 81


def test_a_tap_outside_the_board_you_were_sent_to_does_nothing(app):
    app.start("ultimate", "pvp")
    m = app.match
    run_until(app, "play")
    app.click(cell_center(10, 9))            # middle of the top-left board: sends O to the middle
    run_until(app, "play")
    assert m.forced == 4 and m.turn == "O"
    app.click(cell_center(0, 9))             # top-left board: not allowed
    assert m.board[0] == "" and m.phase == "play"
    app.click(cell_center(ultimate.cells(4)[0], 9))
    assert m.board[ultimate.cells(4)[0]] == "O"


def test_two_players_are_both_human(app):
    app.start("ultimate", "pvp")
    m = app.match
    assert m.name("X") == "player 1" and m.name("O") == "player 2"
    m.turn = "O"
    assert m.human_turn()


def test_claiming_three_boards_in_a_row_wins_the_round(app):
    app.start("ultimate", "pvp")
    m = app.match
    run_until(app, "play")
    m.won[0] = m.won[1] = "X"
    for i in ultimate.cells(2)[:2]:
        m.board[i] = "X"
    m.forced = 2
    app.click(cell_center(ultimate.cells(2)[2], 9))
    run_until(app, "over")
    assert m.result[0] == "X" and m.banner == "player 1 wins!"
    app.next_round()
    run_until(app, "play")
    assert m.round == 2 and m.won == [""] * 9 and m.forced is None and m.turn == "O"


@pytest.mark.parametrize("level", ["easy", "hard"])
def test_a_whole_game_against_the_computer_ends(app, level):
    app.start("ultimate", level)
    m = app.match
    for _ in range(200):
        run_until(app, "play", "over")
        if m.phase == "over":
            break
        app.place(ultimate.legal(m.board, m.won, m.forced)[0])
    assert m.phase == "over" and m.banner in ("you win!", "computer wins!", "it's a draw")
    app.draw()
    assert not any(app.data["record"][lv][o] for lv in app.data["record"] for o in store.OUTCOMES)


def test_how_to_play_fits_above_the_back_button(app):
    app.go("howto")
    back = app.buttons[0].rect
    assert all(y + size // 2 < back.top - 8 for _, y, size in app.howto_lines())
