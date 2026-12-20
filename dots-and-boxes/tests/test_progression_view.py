"""Progression on the Dots & Boxes screens: the lobby, the match and the end (views are made up here)."""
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


def refused(error):
    call = net.Call()
    call.done, call.ok, call.error = True, False, error
    return call


def signed_in_lobby(app):
    app.account = {"username": "me", "token": "t"}
    app.go("lobby")


CHALLENGE = {"id": "c1", "from": "p1", "game": "dots", "mode": "classic", "code": "ABCD"}


# ---------------------------------------------------------------- the lobby

def test_lobby_asks_for_progress(app, monkeypatch):
    calls = calls_to(monkeypatch)
    signed_in_lobby(app)
    sent = [kw for name, kw in calls if name == "games_lobby"]
    assert sent and sent[0]["p_game"] == "dots" and sent[0]["p_token"] == "t"


def test_lobby_shows_goals_and_crown(app, monkeypatch):
    calls_to(monkeypatch)
    signed_in_lobby(app)
    goals = [{"key": "win", "period": "day", "target": 2, "progress": 1, "done": False},
             {"key": "win_dots", "period": "day", "target": 1, "progress": 1, "done": True},
             {"key": "play", "period": "week", "target": 15, "progress": 3, "done": False}]
    app.got_lobby(answered(lobby_info(goals, crown={"holder": "nj35", "defences": 2, "days": 3})))
    app.draw()
    assert app.goal_lines() == ["win 2 matches  1/2", "win a match of dots & boxes  1/1",
                                "this week: play 15 matches  3/15"]
    assert app.crown_line() == "crown: nj35  ·  3 days  ·  2 defences"
    app.got_lobby(answered(lobby_info(crown=None)))
    assert app.crown_line() == "crown: up for grabs"


def test_lobby_still_has_board_and_series_choices(app, monkeypatch):
    calls_to(monkeypatch)
    signed_in_lobby(app)
    app.got_lobby(answered(lobby_info()))
    labels = [b.label for b in app.buttons]
    assert any(label.startswith("board: ") for label in labels) and "best of 1" in labels
    assert "quick match" in labels and "back" in labels


def test_lobby_buttons_do_not_overlap(app, monkeypatch):
    calls_to(monkeypatch)
    signed_in_lobby(app)
    app.got_lobby(answered(lobby_info(challenges=[CHALLENGE])))
    rects = [b.rect for b in app.buttons]
    assert not any(a.colliderect(b) for i, a in enumerate(rects) for b in rects[i + 1:])
    assert all(r.bottom <= 800 for r in rects)


def test_challenge_banner_buttons(app, monkeypatch):
    calls = calls_to(monkeypatch)
    signed_in_lobby(app)
    app.got_lobby(answered(lobby_info(challenges=[CHALLENGE])))
    labels = [b.label for b in app.buttons]
    assert "play p1" in labels and "not now" in labels
    app.draw()
    app.press(next(b for b in app.buttons if b.label == "play p1"))
    sent = [kw for name, kw in calls if name == "games_answer_challenge"]
    assert sent == [{"p_token": "t", "p_challenge": "c1", "p_yes": True}]


def test_not_now_drops_the_banner(app, monkeypatch):
    calls = calls_to(monkeypatch)
    signed_in_lobby(app)
    app.got_lobby(answered(lobby_info(challenges=[CHALLENGE])))
    app.press(next(b for b in app.buttons if b.label == "not now"))
    app.request[1](answered({}))
    assert [kw["p_yes"] for name, kw in calls if name == "games_answer_challenge"] == [False]
    assert not any(b.label in ("play p1", "not now") for b in app.buttons)


def test_failed_answer_keeps_the_banner_unless_gone(app, monkeypatch):
    calls_to(monkeypatch)
    signed_in_lobby(app)
    app.got_lobby(answered(lobby_info(challenges=[CHALLENGE])))
    app.press(next(b for b in app.buttons if b.label == "play p1"))
    app.request[1](refused("no connection"))
    assert any(b.label == "play p1" for b in app.buttons) and app.message == "no connection"
    app.press(next(b for b in app.buttons if b.label == "play p1"))
    app.request[1](refused("that challenge is gone"))
    assert not any(b.label == "play p1" for b in app.buttons)


def test_signing_out_forgets_the_lobby(app, monkeypatch):
    calls_to(monkeypatch)
    signed_in_lobby(app)
    app.got_lobby(answered(lobby_info()))
    app.sign_out()
    assert app.lobby_info is None
    app.got_lobby(answered(lobby_info()))
    app.signed_out()
    assert app.lobby_info is None


# ---------------------------------------------------------------- the match

def two_player(app, seats=None, **extra):
    v = view(seats=2, you=2)
    for p in v["players"]:
        p.update((seats or {}).get(p["seat"], {}))
    for key in ("h2h", "crown"):
        if key in extra:
            v[key] = extra[key]
    app.start_online(v)
    return v


def test_rank_under_names(app):
    two_player(app, {1: {"rank": "chalk"}, 2: {"rank": "chalk dust"}})
    assert app.header_sub(1) == "1001 · chalk"
    assert app.header_sub(2) == "1002 · chalk dust"      # your own rating comes from the view
    app.draw()


def test_rank_alone_when_four_share_the_top(app):
    v = view(seats=4, you=1)
    v["players"][1]["rank"] = "ink"
    app.start_online(v)
    assert app.header_sub(2) == "ink"
    assert app.header_sub(3) == "1003"                   # no rank in the view: the rating
    app.draw()


