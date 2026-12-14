"""Saves your settings and your record against the computer.

Desktop: a small JSON file in your user folder.
Browser: the page's localStorage (pygbag lets Python reach it).
"""
from engine import store as _store
from engine.store import OUTCOMES, WEB, award, record, unlocked  # noqa: F401  (part of this module's interface)

from .logic import LEVELS

KEY = "niruddeshjatra.tictactoe"


def defaults():
    return _store.defaults(LEVELS)


def default_path():
    return _store.user_path("tictactoe.json")


def load(path=None):
    return _store.load(KEY, LEVELS, path or (None if WEB else default_path()))


def save(data, path=None):
    _store.save(KEY, data, path or (None if WEB else default_path()))
