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


def test_page_asks_for_loader_music_only_when_the_game_has_it(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "HERE", tmp_path)
    monkeypatch.setattr(build, "how_to", lambda name: [])
    out = tmp_path / "dist" / "g"
    out.mkdir(parents=True)
    (out / "g.tar.gz").write_bytes(b"x" * 10)
    page = '<p>__NJ_ARCHIVE_BYTES__ __NJ_TIPS__</p>\n        <audio id="ld-music" src="loader.ogg" loop></audio>\n'
    (out / "index.html").write_text(page, encoding="utf-8")
    build.fill_loader("g")
    assert "loader.ogg" not in (out / "index.html").read_text(encoding="utf-8")   # no file: no 404

    (out / "index.html").write_text(page, encoding="utf-8")
    (out / "loader.ogg").write_bytes(b"OggS")
    build.fill_loader("g")
    assert "loader.ogg" in (out / "index.html").read_text(encoding="utf-8")
