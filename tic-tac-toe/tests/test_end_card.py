"""The card at the end of a round and of a match."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from engine import net  # noqa: E402
from tictactoe import game, store  # noqa: E402

from test_online_view import view  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    monkeypatch.setattr(net, "account_path", lambda: str(tmp_path / "account.json"))
    pg.init()
    return game.App()


def wait(app, seconds):
    for _ in range(round(seconds * 50)):
        app.update(0.02)
    app.draw()


def until(app, phase, limit=2000):
    for _ in range(limit):
        if app.match.phase == phase:
            return
        app.update(0.02)
    raise AssertionError(f"never reached {phase}: {app.match.phase}")


def win(app, think=0.0):
    """You take the top row; the computer's marks are wiped as they come."""
    m = app.match
    for i in (0, 1, 2):
        until(app, "play")
        wait(app, think)
        m.board[:] = ["X" if c == "X" else "" for c in m.board]
        app.place(i)
        until(app, "anim")
        for _ in range(400):
            app.update(0.02)
            if m.phase in ("play", "over"):
                break
    until(app, "over")


def stats(app):
    return dict(app.match.end.stats)


def test_a_tap_at_0_9_s_does_nothing_and_at_1_1_s_goes_on(app):
    app.start("cpu", "easy", 2)
    win(app)
    m = app.match
    spot = m.end.slots[0][0]
    wait(app, 1.0 + 0.9)
    app.click(spot)
    app.key(pg.K_RETURN)
    assert m.phase == "over"
    wait(app, 0.2)
    app.click((300, 760))                          # a tap beside the button is not a yes
    assert m.phase == "over"
    app.click(spot)
    assert m.phase == "erase"
    until(app, "intro")
    assert m.end is None and m.round == 2


def test_the_ok_key_goes_on_and_esc_still_pauses(app):
    app.start("cpu", "easy", 2)
    win(app)
    wait(app, 2.2)
    app.key(pg.K_ESCAPE)
    assert app.paused
    app.draw()
    app.key(pg.K_ESCAPE)
    app.key(pg.K_RETURN)
    assert app.match.phase == "erase"


def test_stats_of_a_round_i_won(app):
    app.start("cpu", "easy", 2)
    win(app, think=2.0)
    card = app.match.end
    assert card.title == "you win!" and card.tone == "win" and card.score == [1, 0] and card.gained == 0
    s = stats(app)
    assert int(s["moves"]) in (5, 6) and s["slowest move"] == "2 s" and s["wins in a row"] == "1"
    assert 6 <= int(s["time"].split()[0]) <= 14


def test_fastest_win_is_gold_only_when_beaten(app):
    app.start("cpu", "easy", 2)
    win(app, think=1.0)
    assert app.match.end.gold == ""                              # the first one is only remembered
    key = next(k for k in app.data["options"] if k.startswith("fast_"))
    app.data["options"][key] = 9000
    app.data["best_streak"] = 50
    app.next_round()
    win(app, think=1.0)
    assert app.match.end.gold.startswith("fastest win yet")
    assert store.load()["options"][key] < 9000


def test_school_card_has_stars_when_the_level_is_cleared(app):
    app.start("school", 0)
    m = app.match
    m.score["X"], m.result = 1, ("X", (0, 1, 2))
    app.finish_round()
    assert m.end.stars == 3 and m.end.buttons[0].label == "next level"
    wait(app, 2.5)
    app.start("school", 0)
    app.match.score["O"], app.match.result = 1, ("O", (0, 1, 2))
    app.finish_round()
    assert app.match.end.buttons[0].label == "try again" and app.match.end.stars is None
    wait(app, 2.5)


# ---------------------------------------------------------------- online

ROUND = {"w": 1, "s": 31.4, "mv": {"1": 3, "2": 2}, "slow": {"1": 6.6, "2": 3}}
PREV = {"round": 1, "mode": "classic", "n": 3, "board": "XXXOO....", "won": None, "line": [0, 1, 2], "winner": 1}


def between(version=2, starts_ms=16000, ready=(), **kw):
    kw.setdefault("rounds", [ROUND])
    v = view(seats=2, you=1, version=version, round=2, wins={"1": 1, "2": 0}, prev=PREV, turn=2,
             ready=list(ready), **kw)
    v["starts_ms"] = starts_ms
    return v


