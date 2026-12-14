import re
from pathlib import Path

import pygame as pg

from engine import sound

GAME = Path(__file__).parent.parent / "tictactoe"


def test_every_sound_the_game_plays_exists():
    pg.mixer.pre_init(22050, -16, 2, 512)
    pg.init()
    bank = {**sound.load_bank(sound.UI), **sound.load_bank(GAME / "sounds")}
    src = "".join(p.read_text(encoding="utf-8") for p in GAME.glob("*.py"))
    calls = re.findall(r'sounds\.play\((.*)', src)             # "win" if ... else "click" names two
    used = {name for call in calls for name in re.findall(r'(?<!== )(?<!!= )(?<!\[)"(\w+)"', call)}
    assert used and used <= set(bank), sorted(used - set(bank))
