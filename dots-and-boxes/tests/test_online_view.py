"""How the game reads the server's match view (no network: views are made up here)."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from dots import game, logic, store  # noqa: E402
from engine import net  # noqa: E402

INKS = ("blue", "red", "green", "purple")


def view(seats=2, you=1, turn=1, status="playing", lines=None, boxes=None, winner=None, reason=None,
         outs=None, bots=(), version=1):
    n = seats + 2
    marks = {str(k): INKS[k - 1] for k in range(1, seats + 1)}
    players = []
    for k in range(1, seats + 1):
        bot = k in bots
        players.append({"seat": k, "username": None if bot else f"p{k}", "rating": None if bot else 1000 + k,
                        "bot": bot, "out": (outs or {}).get(k), "delta": 5 if k == winner else -3,
                        "rematch": False, "mark": marks[str(k)]})
    return {"id": "m1", "game": "dots", "kind": "quick", "code": None, "seats": seats, "status": status,
            "you": you, "turn": turn, "version": version, "winner": winner, "end_reason": reason,
            "ms_left": 30000, "waited_ms": 0, "host": False, "players": players, "rating": 1002,
            "next_match": None,
            "state": {"n": n, "lines": lines or "." * logic.edge_count(n), "boxes": boxes or "." * (n * n),
                      "marks": marks, "last": None}}


def put(s, i, ch):
    return s[:i] + ch + s[i + 1:]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    monkeypatch.setattr(net, "account_path", lambda: str(tmp_path / "account.json"))
    pg.init()
    return game.App()


def settle(app, seconds=1.5):
    for _ in range(int(seconds * 30)):
        app.update(1 / 30)
    app.draw()


def test_server_lines_and_a_taken_box_show_up(app):
    app.start_online(view())
    lines = "." * 40
    for e in logic.sides(0, 4):
        lines = put(lines, e, "2")
    app.apply_view(view(turn=2, lines=lines, boxes=put("." * 16, 0, "2"), version=2))
    settle(app)
    m = app.match
    assert m.boxes[0] == "red" and m.taken["red"] == 1
    assert sum(1 for x in m.lines if x) == 4


def test_refused_move_is_rubbed_out(app):
    app.start_online(view())
    settle(app)
    m = app.match
    assert m.phase == "play"
    app.place(7)
    assert m.lines[7] == "blue" and m.move_call
    m.move_call = None
    app.apply_view(view(turn=1, version=2))        # the server never took the line
    settle(app)
    assert not any(m.lines)


def test_my_turn_only_on_a_free_line_and_when_in(app):
    app.start_online(view(seats=3, you=2, turn=2, outs={2: "timeout"}))
    settle(app)
    assert not app.my_turn()
    app.place(0)
    assert not app.match.lines[0]


def test_match_over_banner(app):
    app.start_online(view(seats=4, you=1))
    app.apply_view(view(seats=4, you=1, status="over", winner=0, reason="done", version=2))
    settle(app)
    m = app.match
    assert m.phase == "over" and m.banner == "it's a draw"


def test_taking_a_box_online_says_go_again(app):
    app.start_online(view(seats=3, you=1, turn=1))
    settle(app)
    lines = "." * logic.edge_count(5)
    for e in logic.sides(0, 5):
        lines = put(lines, e, "2")
    app.apply_view(view(seats=3, you=1, turn=2, lines=lines, boxes=put("." * 25, 0, "2"), version=2))
    settle(app, 0.5)
    m = app.match
    assert m.again_until > app.now and m.again_mark == "red"
    assert app.again_words() == "p2 goes again"
