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


def test_server_lines_are_inked_on_the_page(app):
    app.start_online(view(lines=put(put("." * 40, 0, "2"), 30, "1")))
    settle(app)
    assert pg.mask.from_surface(app.layer).count() > 0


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


# ---------------------------------------------------------------- boards, series, tools (0009)

from dots import boards  # noqa: E402
from dots.ui import box_rect  # noqa: E402


class FakeCall:
    done, ok, data, error, hint = False, False, None, "", None


@pytest.fixture
def sent(monkeypatch):
    """Every server call the game makes, as (name, args); nothing reaches the network."""
    calls = []

    def rpc(name, timeout=None, **args):
        calls.append((name, args))
        return FakeCall()
    monkeypatch.setattr(net, "rpc", rpc)
    return calls


def moves(sent):
    return [args["p_move"] for name, args in sent if name == "games_move"]


def view2(state=None, mine=None, best=1, mode="classic", **kw):
    """A 0009 view: the base view plus the new state keys, the caller's secrets and the series."""
    v = view(**kw)
    v["state"].update({"mode": mode, "rmode": mode, "round": 1, "best": best, "need": (best + 1) // 2,
                       "wins": {}, "pts": {}, "gold": [], "hl": [], "clock": 15, "misere": False,
                       "teams": False, "phase": "play", "miss": {}, "tools": {}, "cards_done": {},
                       "prev": None})
    v["state"].update(state or {})
    v["best"], v["mode"] = best, mode
    v["mine"] = mine or {"cards": None, "blot": None}
    return v


def test_cut_and_predrawn_lines_come_from_the_server(app, sent):
    n = 5
    lines, boxes = "." * logic.edge_count(n), put("." * 25, 12, "#")
    for e in logic.sides(12, n):
        lines = put(lines, e, "#")
    lines = put(lines, 0, "~")
    app.start_online(view2(state={"n": n, "lines": lines, "boxes": boxes, "rmode": "shapes"}))
    settle(app)
    m = app.match
    assert m.n == 5 and m.cut
    assert m.boxes[12] == logic.BLOCK and m.lines[0] == logic.INKED
    assert all(m.lines[e] == logic.BLOCK for e in logic.sides(12, n))


def test_a_blotted_box_is_nobodys(app, sent):
    app.start_online(view2())
    settle(app)
    lines = "." * 40
    for e in logic.sides(0, 4):
        lines = put(lines, e, "2")
    app.apply_view(view2(turn=1, lines=lines, boxes=put("." * 16, 0, "x"), version=2))
    settle(app)
    m = app.match
    assert m.boxes[0] == boards.BLOT and m.taken == {"blue": 0, "red": 0}


def test_gold_and_highlighted_boxes_count_two(app, sent):
    lines = "." * 40
    for b in (0, 1):
        for e in logic.sides(b, 4):
            lines = put(lines, e, "1")
    app.start_online(view2(state={"gold": [0], "hl": [1]}, lines=lines, boxes="11" + "." * 14))
    settle(app)
    assert app.match.taken["blue"] == 4 and app.match.gold == {0} and app.match.hl == {1}


def test_blot_phase_tap_picks_a_box(app, sent):
    app.start_online(view2(state={"phase": "blot", "rmode": "blots"}))
    app.close_card()
    settle(app)
    m = app.match
    assert m.phase == "blot"
    app.click(box_rect(5, m.n).center)
    assert moves(sent) == [{"blot": 5}]


def test_mine_shows_my_cards_and_my_blot(app, sent):
    app.start_online(view2(mine={"cards": ["O", "I"], "blot": 3}, state={"cards_done": {"1": ["O"]}}))
    settle(app)
    m = app.match
    assert m.cards == {"blue": ["O", "I"]} and m.blots == {"blue": 3}
    assert m.done_cards["blue"] == ["O"]


