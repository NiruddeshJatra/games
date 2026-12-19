"""How the game reads the server's match view (no network: views are made up here)."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from tictactoe import game, store  # noqa: E402
from engine import net  # noqa: E402


def view(seats=3, you=2, turn=1, status="playing", board=None, winner=None, reason=None, outs=None, bots=(),
         ms_left=12000, version=1, **state):
    n = state.pop("n", {2: 3, 3: 4, 4: 5}[seats])
    marks = {str(k): "XOTS"[k - 1] for k in range(1, seats + 1)}
    players = []
    for k in range(1, seats + 1):
        bot = k in bots
        players.append({"seat": k, "username": None if bot else f"p{k}", "rating": None if bot else 1000 + k,
                         "bot": bot, "out": (outs or {}).get(k), "delta": 5 if k == winner else -3,
                         "rematch": False, "mark": marks[str(k)]})
    return {"id": "m1", "game": "tictactoe", "kind": "quick", "code": None, "seats": seats, "status": status,
            "you": you, "turn": turn, "version": 1, "winner": winner, "end_reason": reason,
            "ms_left": ms_left, "waited_ms": 0, "host": False, "players": players, "rating": 1002,
            "next_match": None, "version": version,
            "state": {"n": n, "board": board or "." * (n * n), "marks": marks, "last": None, "line": None,
                      "mode": "classic", "rmode": "classic", "round": 1, "k": 3,
                      "wins": {str(k): 0 for k in range(1, seats + 1)}, "miss": {}, "prev": None,
                      "inround": list(range(1, seats + 1)), "outlines": [], "order": {}, **state}}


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


def frames(app, count=None, until=None):
    for _ in range(count or (600 if until else 1)):
        app.update(1 / 30)
        app.draw()
        if until and until():
            return
    assert until is None, f"never got there: {app.match.phase}"


# ---------------------------------------------------------------- modes, rounds, the clock

def test_lobby_mode_cycles_and_is_sent(app, monkeypatch):
    calls = []
    monkeypatch.setattr(net, "rpc", lambda name, **kw: calls.append((name, kw)) or net.Call())
    app.account = {"username": "me", "token": "t"}
    app.players = 3
    app.go("lobby")
    mode_button = next(b for b in app.buttons if b.label.startswith("mode:"))
    assert mode_button.label == "mode: mixed"
    seen = []
    for _ in range(5):
        app.press(mode_button)
        seen.append(mode_button.label)
    assert "mode: ultimate" not in seen and seen[-1] == "mode: mixed"     # no ultimate for 3
    app.press(mode_button)
    app.quick_match()
    sent = [kw for name, kw in calls if name == "games_quick_match"][0]
    assert sent["p_mode"] == "classic" and app.data["options"]["online_mode"] == "classic"
    app.draw()


def test_a_new_round_shows_the_last_and_draws_the_next_board(app):
    app.start_online(view(seats=2, you=1))
    frames(app, until=lambda: app.match.phase in ("play", "live"))
    prev = {"round": 1, "mode": "classic", "n": 3, "board": "XXXOO....", "won": None, "line": [0, 1, 2],
            "winner": 1}
    app.apply_view(view(seats=2, you=1, version=2, n=5, rmode="gravity", k=4, gravity=True, round=2,
                        wins={"1": 1, "2": 0}, prev=prev, turn=2))
    frames(app, until=lambda: app.match.phase == "roundover")
    m = app.match
    assert m.banner == "you take round 1!" and m.board[:3] == ["X", "X", "X"]
    frames(app, 400, until=lambda: m.phase in ("play", "live"))
    assert m.n == 5 and m.rules["gravity"] and m.srv_round == 2
    assert app.target(0) == 20                     # marks fall to the bottom


def test_vanishing_rubs_out_without_redrawing(app, monkeypatch):
    app.start_online(view(seats=2, you=1, rmode="vanishing", vanish=3, cap=20))
    frames(app, until=lambda: app.match.phase in ("play", "live"))
    app.apply_view(view(seats=2, you=1, version=2, rmode="vanishing", vanish=3, cap=20, board="XO.......",
                        order={"1": [0], "2": [1]}))
    frames(app, 60)
    monkeypatch.setattr(app, "redraw_board", lambda *a: pytest.fail("redrew the board"))
    app.apply_view(view(seats=2, you=1, version=3, rmode="vanishing", vanish=3, cap=20, board=".O..X....",
                        order={"1": [4], "2": [1]}))
    frames(app, 60)
    assert app.match.board[0] == "" and app.match.board[4] == "X" and app.match.order == {"X": [4], "O": [1]}


def test_online_ultimate_keeps_you_in_the_lit_board(app):
    app.start_online(view(seats=2, you=1, n=9, rmode="ultimate", won="........."))
    m = app.match
    assert m.n == 9 and m.rules is None and m.is_ultimate
    frames(app, until=lambda: m.phase in ("play", "live"))
    board = ["."] * 81
    board[40] = "O"
    app.apply_view(view(seats=2, you=1, version=2, n=9, rmode="ultimate", board="".join(board),
                        won="X........", forced=4))
    frames(app, 2)
    assert m.won[0] == "X" and m.forced == 4
    assert app.target(30) == 30 and app.target(2) is None


def test_skipped_turns_are_named(app):
    app.start_online(view(seats=3, you=1))
    app.apply_view(view(seats=3, you=1, version=2, miss={"2": 1}))
    assert app.match.note == "time's up: p2 skipped"
    app.apply_view(view(seats=3, you=1, version=3, miss={"2": 0, "1": 2}))
    assert app.match.note == "time's up: turn skipped (2 of 3)"


def test_the_clock_hides_the_grace_and_waits_while_a_round_is_drawn(app):
    app.start_online(view(seats=2, you=1, ms_left=8000))
    assert app.clock_left() == 6                                # 8 s to the server's deadline, 2 of them grace
    app.now += 3
    assert app.clock_left() == 3
    app.start_online(view(seats=2, you=1, ms_left=16000))      # the 4 s pause before a round
    assert app.clock_left() == 10
    app.now += 3.5
    assert app.clock_left() == 10                               # still waiting at full
    app.now += 2
    assert app.clock_left() == 9
    app.start_online(view(seats=2, you=1, n=9, rmode="ultimate", won=".........", ms_left=10000))
    assert app.clock_left() == 8


def test_misere_line_puts_a_player_out_of_the_round(app):
    app.start_online(view(seats=3, you=1, rmode="misere", misere=True, k=2))
    frames(app, until=lambda: app.match.phase in ("play", "live"))
    app.apply_view(view(seats=3, you=1, version=2, rmode="misere", misere=True, k=2, board="OO..............",
                        inround=[1, 3], outlines=[[0, 1]]))
    frames(app, 2)
    assert app.match.note == "p2 made a line: out this round" and app.match.inround == {1, 3}


def test_a_mixed_match_opens_with_its_card(app):
    app.data["options"].pop("seen_mixed", None)
    app.start_online(view(seats=2, you=1, mode="mixed", rmode="gravity", n=5, k=4, gravity=True))
    assert app.card == "mixed"
    app.close_card()
    assert app.card_mode() == "gravity"


def test_a_card_left_open_closes_before_the_turn_runs_out(app):
    app.data["options"].pop("seen_classic", None)
    app.start_online(view(seats=2, you=1, turn=1, ms_left=12000))
    assert app.card == "classic"
    frames(app, until=lambda: app.match.phase == "play")
    assert app.card == "classic"                                # time to read it
    app.match.deadline = app.now + 6.5                          # 4.5 s left on the clock
    frames(app, 1)
    assert app.card is None and app.data["options"]["seen_classic"]


def test_a_misere_line_is_drawn_in_its_maker_s_colour(app, monkeypatch):
    app.start_online(view(seats=3, you=1, rmode="misere", misere=True, k=2))
    frames(app, until=lambda: app.match.phase in ("play", "live"))
    struck = []
    monkeypatch.setattr(app, "strike", lambda line, mark, n=None, color=None: struck.append(mark))
    prev = {"round": 1, "mode": "misere", "n": 4, "board": "TT..............", "won": None, "line": [0, 1],
            "winner": 1}
    app.apply_view(view(seats=3, you=1, version=2, round=2, prev=prev, rmode="misere", misere=True, k=2))
    frames(app, until=lambda: app.match.phase == "roundover")
    assert struck == ["T"]


def test_series_score_in_the_result(app):
    app.start_online(view(seats=2, you=1))
    app.apply_view(view(seats=2, you=1, version=2, status="over", winner=1, reason="normal",
                        wins={"1": 3, "2": 1}))
    app.online_over()
    assert app.match.reason == "rounds 3-1"
    app.draw()
