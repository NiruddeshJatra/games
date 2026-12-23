import os
import random
import wave
from array import array

import pytest

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame as pg  # noqa: E402

from engine import sound  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def mixer_on():
    pg.mixer.init(22050, -16, 2, 512)
    yield
    pg.mixer.quit()


def tone(seconds=1.0):
    return pg.mixer.Sound(buffer=array("h", [2000] * int(22050 * 2 * seconds)).tobytes())


def make(bank=None, beds=None, volumes=None):
    return sound.Mixer(bank or {}, beds=beds, volumes=volumes, rng=random.Random(1))


def test_unknown_sound_is_silent():
    assert make().play("nope") is None


def test_sound_off_plays_nothing():
    m = make({"tap": [tone()]})
    m.enabled = False
    assert m.play("tap") is None


def test_effect_volume_is_master_times_sfx_with_a_little_variance():
    m = make({"tap": [tone()]}, volumes={"master": 0.5, "sfx": 0.8, "music": 1})
    ch = m.play("tap")
    assert 0.4 * 0.85 <= ch.get_volume() <= 0.4 * 1.0 + 0.01
    ch.stop()


def test_missing_volumes_get_defaults():
    m = make(volumes={"sfx": 0.3})
    assert m.volumes == {"master": 1.0, "sfx": 0.3, "music": 0.6}


def test_set_volume_clamps_and_writes_through_to_the_saved_dict():
    saved = {}
    m = make(volumes=saved)
    m.set_volume("music", 3)
    m.set_volume("sfx", -1)
    assert saved["music"] == 1.0 and saved["sfx"] == 0.0


def test_same_sound_never_plays_more_than_its_cap_at_once():
    snd = tone()
    m = make({"chalk": [snd]})
    try:
        for _ in range(5):
            m.play("chalk")
        playing = [k for k in range(pg.mixer.get_num_channels())
                   if pg.mixer.Channel(k).get_busy() and pg.mixer.Channel(k).get_sound() is snd]
        assert len(playing) == sound.POLYPHONY
    finally:
        pg.mixer.stop()


def test_load_bank_groups_numbered_variants(tmp_path):
    for name in ("click.wav", "chalk_1.wav", "chalk_2.wav", "notes.txt"):
        if name.endswith(".wav"):
            with wave.open(str(tmp_path / name), "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(22050)
                w.writeframes(array("h", [0] * 2205).tobytes())
        else:
            (tmp_path / name).write_text("not a sound")
    bank = sound.load_bank(tmp_path)
    assert sorted(bank) == ["chalk", "click"]
    assert len(bank["chalk"]) == 2 and len(bank["click"]) == 1


def test_load_bank_of_missing_folder_is_empty(tmp_path):
    assert sound.load_bank(tmp_path / "none") == {}


def test_music_fades_in_to_master_times_music():
    m = make(beds={"menu": tone(5)}, volumes={"master": 0.5, "music": 0.8, "sfx": 1})
    m.music("menu")
    assert m.bed_volume("menu") < 0.05
    for _ in range(40):
        m.update(0.05)
    assert m.bed_volume("menu") == pytest.approx(0.4, abs=0.01)
    m.music(None)
    for _ in range(40):
        m.update(0.05)


def test_switching_beds_crossfades_and_stops_the_old_one():
    m = make(beds={"menu": tone(5), "game": tone(5)})
    m.music("menu")
    for _ in range(40):
        m.update(0.05)
    m.music("game")
    m.update(0.3)
    assert 0 < m.bed_volume("menu") < 0.6 and 0 < m.bed_volume("game") < 0.6
    for _ in range(40):
        m.update(0.05)
    assert m.bed_volume("menu") == 0 and m.bed_volume("game") == pytest.approx(0.6, abs=0.01)
    m.music(None)
    for _ in range(40):
        m.update(0.05)


def test_duck_lowers_music_then_brings_it_back():
    m = make(beds={"menu": tone(8)})
    m.music("menu")
    for _ in range(40):
        m.update(0.05)
    m.duck(0.5)
    for _ in range(4):
        m.update(0.05)
    assert m.bed_volume("menu") < 0.6 * 0.5
    for _ in range(40):
        m.update(0.05)
    assert m.bed_volume("menu") == pytest.approx(0.6, abs=0.01)
    m.music(None)
    for _ in range(40):
        m.update(0.05)


def test_volume_change_reaches_playing_music_at_once():
    m = make(beds={"menu": tone(5)})
    m.music("menu")
    for _ in range(40):
        m.update(0.05)
    m.set_volume("master", 0.5)
    assert m.bed_volume("menu") == pytest.approx(0.3, abs=0.01)
    m.music(None)
    for _ in range(40):
        m.update(0.05)


def test_sound_off_silences_music_and_on_brings_it_back():
    m = make(beds={"menu": tone(5)})
    m.music("menu")
    for _ in range(40):
        m.update(0.05)
    m.enabled = False
    m.update(0.05)
    assert m.bed_volume("menu") == 0
    m.enabled = True
    m.update(0.05)
    assert m.bed_volume("menu") == pytest.approx(0.6, abs=0.01)
    m.music(None)
    for _ in range(40):
        m.update(0.05)


def test_music_switch_leaves_the_effects_alone():
    m = make({"tap": [tone()]}, beds={"menu": tone(5)})
    m.music("menu")
    for _ in range(40):
        m.update(0.05)
    m.music_on = False
    m.update(0.05)
    assert m.bed_volume("menu") == 0 and m.play("tap").get_volume() > 0.8
    m.music_on = True
    m.update(0.05)
    assert m.bed_volume("menu") == pytest.approx(0.6, abs=0.01)
    m.music(None)
    for _ in range(40):
        m.update(0.05)


def test_mixer_without_audio_device_is_silent(monkeypatch):
    monkeypatch.setattr(pg.mixer, "get_init", lambda: None)
    monkeypatch.setattr(pg.mixer, "init", lambda *a, **k: (_ for _ in ()).throw(pg.error("no device")))
    m = sound.Mixer.create(folder=None)
    assert m.play("tap") is None
    m.music("menu")
    m.update(0.1)


def test_menu_sounds_sit_quieter_than_game_sounds():
    m = make({"hover": [tone()], "chalk": [tone()]})
    try:
        hover, chalk = m.play("hover"), m.play("chalk")
        assert hover.get_volume() <= sound.UI_GAIN["hover"] + 0.01 < chalk.get_volume()
    finally:
        pg.mixer.stop()


def test_shared_menu_sounds_ship_with_the_engine():
    assert {"hover", "click", "back", "toggle", "confirm"} <= set(sound.load_bank(sound.UI))
