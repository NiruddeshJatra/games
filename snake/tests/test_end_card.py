"""The card at the end of a round, a level, a practice run and an online match."""
import random

import pygame as pg

from lcd import logic

from test_online_view import app, view  # noqa: F401  (the fixture)


def wait(app, seconds):
    for _ in range(round(seconds * 50)):
        app.update(0.02)
    app.draw()


def board(*bodies, **top):
    """A board with these snakes, heads first."""
    state = logic.new_game(len(bodies), random.Random(1))
    for k, body in enumerate(bodies):
        state["snakes"][str(k + 1)]["body"] = [list(c) for c in body]
    return dict(state, **top)


def test_how_a_snake_crashed():
    names = {1: "you", 2: "bo"}
    away = [[20, 20], [20, 21]]
    assert logic.crash(board([[30, 5], [29, 5]], away), "1", names) == "hit the wall"
    assert logic.crash(board([[4, 4], [5, 4]], away, walls=[[4, 4]]), "1", names) == "hit the wall"
    assert logic.crash(board([[0, 5], [1, 5]], away, rings=1), "1", names) == "walls closed in"
    assert logic.crash(board([[5, 5], [5, 6], [6, 6], [5, 5]], away), "1", names) == "bit yourself"
    assert logic.crash(board([[20, 21], [21, 21]], away), "1", names) == "hit bo"
    assert logic.crash(board([[20, 20], [21, 20]], away), "1", names) == "head to head"


def crash_now(app):
    """Your snake is about to leave the board; the computer's is far away."""
    m = app.match
    m.count = 0
    app.update(0.01)
    m.state["snakes"]["1"].update(body=[[29, 5], [28, 5], [27, 5], [26, 5], [25, 5]], dir=[1, 0], next=[1, 0])
    for _ in range(200):
        if m.phase == "over":
            break
        app.update(0.02)
    return m


def test_round_card_waits_for_the_button(app):  # noqa: F811
    app.start("cpu", "easy")
    m = crash_now(app)
    card = m.end
    s = dict(card.stats)
    assert card.title == "computer wins" and card.score == [0, 1] and card.gained == 1
    assert s["length"] == "5" and s["you"] == "hit the wall" and set(s) == {"length", "food", "time", "you"}
    wait(app, 1.9)
    app.key(pg.K_RETURN)
    app.click(card.slots[0][0])
    assert m.phase == "over"
    wait(app, 0.2)
    app.click((300, 780))
    assert m.phase == "over"
    app.key(pg.K_RETURN)
    assert m.phase == "count" and m.end is None and m.round == 2 and m.tally["food"] == 0


def test_longest_snake_is_gold_only_when_beaten(app):  # noqa: F811
    app.start("cpu", "easy")
    assert crash_now(app).end.gold == ""
    app.next_round()
    assert crash_now(app).end.gold == ""
    app.data["options"]["longest_snake"] = 4
    app.next_round()
    assert crash_now(app).end.gold == "longest snake yet: 5"


def test_practice_and_level_cards(app):  # noqa: F811
    app.start("practice")
    m = app.match
    m.count = 0
    app.update(0.01)
    m.state["snakes"]["1"].update(body=[[27, 10], [27, 11], [28, 11], [28, 10], [28, 9]], dir=[1, 0], next=[1, 0])
    m.state["food"] = [[0, 0]]
    app.update(logic.TICK * 1.01)
    assert dict(m.end.stats)["you"] == "bit yourself" and m.end.buttons[0].label == "go again"
    wait(app, 2.2)
    for done, label, stars in (("clear", "next level", 3), ("crash", "try again", None)):
        app.start("solo", 0)
        m = app.match
        m.run.done, m.run.eaten = done, 10 if done == "clear" else 4
        app.finish_level()
        assert m.end.buttons[0].label == label and m.end.stars == stars
        assert dict(m.end.stats)["food"] == f"{m.run.eaten} of 10"
        assert app.sounds._bed == ("win" if done == "clear" else "lose")
        wait(app, 2.2)
        app.next_round()
        assert app.sounds._bed is None                      # the next try starts quiet


def test_online_match_card(app, monkeypatch):  # noqa: F811
    beds = []
    monkeypatch.setattr(app.sounds, "music", beds.append)
    app.start_online(view(you=2, host=False))
    m = app.match
    start = board([[7, 7], [6, 7], [5, 7]], [[22, 22], [23, 22], [24, 22]])
    m.chan.inbox.append(("state", {"s": start, "c": 100.0, "n": 0}))
    wait(app, 0.1)
    ate = board([[7, 7], [6, 7], [5, 7]], [[22, 22], [23, 22], [24, 22]])
    ate["snakes"]["2"]["grow"] = 2
    m.chan.inbox.append(("state", {"s": ate, "c": 60.0, "n": 0}))
    wait(app, 0.1)
    v = view(you=2, host=False, status="over", winner=2, version=2)
    v["players"][1]["xp_gain"] = 60
    app.apply_view(v)
    wait(app, 0.1)
    card = m.end
    assert card.score == [1, 0] and card.xp == 60 and beds[-1] == "win"
    assert dict(card.stats) == {"length": "5", "food": "1", "time": "1:00", "you": "still moving"}
    assert [b.label for b in card.buttons] == ["rematch", "new game", "menu"]
    wait(app, 2.5)
    app.apply_view(dict(v, version=3, next_match="m2"))
    app.update(0.02)
    assert m.end is None and beds[-1] is None and m.tally["food"] == 0
