"""The card at the end of a round, a notebook page and an online match."""
import pygame as pg
import pytest

from dots import boards, endcard, logic

from test_online_view import app, view  # noqa: F401  (the fixture)


def wait(app, seconds):
    for _ in range(round(seconds * 50)):
        app.update(0.02)
    app.draw()


def until(app, *phases, limit=4000):
    for _ in range(limit):
        if app.match.phase in phases:
            return
        app.update(0.02)
    raise AssertionError(f"never reached {phases}: {app.match.phase}")


def test_turning_point_is_the_box_after_which_the_winner_stayed_ahead():
    def turn(gains, who, misere=False):
        return endcard.turning_point(gains, who, misere)
    assert turn([["a", 3, 0], ["b", 1, 2]], "a") == "never behind"
    assert turn([["b", 2, 0], ["a", 3, 1], ["a", 4, 3]], "a") == "box 5"
    assert turn([["a", 1, 0], ["b", 1, 1], ["a", 1, 2]], "a") == "box 3"
    assert turn([["a", 1, 0], ["b", 5, 1]], "a") == "-"                   # won on gold boxes, not on count
    assert turn([["b", 2, 0], ["a", 1, 1]], "a", misere=True) == "never behind"
    assert turn([["a", 1, 0]], None) == "-"


def test_a_chain_is_the_boxes_of_one_turn():
    gains = [["a", 1, 0], ["a", 2, 0], ["b", 1, 1], ["a", 2, 4], ["a", 2, 5]]
    assert endcard.longest_chain(gains, {"a"}) == 3
    assert endcard.longest_chain(gains, {"c"}) == 0


def play_out(app, board="classic"):
    """You close every box: two lines at a time are pencilled in around it, so every move takes one or more."""
    app.data["options"]["cpu_board"] = board
    app.data["options"][f"seen_{board}"] = True
    app.start("cpu", "easy")
    m = app.match
    while m.phase != "over":
        until(app, "play", "over")
        if m.phase == "over":
            break
        b = next(b for b in range(len(m.boxes)) if not m.boxes[b])
        open_sides = [e for e in logic.sides(b, m.n) if not m.lines[e]]
        for e in open_sides[1:]:
            if all(logic.drawn(m.lines, x, m.n) < 3 for x in logic.boxes_of(e, m.n)):
                m.lines[e] = "red"
        app.place(open_sides[0])
        until(app, "play", "cpu", "over")
    return m


def test_round_card_stats_and_guard(app):  # noqa: F811
    m = play_out(app)
    card = m.end
    s = dict(card.stats)
    assert set(s) == {"boxes", "longest chain", "time", "turning point"}
    assert int(s["boxes"]) == m.boxes.count("blue") and int(s["longest chain"]) >= 1
    assert card.score == [m.score["blue"], m.score["red"]]
    wait(app, 1.9)
    app.click(card.slots[0][0])
    app.key(pg.K_RETURN)
    assert m.phase == "over"
    wait(app, 0.2)
    app.click((300, 780))
    assert m.phase == "over"
    app.click(card.slots[0][0])
    assert m.phase == "erase"
    until(app, "play", "cpu")
    assert m.end is None and m.round == 2 and m.tally["g"] == []


def test_longest_chain_is_gold_only_when_beaten(app):  # noqa: F811
    m = play_out(app)
    first = app.data["options"]["chain"]
    assert first == int(dict(m.end.stats)["longest chain"]) and "chain" not in m.end.gold
    app.data["options"]["chain"] = 0
    m = play_out(app)
    assert m.end.gold.startswith("longest chain yet: ")


def test_notebook_card_has_stars(app):  # noqa: F811
    app.start("notebook", 0)
    until(app, "play")
    for mine, label, stars in ((9, "next page", 3), (3, "try again", None)):
        app.start("notebook", 0)
        until(app, "play")
        m = app.match
        m.boxes[:] = ["blue" if k < mine else "red" for k in range(len(m.boxes))]
        m.phase = "anim"
        app.after_place()
        assert m.end.buttons[0].label == label and m.end.stars == stars
        assert app.sounds._bed == ("win" if stars else "lose")
        wait(app, 2.5)


