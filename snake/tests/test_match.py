"""Whole rounds against computer snakes, run without a window."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from lcd import game, logic, store  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    return game.App()


@pytest.mark.parametrize("players", [2])        # vs computer is one-on-one
def test_a_round_ends_with_a_result_and_is_recorded(app, players):
    app.players = players
    app.start("cpu", "medium")
    m = app.match
    for _ in range(30 * 400):
        if m.phase == "play":
            app.steer(logic.bot_dir(m.state, "1", "hard"))
        app.update(1 / 30)
        if m.phase == "over":
            break
    app.draw()
    assert m.phase == "over" and m.result in range(0, players + 1)
    assert sum(app.data["record"]["medium"].values()) == 1


def test_nothing_moves_during_the_countdown(app):
    app.start("cpu", "easy")
    m = app.match
    head = list(m.state["snakes"]["1"]["body"][0])
    for _ in range(60):
        app.update(1 / 30)
    assert m.phase == "count" and m.state["snakes"]["1"]["body"][0] == head


def test_arrow_keys_and_swipes_steer(app):
    app.start("cpu", "easy")
    m = app.match
    app.key(pg.K_UP)
    assert m.state["snakes"]["1"]["next"] == [0, -1]
    app.click((300, 400))
    app.pointer((300, 460))                                 # swipe down
    assert m.state["snakes"]["1"]["next"] == [0, 1]
    app.pointer((240, 460))                                 # swipe left: straight back, ignored
    assert m.state["snakes"]["1"]["next"] == [0, 1]


def test_time_up_ends_the_round(app):
    app.start("cpu", "hard")
    m = app.match
    m.phase, m.clock = "play", 0.05
    for _ in range(10):
        app.update(1 / 30)
    assert m.phase == "over"


def test_vs_computer_is_always_two_players(app):
    app.players = 4                      # the count picked for online play
    app.go("levels")
    assert not any("players" in b.label or "snakes" in b.label for b in app.buttons)
    app.start("cpu", "easy")
    assert app.match.players == 2


# ---------------------------------------------------------------- the solo campaign

def _labels(app):
    return [b.label for b in app.buttons]


def test_campaign_menu_shows_ten_levels_with_only_the_first_open(app):
    assert _labels(app)[0] == "campaign"
    app.press(app.buttons[0])
    assert app.scene == "campaign"
    assert _labels(app)[:10] == [str(k) for k in range(1, 11)] and _labels(app)[-1] == "back"
    app.press(app.buttons[1])                       # level 2 is still locked
    assert app.scene == "campaign" and app.message
    app.draw()
    app.press(app.buttons[0])
    assert app.scene == "play" and app.match.mode == "solo" and app.match.level == 0


def _clear(app):
    run = app.match.run
    while not run.done:
        s = run.state["snakes"]["1"]
        s["body"] = [[5, 15], [4, 15], [3, 15]]
        s["dir"] = s["next"] = [1, 0]
        run.state["food"] = [[6, 15]]
        app.update(0.05)


def test_clearing_a_level_saves_its_stars_and_opens_the_next(app):
    app.start("solo", 0)
    app.match.count = 0
    app.update(0.01)                                # countdown over
    _clear(app)
    m = app.match
    assert m.phase == "over" and m.run.done == "clear"
    assert app.data["stars"]["1"] >= 1 and store.load()["stars"]["1"] == app.data["stars"]["1"]
    assert app.burst                                # stars fly
    app.draw()
    app.update(2.1)                                 # the card is up and awake
    app.key(pg.K_RETURN)
    assert app.match.level == 1 and app.match.phase == "count"


def test_a_crash_shakes_flashes_and_the_next_tap_retries_the_level(app):
    app.start("solo", 2)
    m = app.match
    m.count = 0
    app.update(0.01)
    s = m.run.state["snakes"]["1"]
    s["body"] = [[29, 15], [28, 15], [27, 15]]
    s["dir"] = s["next"] = [1, 0]
    m.run.state["food"] = [[0, 0]]
    app.update(0.3)
    assert m.phase == "over" and app.shake and app.flash
    assert "2" not in app.data["stars"] and "3" not in app.data["stars"]
    app.draw()
    app.update(2.1)                                 # the card is up and awake
    app.key(pg.K_RETURN)
    assert app.match.level == 2 and app.match.run.done is None


def test_clearing_the_last_level_goes_back_to_the_level_grid(app):
    app.start("solo", 9)
    app.match.count = 0
    app.update(0.01)
    _clear(app)
    app.update(2.1)
    app.key(pg.K_RETURN)
    assert app.scene == "campaign"


# ---------------------------------------------------------------- speed, practice, closing walls, ghosts

def test_speed_setting_cycles_is_saved_and_paces_the_computer_match(app):
    app.go("settings")
    speed = next(b for b in app.buttons if b.label.startswith("speed"))
    assert speed.label == "speed: classic"
    app.press(speed)
    assert speed.label == "speed: fast" and store.load()["options"]["speed"] == "fast"
    app.press(speed)
    app.press(speed)
    assert speed.label == "speed: classic"
    app.data["options"]["speed"] = "slow"
    app.start("cpu", "easy")
    m = app.match
    m.count = 0
    app.update(0.01)
    tick0 = m.state["tick"]
    app.update(logic.TICK * 1.2)                     # one classic step, but less than a slow one
    assert m.state["tick"] == tick0


def test_practice_wraps_round_and_keeps_the_best_length(app):
    assert "practice" in _labels(app)
    app.press(next(b for b in app.buttons if b.label == "practice"))
    m = app.match
    assert app.scene == "play" and m.mode == "practice" and m.state["wrap"]
    m.count = 0
    app.update(0.01)
    s = m.state["snakes"]["1"]
    s["body"] = [[29, 10], [28, 10], [27, 10], [26, 10], [26, 11], [27, 11], [28, 11]]
    s["dir"] = s["next"] = [1, 0]
    m.state["food"] = [[5, 5]]
    app.update(logic.TICK * 1.01)
    assert s["alive"] and s["body"][0] == [0, 10]    # round the edge, not into it
    s["body"] = [[27, 10], [27, 11], [28, 11], [28, 10], [28, 9]]
    s["dir"] = s["next"] = [1, 0]                    # straight into its own body
    app.update(logic.TICK * 1.01)
    assert m.phase == "over" and app.data["options"]["practice_best"] == 7
    assert store.load()["options"]["practice_best"] == 7
    app.draw()
    app.update(2.1)                                 # the card is up and awake
    app.key(pg.K_RETURN)
    assert app.match.mode == "practice" and app.match.phase == "count"


def test_walls_close_in_late_in_a_match_against_the_computer(app):
    app.start("cpu", "easy")
    m = app.match
    m.count = 0
    app.update(0.01)
    m.clock = logic.TIME_LIMIT - logic.CLOSE_AFTER - 0.01
    for _ in range(10):
        app.update(0.02)
    assert m.state["rings"] >= 1
    app.draw()


def test_snakes_leave_a_faint_trail_on_the_lcd(app):
    app.start("cpu", "easy")
    m = app.match
    m.count = 0
    app.update(0.01)
    for _ in range(3):
        app.update(logic.TICK * 1.01)
        app.draw()
    behind = {tuple(c) for k in app.ghosts for c in k}
    now = {tuple(c) for s in m.state["snakes"].values() for c in s["body"]}
    assert behind - now                              # cells the snakes just left
