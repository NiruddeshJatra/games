"""The card at the end of a safe, a lock and a match."""
import pygame as pg

from safe import endcard, logic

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


def crack(app, misses=(50,)):
    """You crack the safe after these misses; the computer's guesses in between are misses too."""
    m = app.match
    m.secret = 0                                            # the computer may start: it must not crack it
    until(app, "play")
    m.secret = 40
    for g in (*misses, 40):
        until(app, "play")
        m.state.update(lo=1, hi=100)
        for ch in str(g):
            app.press(ch)
        app.press("ok")
        until(app, "cpu", "cracked", "over")
        if m.phase == "cpu":
            m.state.update(lo=1, hi=100)
            app.place(2, 90)
    return m


def test_round_entry_counts_guesses_and_the_closest_miss():
    log = [{"s": 1, "g": 50, "r": "down"}, {"s": 2, "g": 25, "r": "up"}, {"s": 1, "g": 43, "r": "down"},
           {"s": 2, "g": 40, "r": "hit"}]
    assert endcard.round_entry(log, 9.0) == {"w": 2, "s": 9.0, "mv": {"1": 2, "2": 2}, "miss": {"1": 3, "2": 15}}


def test_round_card_waits_for_the_button(app):  # noqa: F811
    app.start("cpu", "easy")
    m = crack(app, (50, 43))
    assert m.phase == "cracked"
    card = m.end
    s = dict(card.stats)
    assert s["your guesses"] == "3" and s["closest miss"] == "off by 3" and s["wins in a row"] == "1"
    assert card.score == [1, 0] and "the safe opened on 40" in card.lines
    wait(app, 1.9)
    app.key(pg.K_RETURN)
    app.click(card.slots[0][0])
    assert m.phase == "cracked"
    wait(app, 5)                                            # no timer any more
    assert m.phase == "cracked"
    app.click((20, 300))
    assert m.phase == "cracked"
    app.click(card.slots[0][0])
    assert m.phase == "intro" and m.end is None and m.state["round"] == 2


def test_fewest_guesses_is_gold_only_when_beaten(app):  # noqa: F811
    app.start("cpu", "easy")
    assert crack(app, (50, 43)).end.gold == ""
    app.new_round()
    assert crack(app, (50,)).end.gold == "cracked in fewest guesses yet: 2"
    app.new_round()
    assert crack(app, (50,)).end.gold == ""


def test_match_card_after_three_safes(app, monkeypatch):  # noqa: F811
    beds = []
    monkeypatch.setattr(app.sounds, "music", beds.append)
    app.start("cpu", "easy")
    for k in range(3):
        m = crack(app)
        if k < 2:
            app.new_round()
    card = m.end
    assert m.phase == "over" and card.score == [3, 0] and len(card.pips) == 3
    assert dict(card.stats)["your guesses"] == "6" and beds[-1] == "win"
    assert [b.label for b in card.buttons] == ["new match", "menu"]
    wait(app, 2.5)
    app.click(card.slots[0][0])
    assert app.match is not m and app.match.phase == "intro"


def test_vault_card(app):  # noqa: F811
    for cracked, label in ((True, "next lock"), (False, "try again")):
        app.start("vault", 0)
        until(app, "play")
        m = app.match
        m.run["secret"] = "12"
        m.run["used"] = 0 if cracked else m.page["tries"] - 1
        for ch in ("12" if cracked else "13"):
            app.press(ch)
        app.press("ok")
        until(app, "over")
        assert m.end.buttons[0].label == label and m.end.stars == (3 if cracked else None)
        assert "the code was 12" in m.end.lines
        assert app.sounds._bed == ("win" if cracked else "lose")
        wait(app, 1.9)
        app.key(pg.K_RETURN)
        assert app.match is m
        wait(app, 0.2)
        app.key(pg.K_RETURN)
        assert app.match is not m and app.sounds._bed == "play"


# ---------------------------------------------------------------- online

ROUND = {"w": 2, "s": 61, "mv": {"1": 1, "2": 2}, "miss": {"1": 4}}


def cracked(version=2, starts_ms=16000, ready=()):
    st = logic.apply(dict(logic.new_state(2), log=[{"s": 1, "g": 44, "r": "down"}]), 40, 2, 40)["state"]
    st.update(starter=2, rounds=[ROUND], ready=list(ready))
    v = view(turn=2, state=st, version=version)
    v["starts_ms"] = starts_ms
    return v


def test_online_round_card_waits_for_the_friend(app, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(app, "send", lambda name, done, **a: calls.append(name))
    app.start_online(view(turn=2))
    wait(app, 1)
    app.apply_view(cracked())
    until(app, "cracked")
    m, card = app.match, app.match.end
    assert card.title == "p2 cracked it" and card.score == [0, 1] and card.gained == 1
    assert dict(card.stats) == {"your guesses": "1", "closest miss": "off by 4", "time": "1:01",
                                "wins in a row": "1"}
    wait(app, 2.2)
    app.key(pg.K_RETURN)
    assert calls == ["games_ready"]
    app.apply_view(cracked(3, 9000, [1]))
    wait(app, 0.1)
    assert m.phase == "cracked" and card.wait == "waiting for p2..."
    app.apply_view(cracked(4, 900))
    wait(app, 0.1)
    assert m.phase != "cracked" and m.end is None


def test_online_match_card(app):  # noqa: F811
    app.start_online(view())
    st = dict(logic.new_state(2), wins={"1": 3, "2": 1}, rounds=[dict(ROUND, w=1), ROUND] + [dict(ROUND, w=1)] * 2)
    v = view(status="over", turn=None, state=st, winner=1, version=2)
    v["players"][0]["xp_gain"] = 60
    app.apply_view(v)
    until(app, "over")
    card = app.match.end
    assert card.score == [3, 1] and len(card.pips) == 4 and card.xp == 60
    assert [b.label for b in card.buttons] == ["rematch", "new game", "menu"]
    wait(app, 2.5)
