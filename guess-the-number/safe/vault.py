"""The vault: ten code locks to crack on your own, the way the original game played.

No pygame in here. Each lock hides a code of `digits` digits (never starting with
0; with `repeats` a digit may come up more than once). Every guess is answered
with golds (right digit, right place) and silvers (right digit, wrong place).
Crack it before the tries run out; three stars for `par` tries or fewer. `clock`
gives that many seconds a guess (run out and the try is spent).
"""
from itertools import product


def make(name, about, digits, tries, par, repeats=False, clock=0):
    return {"name": name, "about": about, "digits": digits, "tries": tries, "par": par,
            "repeats": repeats, "clock": clock}


LEVELS = [
    make("first lock", "2 digits, all different", 2, 10, 5),
    make("double up", "2 digits, may repeat", 2, 10, 7, repeats=True),
    make("three digits", "3 digits, all different", 3, 10, 6),
    make("three, may repeat", "3 digits, may repeat", 3, 10, 7, repeats=True),
    make("four digits", "4 digits, all different", 4, 12, 7),
    make("against the clock", "3 digits, 20 seconds a guess", 3, 10, 6, clock=20),
    make("fewer tries", "4 digits, only 8 tries", 4, 8, 6),
    make("four, may repeat", "4 digits, may repeat", 4, 12, 8, repeats=True),
    make("five digits", "5 digits, all different", 5, 12, 8),
    make("the vault", "5 digits, may repeat", 5, 12, 9, repeats=True),
]

_CODES = {}


def codes(level):
    """Every code this lock could hide (cached)."""
    key = (level["digits"], level["repeats"])
    if key not in _CODES:
        _CODES[key] = ["".join(p) for p in product("0123456789", repeat=level["digits"])
                       if p[0] != "0" and (level["repeats"] or len(set(p)) == len(p))]
    return _CODES[key]


def score(secret, guess):
    """(golds, silvers) for a guess: each digit of the code is counted once."""
    gold = sum(a == b for a, b in zip(secret, guess))
    same = sum(min(secret.count(d), guess.count(d)) for d in set(guess))
    return gold, same - gold


def new_run(level, rng, secret=None):
    return {"secret": secret or rng.choice(codes(level)), "used": 0, "cracked": False, "log": []}


def guess(run, level, g):
    hint = score(run["secret"], g)
    run["used"] += 1
    run["log"].append((g, *hint))
    run["cracked"] = hint[0] == level["digits"]
    return hint


def too_slow(run):
    """The clock ran out: the try is spent and nothing is learned."""
    run["used"] += 1
    run["log"].append((None, 0, 0))


def over(run, level):
    return run["cracked"] or run["used"] >= level["tries"]


def stars(used, level):
    """Stars for cracking a lock in `used` tries (call only when it was cracked)."""
    return 3 if used <= level["par"] else 2 if used <= level["par"] + 2 else 1
