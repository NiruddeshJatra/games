"""The rules of Guess the Number and the computer players.

No pygame in here, so this part can be tested on its own. The state has the
same shape as the server's (seats are "1".."4" as strings), so the screens
draw a match against the computer and an online match the same way. The
secret is kept outside the state, as the server keeps it out of what it sends.
"""
import random

LEVELS = ("easy", "medium", "hard")
COLOURS = ("red", "blue", "green", "purple")   # in seat order
LOW, HIGH, NEED = 1, 100, 3


def new_state(players):
    seats = [str(k) for k in range(1, players + 1)]
    return {"lo": LOW, "hi": HIGH, "round": 1, "need": NEED, "wins": dict.fromkeys(seats, 0),
            "starter": 1, "log": [], "reveal": None, "marks": dict(zip(seats, COLOURS))}


def apply(state, secret, seat, guess):
    """One guess by `seat`. Returns {state, result, newround} like the server:
    result is the seat that won the match, newround means the safe was cracked
    and a new round has begun (pick a new secret)."""
    if not state["lo"] <= guess <= state["hi"]:
        raise ValueError(f"guess a number from {state['lo']} to {state['hi']}")
    r = "hit" if guess == secret else "up" if guess < secret else "down"
    s = dict(state, log=state["log"] + [{"s": seat, "g": guess, "r": r}])
    if r == "up":
        return {"state": dict(s, lo=guess + 1), "result": None, "newround": False}
    if r == "down":
        return {"state": dict(s, hi=guess - 1), "result": None, "newround": False}
    wins = dict(s["wins"])
    wins[str(seat)] += 1
    s.update(wins=wins, reveal={"round": s["round"], "secret": secret, "seat": seat, "log": s["log"]})
    if wins[str(seat)] >= s["need"]:
        return {"state": s, "result": seat, "newround": False}
    s.update(lo=LOW, hi=HIGH, log=[], round=s["round"] + 1)
    return {"state": s, "result": None, "newround": True}


def next_starter(state, players):
    """Who starts the next round: the seat after this round's starter."""
    return state["starter"] % players + 1


def bot_guess(state, level, rng=random):
    """Easy guesses anywhere open, medium halves give or take a quarter, hard halves exactly."""
    lo, hi = state["lo"], state["hi"]
    if level == "easy":
        return rng.randint(lo, hi)
    mid = (lo + hi) // 2
    if level == "medium":
        q = (hi - lo) // 4
        return max(lo, min(hi, mid + rng.randint(-q, q)))
    return mid
