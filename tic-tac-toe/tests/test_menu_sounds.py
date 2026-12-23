"""Menus answer the pointer and the keys with sound."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame as pg  # noqa: E402
import pytest  # noqa: E402

from tictactoe import game, store  # noqa: E402


class Heard:
    def __init__(self):
        self.names, self.enabled = [], True

    def play(self, name, volume=1.0):
        self.names.append(name)

    def update(self, dt):
        pass

    def music(self, name):
        pass


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "default_path", lambda: str(tmp_path / "save.json"))
    pg.init()
    a = game.App()
    a.first_tap = 0.0
    a.sounds = Heard()
    return a


def test_hover_sounds_once_per_button(app):
    first, second = app.buttons[0].rect.center, app.buttons[1].rect.center
    for pos in (first, (first[0] + 3, first[1]), second, (5, 5), second):
        app.pointer(pos)
    assert app.sounds.names == ["hover", "hover", "hover"]


def test_back_sounds_different_from_forward(app):
    app.go("settings")
    back = next(b for b in app.buttons if b.label == "back")
    app.click(back.rect.center)
    assert app.sounds.names == ["back"] and app.scene == "menu"
    app.click(app.buttons[0].rect.center)
    assert app.sounds.names[-1] == "click"


def test_keys_move_focus_with_hover_sound(app):
    app.key(pg.K_DOWN)
    assert app.sounds.names == ["hover"] and app.focus == 1
