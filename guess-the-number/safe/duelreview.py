"""What the round card says about a duel round: the codes, the tricks, and how the guesses did."""
from collections import Counter

from . import duel, duelbot

WHY = {"asks": "you both cracked it: fewer questions wins", "left": "nobody cracked it: fewer codes left wins",
       "closer": "level, so whoever was closer earlier wins", "level": "level all the way"}


def true_clues(reveal, seat):
    """One clue per move, the truth behind a faked hint included; None for a missed turn."""
    k, out = str(seat), []
    for i, t in enumerate(reveal["tries"][k]):
        out.append(("guess", t["g"], reveal["true"][k].get(str(i)) or t["h"]) if t["k"] == "guess"
                   else ("ask", t["q"], reveal["answers"][k][str(i)]) if t["k"] == "ask" else None)
    return out


def trail(reveal, seat):
    """How many codes were still possible after each move."""
    codes, out = duel.CODES, []
    for clue in true_clues(reveal, seat):
        codes = duel.fitting([clue], codes) if clue else codes
        out.append(len(codes))
    return out


def usual(codes, guess):
    """How many codes a guess leaves, on average."""
    return sum(n * n for n in Counter(tuple(duel.hint(c, guess)) for c in codes).values()) / len(codes)


def advice(reveal, seat, rng):
    """The guess that wasted most, against a stronger one out of a sample; "" when none stands out.
    Guesses made after a faked hint are left alone: the player could not know."""
    k, codes, worst = str(seat), duel.CODES, None
    for i, (t, clue) in enumerate(zip(reveal["tries"][k], true_clues(reveal, seat))):
        if clue is None:
            continue
        after = duel.fitting([clue], codes)
        if t["k"] == "guess" and i and len(codes) > 4 and t["h"] != [4, 0]:
            better, _ = duelbot.best_guess(codes, rng)
            would = usual(codes, better)
            if would < 0.6 * min(len(after), usual(codes, t["g"])) and (not worst or len(after) - would > worst[0]):
                worst = (len(after) - would, f"turn {t['t']}: {t['g']} left {len(after)} codes; {better} would usually "
                                             f"have left about {max(1, round(would))}")
        if str(i) in reveal["true"][k]:
            break
        codes = after
    return worst[1] if worst else ""


def lines(reveal, you, names, rng):
    them = duel.other(you)
    name = names[them]
    out = [WHY[reveal["why"]]] if reveal["why"] in WHY else []
    out.append(f"your code {reveal['codes'][str(you)]}  ·  {name}'s code {reveal['codes'][str(them)]}")
    for seat in (you, them):
        left = " > ".join(str(n) for n in trail(reveal, seat))
        if left:
            out.append(f"codes left, {'you' if seat == you else name}: {left}")
    for seat in (you, them):
        who, trick, call = names[seat], reveal["tricks"].get(str(seat)), reveal["liar"].get(str(seat))
        if trick and trick["k"] == "move":
            out.append(f"{who} moved the lock on turn {trick['t']}, from {trick['from']}")
        elif trick and trick["i"] is not None:
            faked = reveal["tries"][str(duel.other(seat))][trick["i"]]
            out.append(f"{who} faked the hint for {faked['g']} on turn {faked['t']}")
        if call:
            bluff = f"{name}'s" if seat == you else "your"
            out.append(f"{who} called {bluff} bluff" if call["right"] else f"{who} called liar on a true hint")
    tip = advice(reveal, you, rng)
    if tip:
        out.append(tip)
    elif reveal["winner"] != you and any(t["k"] == "guess" and t["h"][0] == 3 for t in reveal["tries"][str(you)]):
        out.append("you were one digit away")
    return out
