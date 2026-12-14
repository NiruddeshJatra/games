"""Saves a game's settings and your record against the computer.

Desktop: a small JSON file per game in your user folder.
Browser: the page's localStorage (pygbag lets Python reach it).
Each game's own store.py names its key, its file and its levels.
"""
import json
import os
import sys

WEB = sys.platform == "emscripten"
OUTCOMES = ("win", "draw", "loss")
VOLUMES = {"master": 1.0, "sfx": 1.0, "music": 0.6}


def defaults(levels):
    return {"sound": True, "volumes": dict(VOLUMES), "streak": 0, "best_streak": 0,
            "record": {level: dict.fromkeys(OUTCOMES, 0) for level in levels}}


def user_path(filename):
    root = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(root, "niruddeshjatra-games", filename)


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _merge(saved, levels):
    """Take only the values that make sense from a saved file."""
    data = defaults(levels)
    if not isinstance(saved, dict):
        return data
    if isinstance(saved.get("sound"), bool):
        data["sound"] = saved["sound"]
    volumes = saved.get("volumes")
    if isinstance(volumes, dict):
        for bus in VOLUMES:
            level = volumes.get(bus)
            if isinstance(level, (int, float)) and not isinstance(level, bool) and 0 <= level <= 1:
                data["volumes"][bus] = float(level)
    for key in ("streak", "best_streak"):
        if _count(saved.get(key)):
            data[key] = saved[key]
    record = saved.get("record")
    if isinstance(record, dict):
        for level in levels:
            row = record.get(level)
            if isinstance(row, dict):
                for outcome in OUTCOMES:
                    if _count(row.get(outcome)):
                        data["record"][level][outcome] = row[outcome]
    return data


def load(key, levels, path=None):
    """`path` None means the browser's localStorage (on the web) under `key`."""
    try:
        if path is None:
            import platform
            raw = platform.window.localStorage.getItem(key)
        else:
            with open(path, encoding="utf-8") as f:
                raw = f.read()
        return _merge(json.loads(raw), levels) if raw else defaults(levels)
    except (OSError, ValueError, AttributeError, ImportError):   # nothing saved yet, or a damaged file
        return defaults(levels)


def save(key, data, path=None):
    raw = json.dumps(data)
    try:
        if path is None:
            import platform
            platform.window.localStorage.setItem(key, raw)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(raw)
        os.replace(path + ".tmp", path)
    except (OSError, AttributeError, ImportError):   # a game should never crash because it could not save
        pass


def record(data, level, outcome):
    """Count one finished round against the computer. True if it set a new best streak."""
    data["record"][level][outcome] += 1
    best = data["best_streak"]
    data["streak"] = data["streak"] + 1 if outcome == "win" else 0
    data["best_streak"] = max(best, data["streak"])
    return data["streak"] > best
