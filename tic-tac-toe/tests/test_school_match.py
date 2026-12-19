"""Chalk School inside the app: the level grid, a level played to the end, and its twists."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from tictactoe import game, school, store  # noqa: E402
from tictactoe.ui import cell_center  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    return game.App()


def run_until(app, phase, limit=3000):
    for _ in range(limit):
        if app.match.phase == phase:
            return
        app.update(1 / 30)
        app.draw()
    raise AssertionError(f"never reached {phase}: {app.match.phase}")


def win_round(app, line):
    """Your marks along `line`, the teacher kept away from it."""
    m = app.match
    run_until(app, "play")
    for i in line:
        if m.phase != "play":
            run_until(app, "play")
        m.board[i] = ""
        app.place(i)
        run_until(app, "play" if i != line[-1] else "over")
        for j, cell in enumerate(m.board):          # wipe the teacher's marks: she never wins here
            if cell == "O":
                m.board[j] = ""


def test_school_is_first_on_the_menu_and_opens_a_level_grid(app):
    assert app.buttons[0].label == "chalk school"
    app.press(app.buttons[0])
    assert app.scene == "school" and len(app.buttons) == len(school.LEVELS) + 1
    app.press(app.buttons[1])                        # level 2 is locked
    assert app.scene == "school" and "level 1" in app.message
    app.draw()
    app.press(app.buttons[0])
    m = app.match
    assert app.scene == "play" and m.mode == "school" and m.level == 0 and m.n == 3
    assert m.name("O") == "teacher"


def test_winning_two_rounds_clears_the_level_with_stars(app):
    app.start("school", 0)
    m = app.match
    win_round(app, (0, 1, 2))
    assert m.score["X"] == 1 and not m.level_done
    app.next_round()
    win_round(app, (3, 4, 5))
    assert m.level_done and m.banner == "level cleared!"
    assert app.data["stars"]["1"] == 3 and store.load()["stars"]["1"] == 3
    assert store.unlocked(app.data, game.SCHOOL_ORDER, 1)
    app.next_round()
    assert app.match.level == 1 and app.match.phase == "intro"


def test_losing_two_rounds_means_trying_the_level_again(app):
    app.start("school", 0)
    m = app.match
    m.score["O"] = 1
    m.result = ("O", (0, 1, 2))
    app.finish_round()
    assert m.level_done and m.banner == "the teacher wins" and "1" not in app.data["stars"]
    app.next_round()
    assert app.match is not m and app.match.level == 0


def test_blocked_squares_start_on_the_board(app):
    app.start("school", 3)
    run_until(app, "play")
    assert app.match.board[12] == school.BLOCK
    app.click(cell_center(12, 5))
    assert app.match.board[12] == school.BLOCK and app.match.phase == "play"


def test_gravity_drops_your_mark_to_the_bottom(app):
    app.start("school", 5)
    run_until(app, "play")
    app.click(cell_center(2, 5))                     # tap the top of the middle column
    assert app.match.board[22] == "X" and app.match.board[2] == ""


def test_running_out_of_time_skips_your_turn(app):
    app.start("school", 6)
    m = app.match
    run_until(app, "play")
    assert m.clock_left == pytest.approx(4, abs=0.1)
    for _ in range(4 * 30 + 5):
        app.update(1 / 30)
    assert m.board.count("X") == 0 and m.turn == "O"


@pytest.mark.parametrize("k", range(len(school.LEVELS)))
def test_every_level_draws(app, k):
    app.start("school", k)
    run_until(app, "play")
    assert app.match.n == school.LEVELS[k]["rules"]["n"]
    assert app.match.board.count(school.BLOCK) == len(school.LEVELS[k]["rules"]["blocked"])
    app.draw()


def test_how_to_play_fits_above_the_back_button(app):
    app.go("howto")
    lines = app.howto_lines()
    back = app.buttons[0].rect
    assert lines and all(y + size // 2 < back.top - 8 for _, y, size in lines)
    assert min(size for _, _, size in lines) >= 18
