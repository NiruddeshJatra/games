"""How the game reads the server's match view (no network: views are made up here)."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from tictactoe import game, store  # noqa: E402
from engine import net  # noqa: E402


def view(seats=3, you=2, turn=1, status="playing", board=None, winner=None, reason=None, outs=None, bots=()):
    n = {2: 3, 3: 4, 4: 5}[seats]
    marks = {str(k): "XOTS"[k - 1] for k in range(1, seats + 1)}
    players = []
    for k in range(1, seats + 1):
        bot = k in bots
        players.append({"seat": k, "username": None if bot else f"p{k}", "rating": None if bot else 1000 + k,
                         "bot": bot, "out": (outs or {}).get(k), "delta": 5 if k == winner else -3,
                         "rematch": False, "mark": marks[str(k)]})
    return {"id": "m1", "game": "tictactoe", "kind": "quick", "code": None, "seats": seats, "status": status,
            "you": you, "turn": turn, "version": 1, "winner": winner, "end_reason": reason,
            "ms_left": 30000, "waited_ms": 0, "host": False, "players": players, "rating": 1002,
            "next_match": None,
            "state": {"n": n, "board": board or "." * (n * n), "marks": marks, "last": None, "line": None}}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    monkeypatch.setattr(net, "account_path", lambda: str(tmp_path / "account.json"))
    pg.init()
    return game.App()


def test_names_and_marks_for_three(app):
    app.start_online(view(seats=3, you=2, bots=(3,)))
    m = app.match
    assert m.n == 4 and m.mine == "O"
    assert m.seat_names == {1: "p1", 2: "you", 3: "computer 1"}
    app.draw()


def test_out_player_never_gets_a_move(app):
    app.start_online(view(seats=3, you=2, turn=2, outs={2: "timeout"}))
    app.match.phase = "live"
    assert not app.my_turn()
    app.draw()


def test_multi_win_by_others_leaving(app):
    app.start_online(view(seats=4, you=1))
    app.apply_view(dict(view(seats=4, you=1, status="over", winner=1, reason="resign",
                             outs={2: "resign", 3: "timeout", 4: "resign"}), version=2))
    app.online_over()
    m = app.match
    assert m.banner == "you win!" and m.reason == "everyone else is out" and m.hint.startswith("rating +5")
    app.draw()


def test_multi_loss_names_the_winner(app):
    app.start_online(view(seats=3, you=1, bots=(2,)))
    app.apply_view(dict(view(seats=3, you=1, status="over", winner=2, reason="normal", bots=(2,)), version=2))
    app.online_over()
    assert app.match.banner == "computer 1 wins"


def test_two_player_view_still_works(app):
    app.start_online(view(seats=2, you=2))
    m = app.match
    assert m.mine == "O" and m.theirs == "X" and m.opponent == {"username": "p1", "rating": 1001}
    app.draw()


def test_polls_give_up_quickly(app, monkeypatch):
    """A stuck connection must not freeze the board for the full request timeout."""
    from tictactoe import online
    calls = []
    monkeypatch.setattr(net, "rpc", lambda name, **kw: calls.append((name, kw)) or net.Call())
    app.watch, app.poll_call, app.poll_at = "m1", None, 0.0
    app.update_poll()
    assert calls[0][0] == "games_poll"
    assert calls[0][1]["timeout"] == online.POLL_TIMEOUT < net.TIMEOUT


def test_rpc_passes_timeout_to_the_request(monkeypatch):
    seen = []

    class Reply:
        status = 200
        def read(self): return b"{}"
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr(net.urllib.request, "urlopen", lambda req, timeout: seen.append(timeout) or Reply())
    call = net.Call()
    net._desktop_send(call, "http://x/", "{}", 4)
    assert seen == [4] and call.ok


def test_moves_give_up_quickly(app, monkeypatch):
    from tictactoe import online
    app.start_online(view(seats=3, you=1, turn=1))
    app.match.phase = "play"
    calls = []
    monkeypatch.setattr(net, "rpc", lambda name, **kw: calls.append((name, kw)) or net.Call())
    app.place(0)
    move = [kw for name, kw in calls if name == "games_move"]
    assert move and move[0]["timeout"] == online.POLL_TIMEOUT
