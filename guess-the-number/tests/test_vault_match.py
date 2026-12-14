"""The vault inside the app: the safe grid, cracking a safe, running out of tries, the twists."""
import os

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


def type_number(app, n):
    for ch in str(n):
        app.press(ch)
    app.press("ok")


def crack(app):
    """Halve the open range until the safe opens or the tries run out."""
    m = app.match
    while m.phase != "over":
        run_until(app, "play", "over")
        if m.phase == "play":
            type_number(app, (m.run["lo"] + m.run["hi"]) // 2)
    return m


def test_the_vault_is_first_on_the_menu_and_opens_a_safe_grid(app):
    assert app.buttons[0].label == "the vault"
    app.press_button(app.buttons[0])
    assert app.scene == "vault" and len(app.buttons) == len(vault.LEVELS) + 1
    app.press_button(app.buttons[1])
    assert app.scene == "vault" and "safe 1" in app.message
    app.draw()
    app.press_button(app.buttons[0])
    assert app.scene == "play" and app.match.mode == "vault" and app.match.run["hi"] == 10


def test_cracking_a_safe_saves_stars_and_opens_the_next(app):
    app.start("vault", 0)
    m = crack(app)
    assert m.run["cracked"] and m.banner == "safe cracked!"
    assert app.data["stars"]["1"] == vault.stars(m.run["used"], vault.LEVELS[0])
    assert store.load()["stars"]["1"] >= 1 and store.unlocked(app.data, game.VAULT_ORDER, 1)
    app.click((300, 400))
    assert app.match.level == 1 and app.match.run["hi"] == 20


def test_out_of_tries_means_trying_that_safe_again(app):
    app.start("vault", 0)
    m = app.match
    m.run["secret"] = 10
    for g in (1, 2, 3, 4, 5):
        run_until(app, "play")
        type_number(app, g)
    run_until(app, "over")
    assert m.banner == "out of tries" and "1" not in app.data["stars"]
    app.click((300, 400))
    assert app.match.level == 0


def test_a_guess_outside_the_dial_is_refused_without_a_try(app):
    app.start("vault", 0)
    run_until(app, "play")
    type_number(app, 50)
    assert app.match.run["used"] == 0 and "10" in app.match.note


def test_the_moving_safe_says_it_moved(app):
    app.start("vault", 5)
    m = app.match
    m.run["secret"] = 25
    for g in (1, 2, 3):
        run_until(app, "play")
        type_number(app, g)
    run_until(app, "play")
    assert m.run["moved"] and "higher" in m.flash and "moved" in m.flash
    assert (m.state["lo"], m.state["hi"]) == (m.run["lo"], m.run["hi"])


def test_the_clock_spends_a_try_when_it_runs_out(app):
    app.start("vault", 7)
    m = app.match
    run_until(app, "play")
    assert m.clock_left == pytest.approx(8, abs=0.1)
    for _ in range(8 * 30 + 5):
        app.update(1 / 30)
    assert m.run["used"] == 1 and "slow" in m.flash


def test_blind_safes_allow_any_number_on_the_dial(app):
    app.start("vault", 6)
    m = app.match
    m.run["secret"] = 40
    run_until(app, "play")
    type_number(app, 45)
    run_until(app, "play")
    type_number(app, 48)                 # outside what's still open, but the ring is off
    assert m.run["used"] == 2


@pytest.mark.parametrize("k", range(len(vault.LEVELS)))
def test_every_safe_can_be_cracked_and_drawn(app, k):
    app.start("vault", k)
    m = crack(app)
    app.draw()
    assert m.phase == "over"


def test_how_to_play_fits_above_the_back_button(app):
    app.go("howto")
    back = app.buttons[0].rect
    assert all(y + size // 2 < back.top - 6 for _, y, size in app.howto_lines())
