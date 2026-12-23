"""The vault inside the app: the lock grid, typing a code, gold and silver, the clock."""
import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from safe import game, store, vault  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    return game.App()


def run_until(app, *phases, limit=3000):
    for _ in range(limit):
        if app.match.phase in phases:
            return
        app.update(1 / 30)
        app.draw()
    raise AssertionError(f"never reached {phases}: {app.match.phase}")


def type_code(app, code):
    for ch in code:
        app.press(ch)
    app.press("ok")


def crack(app):
    """Guess codes that fit every hint so far until the lock opens or the tries run out."""
    m, rng = app.match, random.Random(4)
    pool = vault.codes(m.page)
    while m.phase != "over":
        run_until(app, "play", "over")
        if m.phase == "play":
            g = rng.choice(pool)
            type_code(app, g)
            pool = [c for c in pool if vault.score(c, g) == m.run["log"][-1][1:]]
    return m


def test_the_vault_is_first_on_the_menu_and_opens_a_lock_grid(app):
    assert app.buttons[0].label == "the vault"
    app.press_button(app.buttons[0])
    assert app.scene == "vault" and len(app.buttons) == len(vault.LEVELS) + 1
    app.press_button(app.buttons[1])
    assert app.scene == "vault" and "lock 1" in app.message
    app.draw()
    app.press_button(app.buttons[0])
    assert app.scene == "play" and app.match.mode == "vault" and len(app.match.run["secret"]) == 2


def test_typing_a_code_keeps_to_the_lock_length_and_no_leading_zero(app):
    app.start("vault", 0)
    m = app.match
    run_until(app, "play")
    app.press("0")
    assert m.entry == "" and "0" in m.note
    for ch in "472":
        app.press(ch)
    assert m.entry == "47"
    app.press("del")
    app.press("ok")
    assert m.run["used"] == 0 and "2 digits" in m.note


def test_each_guess_shows_gold_and_silver(app):
    app.start("vault", 2)
    m = app.match
    m.run["secret"] = "472"
    run_until(app, "play")
    type_code(app, "427")
    run_until(app, "play")
    assert m.run["log"] == [("427", 1, 2)] and "1 gold, 2 silver" in m.flash
    app.draw()


def test_cracking_a_lock_saves_stars_and_opens_the_next(app):
    app.start("vault", 0)
    m = crack(app)
    assert m.run["cracked"] and m.banner == "cracked it!"
    assert app.data["stars"]["1"] == vault.stars(m.run["used"], vault.LEVELS[0])
    assert store.load()["stars"]["1"] >= 1 and store.unlocked(app.data, game.VAULT_ORDER, 1)
    app.update(2.1)                                 # the card is up and awake
    app.click(m.end.slots[0][0])
    assert app.match.level == 1


def test_out_of_tries_means_trying_that_lock_again(app):
    app.start("vault", 0)
    m = app.match
    m.run["secret"] = "98"
    for _ in range(vault.LEVELS[0]["tries"]):
        run_until(app, "play")
        type_code(app, "12")
    run_until(app, "over")
    assert m.banner == "out of tries" and "1" not in app.data["stars"]
    app.click((300, 400))
    assert app.match.level == 0


def test_the_clock_spends_a_try_when_it_runs_out(app):
    k = next(k for k, lv in enumerate(vault.LEVELS) if lv["clock"])
    app.start("vault", k)
    m = app.match
    run_until(app, "play")
    assert m.clock_left == pytest.approx(vault.LEVELS[k]["clock"], abs=0.1)
    for _ in range(vault.LEVELS[k]["clock"] * 30 + 5):
        app.update(1 / 30)
    assert m.run["used"] == 1 and "slow" in m.flash
    app.draw()


@pytest.mark.parametrize("k", range(len(vault.LEVELS)))
def test_every_lock_can_be_cracked_and_drawn(app, k):
    app.start("vault", k)
    m = crack(app)
    app.draw()
    assert m.phase == "over"


def test_how_to_play_fits_above_the_back_button(app):
    app.go("howto")
    back = app.buttons[0].rect
    assert all(y + size // 2 < back.top - 6 for _, y, size in app.howto_lines())
