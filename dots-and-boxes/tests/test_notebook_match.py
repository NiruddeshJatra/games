"""Notebook inside the app: the page grid, a page played to the end, and its twists."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from dots import game, logic, notebook, store  # noqa: E402
from dots.ui import edge_ends  # noqa: E402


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


def finish_page(app, mine):
    """Play the page out, then hand `mine` of the boxes to you and the rest to the computer."""
    m = app.match
    while m.phase != "over":
        run_until(app, "play", "over")
        if m.phase == "play":
            app.place(logic.free(m.lines)[0])
    real = [b for b, owner in enumerate(m.boxes) if owner != logic.BLOCK]
    for k, b in enumerate(real):
        m.boxes[b] = "blue" if k < mine else "red"
    m.phase = "anim"
    app.after_place()


def test_notebook_is_first_on_the_menu_and_opens_a_page_grid(app):
    assert app.buttons[0].label == "notebook"
    app.press(app.buttons[0])
    assert app.scene == "notebook" and len(app.buttons) == len(notebook.LEVELS) + 1
    app.press(app.buttons[1])
    assert app.scene == "notebook" and "page 1" in app.message
    app.draw()
    app.press(app.buttons[0])
    assert app.scene == "play" and app.match.mode == "notebook" and app.match.n == 3


def test_clearing_a_page_saves_stars_and_opens_the_next(app):
    app.start("notebook", 0)
    finish_page(app, 9)
    m = app.match
    assert m.banner == "page cleared!" and app.data["stars"]["1"] == 3
    assert store.load()["stars"]["1"] == 3 and store.unlocked(app.data, game.NOTEBOOK_ORDER, 1)
    app.next_round()
    assert app.match.level == 1 and app.match.n == 4


def test_losing_a_page_means_trying_it_again(app):
    app.start("notebook", 0)
    run_until(app, "play")
    m = app.match                       # no game played out first: one you happened to win would leave stars
    for k in range(len(m.boxes)):
        m.boxes[k] = "blue" if k < 3 else "red"
    m.phase = "anim"
    app.after_place()
    assert app.match.banner == "the computer wins" and "1" not in app.data["stars"]
    app.next_round()
    assert app.match.level == 0


def test_holes_and_inked_lines_are_on_the_page_from_the_start(app):
    app.start("notebook", 3)
    m = app.match
    assert m.boxes.count(logic.BLOCK) == 4 and logic.BLOCK in m.lines
    app.start("notebook", 4)
    assert app.match.lines.count(logic.INKED) == 4
    e = notebook.LEVELS[4]["inked"][0]
    run_until(app, "play")
    (x1, y1), (x2, y2) = edge_ends(e, 4)
    app.click(((x1 + x2) / 2, (y1 + y2) / 2))
    assert app.match.lines[e] == logic.INKED and app.match.phase == "play"


def test_gold_boxes_score_two(app):
    app.start("notebook", 2)
    m = app.match
    run_until(app, "play")
    gold = notebook.LEVELS[2]["gold"][0]
    sides = logic.sides(gold, 4)
    for e in sides[:3]:
        m.lines[e] = "red"
    app.place(sides[3])
    assert m.taken["blue"] == 2


def test_a_run_of_boxes_shows_a_chain_count(app):
    app.start("notebook", 1)
    m = app.match
    run_until(app, "play")
    for b in (0, 1):
        for e in logic.sides(b, 4)[:3]:
            m.lines[e] = "red"
    app.place(logic.sides(0, 4)[3])
    run_until(app, "play")
    for e in logic.sides(1, 4):
        if not m.lines[e]:
            app.place(e)
            break
    assert m.chain == 2
    app.draw()


def test_blitz_plays_a_line_for_you_when_time_runs_out(app):
    app.start("notebook", 6)
    m = app.match
    run_until(app, "play")
    assert m.clock_left == pytest.approx(5, abs=0.1)
    drawn = sum(1 for e in m.lines if e)
    for _ in range(5 * 30 + 5):
        app.update(1 / 30)
    assert sum(1 for e in m.lines if e) > drawn


@pytest.mark.parametrize("k", range(len(notebook.LEVELS)))
def test_every_page_draws(app, k):
    app.start("notebook", k)
    run_until(app, "play")
    assert app.match.n == notebook.LEVELS[k]["n"]
    app.draw()


def test_how_to_play_fits_above_the_back_button(app):
    app.go("howto")
    back = app.buttons[0].rect
    lines = app.howto_lines()
    assert all(y + size // 2 < back.top - 8 for _, y, size in lines)
