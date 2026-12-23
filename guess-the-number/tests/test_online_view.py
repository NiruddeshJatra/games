"""How the game reads the server's match view (no network: views are made up here)."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from safe import game, logic, store  # noqa: E402
from engine import net  # noqa: E402


def view(seats=2, you=1, turn=1, status="playing", state=None, winner=None, version=1):
    st = state or logic.new_state(seats)
    players = [{"seat": k, "username": f"p{k}", "rating": 1000 + k, "bot": False, "out": None,
                "delta": 5 if k == winner else -3, "rematch": False, "mark": st["marks"][str(k)]}
               for k in range(1, seats + 1)]
    return {"id": "m1", "game": "guess", "kind": "quick", "code": None, "seats": seats, "status": status,
            "you": you, "turn": turn, "version": version, "winner": winner, "end_reason": "normal",
            "ms_left": 45000, "waited_ms": 0, "host": False, "players": players, "rating": 1002,
            "next_match": None, "state": st}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    monkeypatch.setattr(net, "account_path", lambda: str(tmp_path / "account.json"))
    pg.init()
    a = game.App()
    a.account = {"username": "p1", "token": "t"}
    return a


def settle(app, seconds=1.0):
    for _ in range(int(seconds * 30)):
        app.update(1 / 30)
    app.draw()


def test_their_guess_is_shown_with_higher_or_lower(app):
    app.start_online(view(turn=2))
    settle(app)
    st = logic.apply(logic.new_state(2), 40, 2, 50)["state"]
    app.apply_view(view(turn=1, state=st, version=2))
    settle(app, 0.2)
    m = app.match
    assert m.flash == "p2: 50, lower" and m.state["hi"] == 49
    settle(app, 1.0)
    assert m.phase == "play"


def test_my_guess_goes_to_the_server(app, monkeypatch):
    sent = []
    monkeypatch.setattr(net, "rpc", lambda name, **kw: sent.append((name, kw)) or net.Call())
    app.start_online(view(turn=1))
    settle(app)
    for ch in "37":
        app.press(ch)
    app.press("ok")
    assert sent[-1][0] == "games_move" and sent[-1][1]["p_move"] == {"guess": 37}


def test_a_cracked_safe_is_shown_before_the_new_round(app):
    app.start_online(view(turn=2))
    settle(app)
    st = logic.apply(logic.new_state(2), 40, 2, 40)["state"]
    st["starter"] = 2
    app.apply_view(view(turn=2, state=st, version=2))
    settle(app, 0.2)
    m = app.match
    assert m.phase == "cracked" and m.flash == "p2 cracked it: 40!"
    assert m.state["round"] == 2 and m.state["wins"]["2"] == 1


def test_the_match_ends_with_a_banner(app):
    app.start_online(view(turn=2))
    settle(app)
    st = logic.new_state(2)
    st["wins"]["1"] = 2
    st = logic.apply(st, 9, 1, 9)["state"]
    app.apply_view(view(status="over", turn=None, state=st, winner=1, version=2))
    settle(app, 3.0)
    assert app.match.phase == "over" and app.match.banner == "you win!"


def test_a_missed_turn_says_so(app):
    app.start_online(view(turn=2))
    settle(app)
    st = logic.new_state(2)
    st["miss"] = {"2": 1}
    app.apply_view(view(turn=1, state=st, version=2))
    settle(app, 0.2)
    assert app.match.flash == "p2 ran out of time: turn skipped" and app.match.phase == "play"
