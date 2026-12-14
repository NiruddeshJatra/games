"""The vault: ten safes to crack on your own, higher or lower.

No pygame in here. Each safe has a dial from 1 to `hi`, a number of tries, and a
par (three stars for cracking it in par or fewer). Some add a twist: the number
moves by one every `moves` wrong guesses (the open range widens by one each side
so it is still inside), the lit ring is switched off (`blind`), or a clock gives
`clock` seconds a guess (run out and the try is spent).
"""


def make(name, about, hi, tries, par, moves=0, blind=False, clock=0):
    return {"name": name, "about": about, "hi": hi, "tries": tries, "par": par,
            "moves": moves, "blind": blind, "clock": clock}


LEVELS = [
    make("first safe", "a number from 1 to 10", 10, 5, 3),
    make("a bigger dial", "1 to 20", 20, 6, 4),
    make("fifty", "1 to 50", 50, 7, 5),
    make("the full dial", "1 to 100", 100, 9, 6),
    make("seven tries", "1 to 100, only 7 tries", 100, 7, 6),
    make("it moves", "the number moves every 3 guesses", 50, 8, 5, moves=3),
    make("blind dial", "the lit ring is off", 50, 7, 5, blind=True),
    make("against the clock", "8 seconds a guess", 100, 9, 6, clock=8),
    make("moving in the dark", "it moves, and the ring is off", 100, 9, 6, moves=3, blind=True),
    make("the vault", "it moves, 8 seconds a guess", 100, 9, 6, moves=3, clock=8),
]


def new_run(level, rng, secret=None):
    return {"secret": rng.randint(1, level["hi"]) if secret is None else secret,
            "lo": 1, "hi": level["hi"], "used": 0, "cracked": False, "moved": False, "log": []}


def _miss(run, level, rng):
    """A try spent without cracking it: maybe the number moves."""
    run["used"] += 1
    run["moved"] = False
    if level["moves"] and run["used"] % level["moves"] == 0:
        top = level["hi"]
        run["secret"] = max(1, min(top, run["secret"] + rng.choice((-1, 1))))
        run["lo"], run["hi"] = max(1, run["lo"] - 1), min(top, run["hi"] + 1)
        run["moved"] = True


def guess(run, level, g, rng):
    """One guess: "up" (it's higher), "down" (lower) or "hit"."""
    if g == run["secret"]:
        run["used"] += 1
        run["cracked"], run["moved"] = True, False
        run["log"].append((g, "hit"))
        return "hit"
    result = "up" if g < run["secret"] else "down"
    if result == "up":
        run["lo"] = max(run["lo"], g + 1)
    else:
        run["hi"] = min(run["hi"], g - 1)
    run["log"].append((g, result))
    _miss(run, level, rng)
    return result


def too_slow(run, level, rng):
    """The clock ran out: the try is spent and nothing is learned."""
    _miss(run, level, rng)


def over(run, level):
    return run["cracked"] or run["used"] >= level["tries"]


def stars(used, level):
    """Stars for cracking a safe in `used` tries (call only when it was cracked)."""
    return 3 if used <= level["par"] else 2 if used <= level["par"] + 2 else 1