# ---------------------------------------------------------------- online

ROUND = {"w": 1, "s": 100, "mv": {"1": 9, "2": 8}, "slow": {}, "g": [["2", 2, 3], ["1", 5, 4], ["1", 4, 4], ["2", 5, 9]]}


def prev(n=1):
    return {"round": n, "mode": "classic", "n": 4, "lines": "1" * 40, "boxes": "1" * 9 + "2" * 7, "gold": [],
            "hl": [], "winner": 1, "points": {"1": 9, "2": 7}, "cards": {}, "blots": {}, "cards_done": {}}


def series(version, starts_ms=16000, ready=(), **top):
    v = view(version=version)
    v.update(best=3, starts_ms=starts_ms, **top)
    v["state"].update(round=2, best=3, wins={"1": 1}, prev=prev(), rounds=[ROUND], ready=list(ready))
    return v


def test_online_round_card_waits_then_goes_on(app, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(app, "send", lambda name, done, **a: calls.append(name))
    first = view()
    first["best"] = 3
    app.start_online(first)
    until(app, "play", "live")
    app.apply_view(series(2))
    until(app, "between")
    m, card = app.match, app.match.end
    assert card.score == [1, 0] and card.title == "you take round 1"
    assert dict(card.stats) == {"boxes": "9", "longest chain": "9", "time": "1:40", "turning point": "box 7"}
    wait(app, 2.2)
    app.key(pg.K_RETURN)
    assert calls == ["games_ready"]
    app.apply_view(series(3, 9000, [1]))
    wait(app, 0.1)
    assert m.phase == "between" and card.wait == "waiting for p2..."
    app.apply_view(series(4, 900))
    wait(app, 0.1)
    assert m.phase == "erase"
    until(app, "play", "live")
    assert m.end is None and not any(m.boxes)


def test_match_card_of_one_round_shows_the_points(app):  # noqa: F811
    app.start_online(view())
    v = view(status="over", winner=1, reason="normal", version=2)
    v["state"].update(round=1, best=1, wins={"1": 1}, prev=prev(), rounds=[ROUND])
    v["players"][0].update(xp_gain=60, rank_up="chalk")
    app.apply_view(v)
    app.online_over()
    card = app.match.end
    assert card.score == [9, 7] and card.pips == [] and card.xp == 60
    assert "turning point" in dict(card.stats) and "you reached chalk!" in card.lines
    wait(app, 2.5)


def test_match_card_of_a_series_has_a_mark_per_round_and_totals(app):  # noqa: F811
    app.start_online(view())
    v = view(status="over", winner=1, reason="normal", version=2)
    v["best"] = 3
    v["state"].update(round=3, best=3, wins={"1": 2, "2": 1}, prev=prev(3), rounds=[ROUND, dict(ROUND, w=2), ROUND])
    app.apply_view(v)
    app.online_over()
    card, c = app.match.end, app.match.colors
    assert card.score == [2, 1] and card.pips == [c["blue"], c["red"], c["blue"]]
    assert dict(card.stats) == {"boxes": "27", "longest chain": "9", "time": "5:00", "best round": "9 boxes"}
    wait(app, 2.5)


def test_teams_count_both_partners(app):  # noqa: F811
    v = view(seats=4, you=3)
    v["state"].update(teams=True)
    app.start_online(v)
    v = view(seats=4, you=3, status="over", winner=1, reason="normal", version=2)
    v["state"].update(teams=True, best=1, wins={"1": 1}, prev=dict(prev(), points={"1": 20, "2": 16}),
                      rounds=[dict(ROUND, g=[["1", 9, 1], ["3", 11, 2], ["2", 16, 3]])])
    app.apply_view(v)
    app.online_over()
    assert dict(app.match.end.stats)["boxes"] == "20" and app.match.end.score == [20, 16]
    assert boards.NAMES["teams"] == "teams"
