"""Every test starts as a player who has seen the how-to cards; card tests remove the mark."""
import pytest

from tictactoe import modes, store


@pytest.fixture(autouse=True)
def cards_seen(monkeypatch):
    load = store.load

    def seen(*args, **kwargs):
        data = load(*args, **kwargs)
        for mode in modes.ORDER:
            data["options"][f"seen_{mode}"] = True
        return data
    monkeypatch.setattr(store, "load", seen)
