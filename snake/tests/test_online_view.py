"""An online Snake match with the live channel and the server faked."""
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from lcd import game, logic, rt, store  # noqa: E402
from engine import net  # noqa: E402


class FakeChannel:
    def __init__(self, topic):
        self.topic, self.state, self.sent, self.inbox = topic, "joined", [], []

    def send(self, event, payload):
        self.sent.append((event, payload))

    def take(self):
        out, self.inbox = self.inbox, []
        return out

    def close(self):
        self.state = "closed"


def view(seats=2, you=1, host=True, status="playing", winner=None, bots=(), outs=None, version=1):
    players = [{"seat": k, "username": None if k in bots else f"p{k}", "rating": None if k in bots else 1000,
                "bot": k in bots, "out": (outs or {}).get(k), "delta": 0, "rematch": False, "mark": None}
               for k in range(1, seats + 1)]
    return {"id": "m1", "game": "snake", "kind": "room", "code": "ABCD", "seats": seats, "status": status,
            "you": you, "turn": 1, "version": version, "winner": winner, "end_reason": "normal",
            "ms_left": None, "waited_ms": 0, "host": host, "players": players, "rating": 1000,
            "next_match": None, "state": {"marks": {}}}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    monkeypatch.setattr(net, "account_path", lambda: str(tmp_path / "account.json"))
    monkeypatch.setattr(rt, "channel", FakeChannel)
    calls = []
    monkeypatch.setattr(net, "rpc", lambda name, **kw: calls.append((name, kw)) or net.Call())
    pg.init()
    a = game.App()
    a.account = {"username": "p1", "token": "t"}
    a.calls = calls
    return a


def run(app, seconds):
    for _ in range(int(seconds * 30)):
        app.update(1 / 30)
    app.draw()


def test_the_host_runs_the_board_and_reports_the_winner(app):
    app.start_online(view(bots=(2,)))
    m = app.match
    assert m.host and m.chan.topic == "snake-m1"
    run(app, 4)
    assert m.phase == "play"
    states = [p for e, p in m.chan.sent if e == "state"]
    assert states and states[-1]["s"]["tick"] > 0
    m.state["snakes"]["1"]["alive"] = False             # crash ourselves: the computer wins
    run(app, 0.3)
    assert ("games_snake_end", {"p_token": "t", "p_match": "m1", "p_winner": 2}) in app.calls


def test_a_guest_draws_the_hosts_board_and_sends_turns(app):
    app.start_online(view(you=2, host=False))
    m = app.match
    board = logic.new_game(2, random.Random(1))
    m.chan.inbox.append(("state", {"s": board, "c": 100.0, "n": 0}))
    run(app, 0.1)
    assert m.state == board and m.phase == "play" and m.clock == 100.0
    app.key(pg.K_UP)
    assert m.chan.sent[-1] == ("turn", {"seat": "2", "dir": [0, -1]})


def test_turns_from_guests_reach_the_hosts_board(app):
    app.start_online(view())
    m = app.match
    m.chan.inbox.append(("turn", {"seat": "2", "dir": [0, -1]}))
    run(app, 0.1)
    assert m.state["snakes"]["2"]["next"] == [0, -1]


def test_a_guest_takes_over_when_the_host_leaves(app):
    app.start_online(view(you=2, host=False))
    m = app.match
    board = logic.new_game(2, random.Random(1))
    m.chan.inbox.append(("state", {"s": board, "c": 50.0, "n": 0}))
    run(app, 0.1)
    app.apply_view(view(you=2, host=True, outs={1: "resign"}, version=2))
    run(app, 0.5)
    assert m.host and not m.state["snakes"]["1"]["alive"]
    assert any(e == "state" for e, _ in m.chan.sent)
