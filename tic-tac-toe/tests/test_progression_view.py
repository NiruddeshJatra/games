"""Progression on the Tic Tac Toe screens: the lobby, the match and the end (views are made up here)."""
from engine import net
from test_online_view import app, view  # noqa: F401  (app is a fixture)


def lobby_info(goals=None, crown=None, challenges=None):
    return {"xp": 120, "rank": "chalk dust", "look": "classic", "next_rank": "chalk", "next_at": 300,
            "goals": goals or [], "crown": crown, "challenges": challenges or []}


def calls_to(monkeypatch):
    calls = []
    monkeypatch.setattr(net, "rpc", lambda name, **kw: calls.append((name, kw)) or net.Call())
    return calls


def answered(data):
    call = net.Call()
    call.done, call.ok, call.data = True, True, data
    return call


def signed_in_lobby(app):
    app.account = {"username": "me", "token": "t"}
    app.go("lobby")


# ---------------------------------------------------------------- the lobby

def test_lobby_asks_for_progress(app, monkeypatch):
    calls = calls_to(monkeypatch)
    signed_in_lobby(app)
    sent = [kw for name, kw in calls if name == "games_lobby"]
    assert sent and sent[0]["p_game"] == "tictactoe" and sent[0]["p_token"] == "t"


def test_lobby_shows_goals_and_crown(app, monkeypatch):
    calls_to(monkeypatch)
    signed_in_lobby(app)
    goals = [{"key": "win", "period": "day", "target": 2, "progress": 1, "done": False},
             {"key": "win_tictactoe", "period": "day", "target": 1, "progress": 1, "done": True},
             {"key": "play", "period": "week", "target": 15, "progress": 3, "done": False}]
    app.got_lobby(answered(lobby_info(goals, crown={"holder": "nj35", "defences": 2, "days": 3})))
    app.draw()
    assert app.goal_lines() == ["win 2 matches  1/2", "win a match of tic tac toe  1/1",
                                "this week: play 15 matches  3/15"]
    assert app.crown_line() == "crown: nj35  ·  3 days  ·  2 defences"
    app.got_lobby(answered(lobby_info(crown=None)))
    assert app.crown_line() == "crown: up for grabs"


def test_challenge_banner_buttons(app, monkeypatch):
    calls = calls_to(monkeypatch)
    signed_in_lobby(app)
    challenge = {"id": "c1", "from": "p1", "game": "tictactoe", "mode": "classic", "code": "ABCD"}
    app.got_lobby(answered(lobby_info(challenges=[challenge])))
    labels = [b.label for b in app.buttons]
    assert "play p1" in labels and "not now" in labels
    app.draw()
    app.press(next(b for b in app.buttons if b.label == "play p1"))
    sent = [kw for name, kw in calls if name == "games_answer_challenge"]
    assert sent == [{"p_token": "t", "p_challenge": "c1", "p_yes": True}]


def test_not_now_drops_the_banner(app, monkeypatch):
    calls = calls_to(monkeypatch)
    signed_in_lobby(app)
    challenge = {"id": "c1", "from": "p1", "game": "tictactoe", "mode": "classic", "code": "ABCD"}
    app.got_lobby(answered(lobby_info(challenges=[challenge])))
    app.press(next(b for b in app.buttons if b.label == "not now"))
    app.request[1](answered({}))
    assert [kw["p_yes"] for name, kw in calls if name == "games_answer_challenge"] == [False]
    assert not any(b.label in ("play p1", "not now") for b in app.buttons)
