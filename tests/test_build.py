"""The copy that gets packed for the web keeps the game's own sounds and drops the old files."""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import build  # noqa: E402


def test_web_copy_keeps_game_sounds_and_drops_old_top_level_files(tmp_path):
    copy = build.prepare("tic-tac-toe", tmp_path)
    assert (copy / "tictactoe" / "sounds" / "chalk_1.ogg").exists()
    assert (copy / "engine" / "sounds" / "ui" / "click_1.ogg").exists()
    assert not (copy / "sounds").exists() and not (copy / "tic_tac_toe.py").exists()
    assert not (copy / "engine" / "tests").exists()