def online_round_over(app, monkeypatch, **kw):
    calls = []
    monkeypatch.setattr(app, "send", lambda name, done, **a: calls.append((name, done)))
    app.start_online(view(seats=2, you=1))
    until_live(app)
    app.apply_view(between(**kw))
    until(app, "roundover")
    return calls


def until_live(app):
    for _ in range(500):
        app.update(0.02)
        if app.match.phase in ("play", "live"):
            return
    raise AssertionError(app.match.phase)


def test_online_round_card_waits_for_the_friend(app, monkeypatch):
    calls = online_round_over(app, monkeypatch)
    m = app.match
    card = m.end
    assert card.title == "you take round 1!" and card.score == [1, 0] and card.gained == 0
    assert dict(card.stats) == {"moves": "5", "time": "31 s", "slowest move": "7 s", "wins in a row": "1"}
    wait(app, 2.2)
    app.click(card.slots[0][0])
    app.click(card.slots[0][0])
    assert [name for name, _ in calls] == ["games_ready"]
    app.apply_view(between(version=3, starts_ms=12000, ready=[1]))
    wait(app, 0.1)
    assert m.phase == "roundover" and card.wait == "waiting for p2..."
    app.apply_view(between(version=4, starts_ms=1000))
    wait(app, 0.1)
    assert m.phase in ("erase", "intro")
    until_live(app)
    assert m.end is None and m.srv_round == 2


def test_online_round_starts_by_itself_at_the_end_of_the_wait(app, monkeypatch):
    online_round_over(app, monkeypatch, starts_ms=6000)
    wait(app, 4.0)
    assert app.match.phase == "roundover"
    wait(app, 1.2)
    assert app.match.phase != "roundover"


def test_a_failed_ready_can_be_pressed_again(app, monkeypatch):
    calls = online_round_over(app, monkeypatch)
    wait(app, 2.2)
    app.key(pg.K_RETURN)
    calls[0][1](type("Call", (), {"ok": False, "error": "no connection"})())
    wait(app, 0.1)
    app.key(pg.K_RETURN)
    assert len(calls) == 2


def test_an_old_server_is_not_asked_and_the_card_closes_in_time(app, monkeypatch):
    calls = online_round_over(app, monkeypatch, starts_ms=None, rounds=None)
    assert app.match.end.stats == []
    wait(app, 2.8)
    assert app.match.phase == "roundover"
    wait(app, 0.4)
    assert app.match.phase != "roundover" and calls == []


def test_leaving_between_rounds_goes_straight_to_the_match_card(app, monkeypatch):
    online_round_over(app, monkeypatch)
    app.apply_view(view(seats=2, you=1, version=3, status="over", winner=1, reason="resign", outs={2: "resign"},
                        round=2, wins={"1": 1, "2": 0}, prev=PREV, rounds=[ROUND]))
    wait(app, 0.1)
    assert app.match.phase == "over" and app.match.end.title == "you win!"


def test_match_card_totals_marks_and_xp(app, monkeypatch):
    monkeypatch.setattr(app, "send", lambda *a, **k: None)
    beds = []
    monkeypatch.setattr(app.sounds, "music", beds.append)
    app.start_online(view(seats=2, you=1))
    v = view(seats=2, you=1, version=2, status="over", winner=1, reason="normal", wins={"1": 2, "2": 1},
             rounds=[ROUND, dict(ROUND, w=2), ROUND])
    v["players"][0].update(xp_gain=80, rank_up="chalk")
    app.apply_view(v)
    app.online_over()
    card = app.match.end
    c = app.match.colors
    assert card.score == [2, 1] and card.xp == 80 and card.pips == [c["X"], c["O"], c["X"]]
    assert dict(card.stats)["moves"] == "15" and dict(card.stats)["time"] == "1:34"
    assert "you reached chalk!" in card.lines and any("rating +5" in line for line in card.lines)
    assert beds[-1] == "win"
    assert [b.label for b in card.buttons] == ["rematch", "new game", "menu"]
    wait(app, 2.5)
    app.quit_match()
    assert beds[-1] == "menu"
