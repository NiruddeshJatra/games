"""Every game has its four music loops, small enough to download with the page."""
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


@pytest.mark.parametrize("sounds", ["tic-tac-toe/tictactoe", "dots-and-boxes/dots", "guess-the-number/safe", "snake/lcd"])
def test_music_files(sounds):
    files = {f.name: f for f in (ROOT / sounds / "sounds" / "music").iterdir()}
    for name in ("menu.ogg", "play.ogg", "win.ogg", "lose.ogg"):
        assert files[name].read_bytes()[:4] == b"OggS" and files[name].stat().st_size <= 200_000
