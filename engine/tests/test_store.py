import json

from engine import store

LEVELS = ("easy", "medium", "hard")
KEY = "test.game"


def load(path):
    return store.load(KEY, LEVELS, str(path))


def test_missing_file_gives_defaults(tmp_path):
    assert load(tmp_path / "none.json") == store.defaults(LEVELS)


def test_save_then_load(tmp_path):
    path = tmp_path / "sub" / "save.json"
    data = store.defaults(LEVELS)
    data["sound"] = False
    store.record(data, "hard", "draw")
    store.save(KEY, data, str(path))
    assert load(path) == data


def test_damaged_file_gives_defaults(tmp_path):
    path = tmp_path / "save.json"
    path.write_text("{not json")
    assert load(path) == store.defaults(LEVELS)


def test_nonsense_values_are_ignored(tmp_path):
    path = tmp_path / "save.json"
    path.write_text(json.dumps({"sound": "loud", "streak": -3,
                                "record": {"easy": {"win": 4, "loss": "many"}}}))
    data = load(path)
    assert data["sound"] is True and data["streak"] == 0
    assert data["record"]["easy"] == {"win": 4, "draw": 0, "loss": 0}


def test_streaks():
    data = store.defaults(LEVELS)
    assert store.record(data, "easy", "win") is True       # 1 beats 0
    assert store.record(data, "easy", "win") is True       # 2
    assert store.record(data, "easy", "draw") is False     # a draw ends the streak
    assert data["streak"] == 0 and data["best_streak"] == 2
    assert store.record(data, "easy", "win") is False      # 1 does not beat 2
    assert data["record"]["easy"] == {"win": 3, "draw": 1, "loss": 0}


def test_each_game_saves_to_its_own_file():
    assert store.user_path("snake.json").endswith("niruddeshjatra-games" + __import__("os").sep + "snake.json")


def test_volumes_default_and_survive_a_save(tmp_path):
    path = tmp_path / "save.json"
    data = load(path)
    assert data["volumes"] == {"master": 1.0, "sfx": 1.0, "music": 0.6}
    data["volumes"]["music"] = 0.25
    store.save(KEY, data, str(path))
    assert load(path)["volumes"]["music"] == 0.25


def test_damaged_volumes_fall_back(tmp_path):
    path = tmp_path / "save.json"
    path.write_text(json.dumps({"volumes": {"master": "loud", "music": 7, "sfx": 0.5, "x": 1}}))
    assert load(path)["volumes"] == {"master": 1.0, "sfx": 0.5, "music": 0.6}


def test_stars_per_level_keep_the_best_and_survive_a_save(tmp_path):
    path = str(tmp_path / "save.json")
    data = store.load("k", LEVELS, path)
    assert data["stars"] == {}
    assert store.award(data, "1", 2) is True
    assert store.award(data, "1", 1) is False            # a worse run never lowers it
    assert store.award(data, "1", 2) is False
    assert store.award(data, "1", 3) is True
    store.save("k", data, path)
    assert store.load("k", LEVELS, path)["stars"] == {"1": 3}


def test_damaged_stars_are_ignored(tmp_path):
    path = tmp_path / "save.json"
    path.write_text(json.dumps({"stars": {"1": 2, "2": 9, "3": -1, "4": "x", "5": True}}))
    assert store.load("k", LEVELS, str(path))["stars"] == {"1": 2}
    path.write_text(json.dumps({"stars": [1, 2]}))
    assert store.load("k", LEVELS, str(path))["stars"] == {}


def test_a_level_opens_once_the_one_before_it_is_cleared():
    data = store.defaults(LEVELS)
    order = ["1", "2", "3"]
    assert [store.unlocked(data, order, k) for k in range(3)] == [True, False, False]
    store.award(data, "1", 1)
    assert [store.unlocked(data, order, k) for k in range(3)] == [True, True, False]


def test_game_options_survive_a_save_and_damaged_ones_are_dropped(tmp_path):
    path = tmp_path / "save.json"
    data = store.load("k", LEVELS, str(path))
    assert data["options"] == {}
    data["options"] = {"speed": "fast", "best": 12, "wrap": True}
    store.save("k", data, str(path))
    assert store.load("k", LEVELS, str(path))["options"] == {"speed": "fast", "best": 12, "wrap": True}
    path.write_text(json.dumps({"options": {"speed": "slow", "best": -3, "x": [1], "y": None, "z": 1.5}}))
    assert store.load("k", LEVELS, str(path))["options"] == {"speed": "slow"}


def test_music_switch_is_saved_and_starts_on(tmp_path):
    path = tmp_path / "save.json"
    path.write_text(json.dumps({"sound": False}))             # a save from before there was music
    data = load(path)
    assert data["music"] is True and data["sound"] is False
    path.write_text(json.dumps({"music": False}))
    assert load(path)["music"] is False
    path.write_text(json.dumps({"music": "loud"}))
    assert load(path)["music"] is True