def test_ink_tools_send_moves(app, sent):
    lines = put("." * 40, 0, "2")
    tools = {"1": {"eraser": True, "highlight": True}, "2": {"eraser": True, "highlight": True}}
    app.start_online(view2(state={"tools": tools, "rmode": "tools"}, lines=lines))
    app.close_card()
    settle(app)
    m = app.match
    assert m.phase == "play" and app.tool_buttons()
    app.arm("highlight")
    app.use_armed(box_rect(2, m.n).center)
    assert moves(sent)[-1] == {"tool": "highlight", "box": 2}
    m.move_call = None
    settle(app, 0.2)
    app.arm("eraser")
    assert app.use_tool("eraser", 0)
    assert moves(sent)[-1] == {"tool": "eraser", "edge": 0}


def test_a_missed_turn_says_a_line_was_drawn(app, sent):
    app.start_online(view2())
    settle(app)
    app.apply_view(view2(state={"miss": {"1": 1}}, lines=put("." * 40, 3, "1"), turn=2, version=2))
    settle(app, 0.2)
    m = app.match
    assert m.callout == "time's up: a line was drawn for you (1 of 3)" and m.callout_until > app.now


def test_header_names_the_round_series_and_board(app, sent):
    app.start_online(view2(state={"round": 2, "rmode": "gold"}, best=3, mode="mixed"))
    assert app.series_line() == "round 2 · best of 3 · gold boxes"
    app.start_online(view2())
    assert app.series_line() == "round 1"


def test_next_round_shows_the_last_board_then_a_new_one(app, sent):
    app.start_online(view2(best=3))
    settle(app)
    full = "1" * 16
    lines = "1" * 40
    prev = {"round": 1, "mode": "classic", "n": 4, "lines": lines, "boxes": full, "gold": [], "hl": [],
            "winner": 1, "points": {"1": 16, "2": 0}, "cards": {}, "blots": {}, "cards_done": {}}
    app.apply_view(view2(state={"round": 2, "wins": {"1": 1}, "prev": prev}, best=3, version=5))
    settle(app, 0.3)
    m = app.match
    assert m.phase == "between" and all(m.boxes)
    assert m.callout == "you take round 1"
    settle(app, 3.5)
    assert m.loaded == ("m1", 2) and not any(m.boxes)


def test_lobby_board_and_series_length(app, sent):
    app.account = {"username": "p1", "token": "t"}
    app.go("lobby")
    board = next(b for b in app.buttons if b.label.startswith("board:"))
    best = next(b for b in app.buttons if b.label.startswith("best of"))
    assert board.label == "board: classic" and best.label == "best of 1"
    while app.online_board != "tools":
        app.press(board)
    app.press(best)
    assert app.online_best == 3 and best.label == "best of 3"
    app.invite()
    name, args = sent[-1]
    assert name == "games_create_room" and args["p_mode"] == "tools" and args["p_best"] == 3
    app.request = None
    app.quick_match()                       # quick match has classic and the board of the week only
    assert sent[-1][1]["p_mode"] == "classic"
    app.request = None
    while app.online_board != boards.week_mode():
        app.press(board)
    app.quick_match()
    assert sent[-1][1]["p_mode"] == boards.week_mode()


def test_end_screen_reveals_secrets_and_the_series(app, sent):
    app.start_online(view2(state={"round": 3}, best=3))
    settle(app)
    prev = {"round": 3, "mode": "blueprints", "n": 4, "lines": "1" * 40, "boxes": "1" * 16, "gold": [],
            "hl": [], "winner": 1, "points": {}, "cards": {"1": ["O"], "2": ["T", "L"]},
            "blots": {"2": 5}, "cards_done": {"1": ["O"]}}
    app.apply_view(view2(state={"round": 3, "wins": {"1": 2, "2": 1}, "prev": prev}, best=3, status="over",
                         winner=1, reason="normal", version=9, lines="1" * 40, boxes="1" * 16))
    settle(app, 10)                         # 40 lines are inked one after another
    m = app.match
    assert m.phase == "over" and m.banner == "you win!"
    assert m.cards["red"] == ["T", "L"] and m.blots["red"] == 5
    assert "series 2-1" in m.hint


def test_teams_banner(app, sent):
    app.start_online(view2(seats=4, you=3, state={"teams": True}, mode="teams"))
    app.apply_view(view2(seats=4, you=3, state={"teams": True}, mode="teams", status="over", winner=1,
                         reason="normal", version=2))
    settle(app)
    assert app.match.banner == "your team wins!"
