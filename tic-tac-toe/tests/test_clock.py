"""The move clock everywhere, skipped turns, vanishing marks and how-to cards inside the app."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from tictactoe import game, school, store  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    a = game.App()
    for mode in ("classic", "misere", "gravity", "vanishing", "ultimate", "mixed"):
        a.data["options"][f"seen_{mode}"] = True          # no how-to cards unless a test wants one
    return a


def run_until(app, phase, limit=3000):
    for _ in range(limit):
        if app.match.phase == phase:
            return
        app.update(1 / 30)
        app.draw()
    raise AssertionError(f"never reached {phase}: {app.match.phase}")


def wait(app, seconds):
    for _ in range(int(seconds * 30)):
        app.update(1 / 30)


def test_every_move_against_the_computer_has_a_ten_second_clock(app):
    app.start("cpu", "easy")
    run_until(app, "play")
    assert app.match.clock_left == pytest.approx(10, abs=0.1)


def test_ultimate_gives_fifteen_seconds_to_both_players(app):
    app.start("ultimate", "pvp", 2)
    run_until(app, "play")
    assert app.match.clock_left == pytest.approx(15, abs=0.1)


def test_running_out_of_time_skips_your_turn(app):
    app.start("cpu", "easy")
    m = app.match
    run_until(app, "play")
    wait(app, 10.2)
    assert m.board.count("X") == 0 and m.turn == "O" and m.phase == "cpu"
    assert "skipped" in m.note
    app.draw()


def test_a_chalk_school_clock_level_keeps_its_own_clock(app):
    app.start("school", 6)
    run_until(app, "play")
    assert app.match.clock_left == pytest.approx(4, abs=0.1)


def test_a_skipped_ultimate_turn_frees_the_next_player(app):
    app.start("ultimate", "pvp", 2)
    m = app.match
    run_until(app, "play")
    app.place(40)
    run_until(app, "play")
    assert m.forced == 4
    wait(app, 15.2)
    assert m.turn == "X" and m.forced is None


def test_a_fourth_mark_in_fading_chalk_wipes_your_oldest(app):
    app.start("school", 10)
    m = app.match
    assert m.rules["vanish"] == 3
    for i in (0, 1, 2):
        school.place(m.board, m.rules, m.order, i, "X")
    run_until(app, "play")
    app.place(8)
    assert m.board[0] == "" and m.order["X"] == [1, 2, 8]
    app.draw()


def test_the_school_grid_fits_twelve_levels_above_the_back_button(app):
    app.go("school")
    levels, back = app.buttons[:-1], app.buttons[-1]
    assert len(levels) == 12 and all(b.rect.bottom < back.rect.top for b in levels)


def test_a_new_mode_shows_its_card_once_and_a_tap_closes_it(app):
    del app.data["options"]["seen_vanishing"]
    app.start("school", 10)
    m = app.match
    assert app.card == "vanishing"
    wait(app, 5)
    assert m.phase == "intro"                 # nothing moves while the card is up
    app.click((300, 400))
    assert app.card is None and app.data["options"]["seen_vanishing"] is True
    run_until(app, "play")
    app.start("school", 10)
    assert app.card is None


def test_the_question_mark_brings_the_card_back(app):
    app.start("cpu", "easy")
    run_until(app, "play")
    app.click(game.HELP_SPOT)
    assert app.card == "classic"
    app.draw()
