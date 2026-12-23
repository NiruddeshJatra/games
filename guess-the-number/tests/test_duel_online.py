"""An online duel: duel.py plays the server, and the app reads its views."""
import json
import random

import pygame as pg
import pytest

from engine import net
from safe import duel, store
from safe.duelscreen import row_rect
from safe.game import App


class Server:
    """What the server would answer; seat 1 is you."""

    def __init__(self, best=3):
        self.d = duel.new_match(best, random.Random(5))
        self.version, self.winner, self.status, self.reason, self.ready = 1, None, "playing", "normal", None
        self.starts_ms = 0

    def view(self, you=1, id="m1"):
        state = json.loads(json.dumps(duel.public(self.d)))     # a copy, as over the wire
        if self.ready is not None:
            state["ready"] = self.ready
        players = [{"seat": k, "username": f"p{k}", "rating": 1000, "bot": False, "out": None, "delta": 5,
                    "rematch": False, "mark": state["marks"][str(k)]} for k in (1, 2)]
        return {"id": id, "game": "guess", "kind": "room", "code": None, "seats": 2, "status": self.status, "you": you,
                "turn": None, "version": self.version, "winner": self.winner, "end_reason": self.reason, "mode": "duel",
                "best": self.d["best"], "mine": duel.mine(self.d, you), "ms_left": 27000, "starts_ms": self.starts_ms,
                "waited_ms": 0, "host": True, "players": players, "rating": 1005, "next_match": None, "state": state}

    def move(self, seat, move):
        self.version += 1
        if "hide" in move:
            duel.hide(self.d, seat, move["hide"])
        elif "liar" in move:
            duel.liar(self.d, seat, move["liar"])
        else:
            duel.lock_in(self.d, seat, move)
        if duel.ready(self.d):
            out = duel.settle(self.d, random.Random(1), 40)
            if "match" in out:
                self.status, self.winner = "over", out["match"]
            elif "round" in out:
                self.ready, self.starts_ms = [], 16000


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    monkeypatch.setattr(net, "account_path", lambda: str(tmp_path / "account.json"))
    pg.init()
    a = App()
    a.account = {"username": "p1", "token": "t"}
    a.data["options"]["seen_duel"] = True
    a.sent, a.server = [], Server()

    def rpc(name, **kw):
        a.sent.append((name, kw))
        call = net.Call()
        if name == "games_move":
            a.server.move(1, kw["p_move"])
            call.done, call.ok, call.data = True, True, a.server.view()
        return call
    monkeypatch.setattr(net, "rpc", rpc)
    return a


def run(app, seconds=0.1):
    for _ in range(max(1, int(seconds * 30))):
        app.update(1 / 30)
        app.draw()


def they(app, move):
    app.server.move(2, move)
    app.apply_view(app.server.view())
    run(app)


def type_code(app, code):
    for ch in code + " ":
        app.press("ok" if ch == " " else ch)
    run(app)


def begin(app, mine="7305", theirs="4812"):
    app.start_online(app.server.view())
    run(app)
    type_code(app, mine)
    they(app, {"hide": theirs})
    return app.match


def test_a_duel_is_played_not_the_number_game(app):
    m = begin(app)
    assert m.duel and m.board["phase"] == "play" and m.phase == "play"
    assert m.own["code"] == "7305"


def test_both_moves_show_together(app):
    m = begin(app)
    type_code(app, "1234")
    assert m.phase == "live" and m.board["tries"]["1"] == []
    they(app, {"guess": "9876"})
    assert m.phase == "anim" and m.board["tries"]["1"][0]["h"] == [0, 3]
    assert "1234" in m.flash
    run(app, 1.6)
    assert m.phase == "play" and m.board["turn"] == 2


def test_the_crack_the_round_card_and_the_next_round(app):
    m = begin(app)
    they(app, {"guess": "9876"})
    type_code(app, "4812")
    run(app, 1.6)
    assert m.phase == "cracked" and m.end and m.board["phase"] == "done"
    assert m.state["wins"] == {"1": 1, "2": 0}
    app.press_next()
    assert app.sent[-1][0] == "games_ready"
    app.server.version, app.server.starts_ms, app.server.ready = 50, 900, None
    app.apply_view(app.server.view())
    run(app, 0.2)
    assert m.phase == "play" and m.end is None and m.board["phase"] == "hide" and m.board["round"] == 2


def test_the_last_crack_ends_the_match(app):
    app.server = Server(best=1)
    m = begin(app)
    type_code(app, "9876")
    they(app, {"guess": "7305"})
    run(app, 1.6)
    assert m.phase == "over" and m.banner == "p2 wins" and m.end
    run(app, 3)


def test_they_leave(app):
    m = begin(app)
    app.server.status, app.server.winner, app.server.reason, app.server.version = "over", 1, "resign", 60
    app.apply_view(app.server.view())
    run(app, 0.3)
    assert m.phase == "over" and m.reason == "p2 left the game"


def test_a_rematch_starts_a_fresh_duel(app):
    app.server = Server(best=1)
    m = begin(app)
    type_code(app, "9876")
    they(app, {"guess": "7305"})
    run(app, 1.6)
    view = app.server.view()
    view.update(next_match="m2", version=70)
    app.apply_view(view)
    run(app)
    assert app.watch == "m2"
    app.server = Server(best=1)
    app.apply_view(app.server.view(id="m2"))
    run(app)
    assert m.board["phase"] == "hide" and m.phase == "play" and m.end is None and m.duel


def test_calling_a_bluff_online(app):
    m = begin(app)
    type_code(app, "9876")
    they(app, {"ask": app.server.d["cards"][0], "trick": "fake"})
    run(app, 1.6)
    app.duel_liar()
    app.click(row_rect("mine", 0).center)
    run(app)
    assert m.board["liar"]["1"]["right"] and "liar!" in m.flash and m.board["tries"]["1"][0].get("was")


def test_quick_match_asks_for_a_duel(app):
    app.players = 2
    app.go("lobby")
    assert any("Duel" in b.label for b in app.buttons)
    app.quick_match()
    assert app.sent[-1][1]["p_mode"] == "duel"
    app.request = None
    app.next_online_mode()
    app.quick_match()
    assert app.sent[-1][1]["p_mode"] == "classic"
    assert store.load()["options"]["online_mode"] == "classic"


def test_a_room_says_how_many_rounds(app):
    app.players = 2
    app.go("lobby")
    app.next_online_best()
    app.invite()
    assert (app.sent[-1][1]["p_mode"], app.sent[-1][1]["p_best"]) == ("duel", 5)


def test_three_players_play_the_classic_game(app):
    app.players = 3
    app.go("lobby")
    assert not any("Duel" in b.label for b in app.buttons)
    app.invite()
    assert app.sent[-1][1]["p_mode"] == "classic"


def test_nobody_around_means_a_duel_with_the_computer(app):
    app.players = 2
    app.play_computer_instead()
    assert app.match.duel and app.match.level == "logical"


def test_the_clock_never_shows_the_grace(app):
    begin(app)
    assert app.duel_seconds() == 25
