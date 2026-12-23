"""The menu tune, the quieter one during play, and the switch for both."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from safe import game, store  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    return game.App()


def press(app, start):
    app.press_button(next(b for b in app.buttons if b.label.startswith(start)))


def test_menu_tune_then_play_tune_then_menu_again(app):
    assert app.sounds._bed == "menu"
    app.go("settings")
    assert app.sounds._bed == "menu"
    app.start("cpu", "easy")
    assert app.sounds._bed == "play"
    app.quit_match()
    assert app.sounds._bed == "menu"


def test_music_switch_is_its_own_and_is_remembered(app):
    app.go("settings")
    press(app, "music: on")
    assert not app.sounds.music_on and app.sounds.enabled
    assert any(b.label == "music: off" for b in app.buttons)
    again = game.App()
    assert not again.sounds.music_on and again.sounds.enabled


def test_erasing_the_record_keeps_the_music_switch(app):
    app.go("settings")
    press(app, "music: on")
    press(app, "reset my record")
    press(app, "tap again")
    assert any(b.label == "record erased" for b in app.buttons)
    assert app.data["music"] is False


def test_settings_buttons_do_not_overlap(app):
    app.go("settings")
    rects = [b.rect for b in app.buttons]
    assert all(r.collidelist(rects[:k]) == -1 for k, r in enumerate(rects))
