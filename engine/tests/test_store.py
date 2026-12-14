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
