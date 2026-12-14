import re
from pathlib import Path

import pygame as pg

from tictactoe import sound


def test_every_sound_the_game_plays_exists():
    pg.mixer.pre_init(22050, -16, 2, 512)
    pg.init()
    bank = sound._make_all(22050, -16, 2)
    src = "".join(p.read_text(encoding="utf-8") for p in Path("tictactoe").glob("*.py"))
    used = set(re.findall(r'sounds\.play\("(\w+)"\)', src))
    assert used and used <= set(bank), sorted(used - set(bank))
