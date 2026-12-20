"""The screens for board modes against the computer: picking a board, how-to cards, tools, callouts."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from dots import boards, game, logic, store  # noqa: E402
from dots.ui import box_rect, edge_ends  # noqa: E402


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


def start(app, board):
    app.data["options"]["cpu_board"] = board
    app.start("cpu", "medium")
    if app.card:
        app.click((300, 400))
    return app.match


def middle(e, n):
    (x1, y1), (x2, y2) = edge_ends(e, n)
    return (x1 + x2) / 2, (y1 + y2) / 2


def test_the_board_button_cycles_and_is_remembered(app):
    app.go("levels")
    button = next(b for b in app.buttons if b.label.startswith("board:"))
    assert button.label == "board: classic"
    app.press(button)
    assert button.label == "board: gold boxes" and app.data["options"]["cpu_board"] == "gold"
    app.go("levels")
    assert any(b.label == "board: gold boxes" for b in app.buttons)
    app.draw()


def test_a_how_to_card_shows_the_first_time_and_the_game_waits(app):
    app.data["options"]["cpu_board"] = "gold"
    app.start("cpu", "medium")
    assert app.card == "gold"
    for _ in range(60):
        app.update(1 / 30)
    app.draw()
    assert app.match.phase == "intro"
    app.click((300, 400))
    assert app.card is None and app.data["options"]["seen_gold"]
    app.start("cpu", "medium")
    assert app.card is None
    app.click(game.HELP_SPOT)
    assert app.card == "gold"


def test_classic_has_no_card_at_the_start(app):
    app.data["options"]["cpu_board"] = "classic"
    app.start("cpu", "medium")
    assert app.card is None


def test_tool_buttons_on_your_turn_in_ink_tools_only(app):
    m = start(app, "tools")
    run_until(app, "play")
    assert [b.label for b in app.tool_buttons()] == ["eraser", "highlighter"]
    m.lines[0] = "red"
    app.click(app.tool_buttons()[0].rect.center)
    assert m.armed == "eraser"
    app.draw()
    app.click(middle(0, m.n))
    assert m.lines[0] == "" and not m.tools["blue"]["eraser"]
    app.click(app.tool_buttons()[1].rect.center)
    app.click(box_rect(9, m.n).center)
    assert 9 in m.hl
    app.draw()
    start(app, "classic")
    run_until(app, "play")
    assert app.tool_buttons() == []


def test_blots_are_picked_by_tapping_a_box(app):
    m = start(app, "blots")
    run_until(app, "blot")
    app.draw()
    app.click(box_rect(5, m.n).center)
    assert m.blots["blue"] == 5


def test_the_footer_counts_safe_lines_and_shows_callouts(app):
    m = start(app, "classic")
    run_until(app, "play")
    assert app.safe_note() == f"safe lines: {logic.edge_count(m.n)}"
    app.call("double-cross!")
    assert app.footer_line()[0] == "double-cross!"
    app.draw()


def test_blueprints_and_shapes_draw(app):
    for board in ("blueprints", "shapes", "inked", "gold", "blots"):
        m = start(app, board)
        run_until(app, "play", "blot")
        if board == "blots":
            app.pick_blot(0)
            m.blots["red"] = 1
            m.boxes[1] = boards.BLOT
        app.draw()
        m.phase = "over"
        m.result, m.banner = "blue", "you win!"
        app.draw()
