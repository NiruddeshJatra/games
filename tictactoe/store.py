"""Saves your settings and your record against the computer.

Desktop: a small JSON file in your user folder.
Browser: the page's localStorage (pygbag lets Python reach it).
"""
import json
import os
import sys

from .logic import LEVELS

KEY = "niruddeshjatra.tictactoe"
WEB = sys.platform == "emscripten"
OUTCOMES = ("win", "draw", "loss")


def defaults():
    return {"sound": True, "streak": 0, "best_streak": 0,
            "record": {level: dict.fromkeys(OUTCOMES, 0) for level in LEVELS}}


def default_path():
    root = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(root, "niruddeshjatra-games", "tictactoe.json")


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _merge(saved):
    """Take only the values that make sense from a saved file."""
    data = defaults()
    if not isinstance(saved, dict):
        return data
    if isinstance(saved.get("sound"), bool):
        data["sound"] = saved["sound"]
    for key in ("streak", "best_streak"):
        if _count(saved.get(key)):
            data[key] = saved[key]
    record = saved.get("record")
    if isinstance(record, dict):
        for level in LEVELS:
            row = record.get(level)
            if isinstance(row, dict):
                for outcome in OUTCOMES:
                    if _count(row.get(outcome)):
                        data["record"][level][outcome] = row[outcome]
    return data


def load(path=None):
    try:
        if WEB and path is None:
            import platform
            raw = platform.window.localStorage.getItem(KEY)
        else:
            with open(path or default_path(), encoding="utf-8") as f:
                raw = f.read()
        return _merge(json.loads(raw)) if raw else defaults()
    except (OSError, ValueError, AttributeError):   # nothing saved yet, or a damaged file
        return defaults()


def save(data, path=None):
    raw = json.dumps(data)
    try:
        if WEB and path is None:
            import platform
            platform.window.localStorage.setItem(KEY, raw)
            return
        path = path or default_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(raw)
        os.replace(path + ".tmp", path)
    except (OSError, AttributeError):   # a game should never crash because it could not save
        pass


def record(data, level, outcome):
    """Count one finished round against the computer. True if it set a new best streak."""
    data["record"][level][outcome] += 1
    best = data["best_streak"]
    data["streak"] = data["streak"] + 1 if outcome == "win" else 0
    data["best_streak"] = max(best, data["streak"])
    return data["streak"] > best