def test_looks_colour_a_players_ink(app):
    from dots.ui import INK, LOOK_INK
    two_player(app, {1: {"look": "rose"}})
    assert app.match.colors["blue"] == LOOK_INK["rose"] and app.match.colors["red"] == INK["red"]
    two_player(app, {1: {"look": "rose"}, 2: {"look": "rose"}})
    assert app.match.colors["blue"] == LOOK_INK["rose"] and app.match.colors["red"] == INK["red"]
    two_player(app, {1: {"look": "mystery"}})
    assert app.match.colors["blue"] == INK["blue"]
    app.draw()


def test_h2h_line(app):
    two_player(app, h2h={"you": 3, "them": 1, "draws": 0})
    assert app.h2h_line() == "you lead 3-1"
    two_player(app, h2h={"you": 1, "them": 1, "draws": 2})
    assert app.h2h_line() == "level 1-1"
    two_player(app, h2h={"you": 0, "them": 2, "draws": 0})
    assert app.h2h_line() == "p1 leads 2-0"
    two_player(app, h2h={"you": 0, "them": 0, "draws": 0})
    assert app.h2h_line() == "first meeting"
    two_player(app)
    assert app.h2h_line() is None
    app.draw()


def test_stickers_sit_off_the_board(app):
    from dots.ui import BOARD
    two_player(app)
    for _, rect in app.sticker_spots():
        assert not rect.colliderect(BOARD) and rect.right <= 600


def test_sticker_sends_and_floats(app, monkeypatch):
    calls = calls_to(monkeypatch)
    app.account = {"username": "me", "token": "t"}
    two_player(app)
    app.match.phase = "live"
    key, rect = app.sticker_spots()[0]
    app.click(rect.center)
    sent = [kw for name, kw in calls if name == "games_react"]
    assert sent and sent[0]["p_sticker"] == key and sent[0]["p_match"] == "m1"
    assert not any(name == "games_move" for name, _ in calls)
    v = view(seats=2, you=2, version=2)
    v["players"][0].update(sticker="fire", sticker_ms=500)
    app.apply_view(v)
    assert app.sticker_rows() == [(1, "fire")]
    app.draw()
    v = view(seats=2, you=2, version=3)
    v["players"][0].update(sticker="fire", sticker_ms=2500)
    app.apply_view(v)
    assert app.sticker_rows() == []


def test_a_sticker_answer_updates_the_match(app, monkeypatch):
    calls_to(monkeypatch)
    app.account = {"username": "me", "token": "t"}
    two_player(app)
    app.match.phase = "live"
    app.send_sticker("gg")
    v = view(seats=2, you=2, version=5)
    v["players"][1].update(sticker="gg", sticker_ms=0)
    app.match.react_call = answered(v)
    app.update(1 / 30)
    assert app.match.react_call is None and app.match.version == 5


# ---------------------------------------------------------------- the end screen and the profile

def finished(app, winner, you=2, bots=(), me=None, **top):
    app.account = {"username": "me", "token": "t"}
    app.start_online(view(seats=2, you=you, bots=bots))
    v = view(seats=2, you=you, status="over", winner=winner, reason="normal", version=2, bots=bots)
    next(p for p in v["players"] if p["seat"] == you).update(me or {})
    v.update(top)
    app.apply_view(v)
    app.online_over()
    return v


def test_end_screen_xp_and_rank_up(app):
    finished(app, 2, me={"xp_gain": 80, "rank_up": "chalk",
                         "goals_done": [{"key": "win", "period": "day", "target": 2}]})
    assert "+80 xp" in app.match.hint
    assert app.match.cheers == ["you reached chalk!", "goal done: win 2 matches +50"]
    app.draw()


def test_crown_banner(app):
    finished(app, 2, crown="taken")
    assert "you took the crown" in app.match.cheers
    finished(app, 1, crown="defended")
    assert "p1 kept the crown" in app.match.cheers


def test_revenge_button_only_after_a_loss_to_a_person(app, monkeypatch):
    calls = calls_to(monkeypatch)
    finished(app, 2)
    assert "revenge" not in [b.label for b in app.over_buttons]
    finished(app, 1, bots=(1,))
    assert "revenge" not in [b.label for b in app.over_buttons]
    finished(app, 1)
    button = next(b for b in app.over_buttons if b.label == "revenge")
    app.draw()
    app.press(button)
    assert [kw for name, kw in calls if name == "games_revenge"] == [{"p_token": "t", "p_match": "m1"}]
    app.request[1](answered(view(seats=2, you=1, status="waiting") | {"id": "r1", "kind": "room", "code": "WXYZ"}))
    assert app.scene == "waiting" and app.watch == "r1"


def test_profile_xp_and_looks(app, monkeypatch):
    calls = calls_to(monkeypatch)
    app.account = {"username": "me", "token": "t"}
    app.go("profile")
    app.got_profile({"username": "me", "joined": "2026-12-01", "xp": 1000, "rank": "pencil", "look": "classic",
                     "games": {}})
    assert app.look_states() == [("classic", True, ""), ("rose", True, ""), ("sky", True, ""),
                                 ("mint", False, "opens at ink"), ("gold", False, "opens at gold ink")]
    app.draw()
    app.press(next(b for b in app.buttons if b.label == "mint"))
    assert not any(name == "games_set_look" for name, _ in calls) and "ink" in app.message
    app.press(next(b for b in app.buttons if b.label == "sky"))
    assert [kw for name, kw in calls if name == "games_set_look"] == [{"p_token": "t", "p_look": "sky"}]
    app.request[1](answered({"look": "sky"}))
    assert app.profile["look"] == "sky" and next(b for b in app.buttons if b.label == "sky").on


def test_online_end_screen_has_no_help_spot(app):
    from dots.game import HELP_SPOT
    finished(app, 2)                         # a win: three buttons, the "?" spot is bare
    app.click(HELP_SPOT)
    assert not app.card
    app.draw()
