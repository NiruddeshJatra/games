"""Board modes against the computer: the clock, gold, misère, blots, blueprints, tools, early finish."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from dots import boards, game, logic, store  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    return game.App()


def tick(app, seconds):
    for _ in range(int(seconds * 30)):
        app.update(1 / 30)


def run_until(app, *phases, limit=4000):
    for _ in range(limit):
        if app.match.phase in phases:
            return
        app.update(1 / 30)
    raise AssertionError(f"never reached {phases}: {app.match.phase}")


def start(app, board, level="medium"):
    app.data["options"]["cpu_board"] = board
    app.start("cpu", level)
    app.close_card()                     # the first-time how-to card holds the game
    m = app.match
    run_until(app, "play", "blot")
    return m


def three_sides(m, box, mark="red"):
    """Draws three sides of a box; returns the fourth."""
    left = [e for e in logic.sides(box, m.n) if not m.lines[e]]
    for e in left[:-1]:
        m.lines[e] = mark
    return left[-1]


def test_the_move_clock_is_15_and_a_line_is_drawn_when_it_runs_out(app):
    m = start(app, "classic")
    assert m.board == "classic" and m.clock_left == boards.CLOCK == 15
    tick(app, 15.5)
    assert m.lines.count("blue") == 1


def test_blitz_is_5_seconds_and_notebook_pages_keep_their_own_clock(app):
    assert start(app, "blitz").clock_left == 5
    app.start("notebook", 0)
    run_until(app, "play")
    assert app.match.clock_left == 0


def test_a_gold_box_scores_two(app):
    m = start(app, "gold")
    g = sorted(m.gold)[0]
    app.place(three_sides(m, g))
    assert m.boxes[g] == "blue" and m.taken["blue"] == 2


def test_misere_fewest_points_wins(app):
    m = start(app, "misere")
    assert m.misere
    for b in range(len(m.boxes)):
        m.boxes[b] = "blue" if b < 3 else "red"
    m.phase = "anim"
    app.after_place()
    assert m.result == "blue" and m.banner == "you win!"


def test_ink_blots_are_picked_first_and_cost_the_closer(app):
    m = start(app, "blots")
    assert m.phase == "blot"
    app.pick_blot(0)
    assert m.blots["blue"] == 0 and "red" in m.blots and m.phase != "blot"
    run_until(app, "play")
    m.blots["red"] = 5
    app.place(three_sides(m, 5))
    assert m.boxes[5] == boards.BLOT and m.taken["blue"] == 0
    run_until(app, "cpu", "over")
    assert m.turn == "red"


def test_a_finished_blueprint_scores_three_once(app):
    m = start(app, "blueprints")
    assert len(m.cards["blue"]) == 2 and len(m.cards["red"]) == 2
    m.cards["blue"] = ["O", "I"]
    for b in (0, 1, 4):
        m.boxes[b] = "blue"
    app.place(three_sides(m, 5))
    assert m.done_cards["blue"] == ["O"] and m.taken["blue"] == 4 + 3
    run_until(app, "play")
    app.place(next(e for e in logic.free(m.lines)))
    assert m.done_cards["blue"] == ["O"]


def test_ink_tools_once_each(app):
    m = start(app, "tools")
    assert m.tools["blue"] == {"eraser": True, "highlight": True}
    assert app.use_tool("highlight", 6) and 6 in m.hl
    assert not app.use_tool("highlight", 7)
    m.lines[0] = "red"
    assert app.use_tool("eraser", 0) and m.lines[0] == ""
    assert not app.use_tool("eraser", 1)
    m.tools["blue"]["eraser"] = True
    m.lines[0], m.boxes[0] = "red", "red"
    assert not app.use_tool("eraser", 0)            # the line of a taken box stays


def test_a_round_ends_early_when_the_leader_cannot_be_caught(app):
    m = start(app, "classic")
    for b in range(9):
        m.boxes[b] = "blue"
    m.phase = "anim"
    app.after_place()
    assert m.phase == "over" and m.result == "blue" and "can't be caught" in m.hint
