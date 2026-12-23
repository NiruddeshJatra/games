"""The computer's characters in the Safecracker Duel.

They are handed only what a player in their seat could know: the public state
and their own secrets.

- forgetful: uses its last two clues only, and no tricks.
- logical: uses every clue, picks strong guesses, asks when a card tells it more.
- trickster: logical, plus it fakes a hint or moves its lock, and calls liar
  when its clues do not add up.
"""
from collections import Counter
from math import log2

from . import duel

CHARACTERS = ("forgetful", "logical", "trickster")
SAMPLE, CARE = 300, 12              # codes a guess is judged against, and guesses compared


def bits(values):
    """How much an answer tells you, on average."""
    count = Counter(values)
    n = sum(count.values())
    return -sum(c / n * log2(c / n) for c in count.values())


def best_guess(codes, rng, care=CARE):
    """A strong guess among the codes still possible, and what it tells."""
    seen = codes if len(codes) <= SAMPLE else rng.sample(codes, SAMPLE)
    tries = rng.sample(codes, min(care, len(codes)))
    told = {g: bits(tuple(duel.hint(c, g)) for c in seen) for g in tries}
    g = max(tries, key=told.get)
    return g, told[g]


def my_clues(state, mine, seat):
    k, out = str(seat), []
    for i, t in enumerate(state["tries"][k]):
        if t["k"] == "guess":
            out.append(("guess", t["g"], t["h"]))
        elif t["k"] == "ask":
            out.append(("ask", t["q"], mine["answers"][str(i)]))
    return out


def their_clues(state, mine, seat):
    """What the rival was told about your code: you can work out what each card said."""
    return [("guess", t["g"], t["h"]) if t["k"] == "guess" else ("ask", t["q"], duel.ask(t["q"], mine["code"]))
            for t in state["tries"][str(duel.other(seat))] if t["k"] != "miss"]


def possible(told):
    """Codes that fit every clue; if none does, those that fit all but one."""
    codes = duel.fitting(told)
    if not codes:
        codes = sorted({c for i in range(len(told)) for c in duel.fitting(told[:i] + told[i + 1:])})
    return codes or duel.CODES


def suspect(state, mine, seat):
    """If your clues cannot all be true: the guess whose hint is most likely the lie."""
    told = my_clues(state, mine, seat)
    if str(seat) in state["liar"] or duel.fitting(told):
        return None
    spots = [i for i, t in enumerate(state["tries"][str(seat)]) if t["k"] != "miss"]
    room = {spots[j]: len(duel.fitting(told[:j] + told[j + 1:])) for j, c in enumerate(told) if c[0] == "guess"}
    i = max(room, key=room.get, default=None)
    return i if i is not None and room[i] else None


def choose(who, state, mine, seat, rng):
    """This turn's move for the character: a guess or a card, perhaps with a trick."""
    told = my_clues(state, mine, seat)
    may_ask = state["asks"][str(seat)] < duel.ASKS
    if who == "forgetful":
        if may_ask and rng.random() < 0.25:
            return {"ask": rng.choice(state["cards"])}
        return {"guess": rng.choice(possible(told[-2:]))}
    codes = possible(told)
    guess, tells = best_guess(codes, rng)
    move = {"guess": guess}
    if may_ask and len(codes) > 2:
        seen = codes if len(codes) <= SAMPLE else rng.sample(codes, SAMPLE)
        card, best = max(((c, bits(duel.ask(c, x) for x in seen)) for c in state["cards"]), key=lambda x: x[1])
        if best > tells:
            move = {"ask": card}
    if who == "trickster" and not mine["trick"]:
        near = duel.fitting(their_clues(state, mine, seat))
        if 2 <= len(near) <= 6 and rng.random() < 0.5:
            move.update(trick="move", code=rng.choice([c for c in near if c != mine["code"]]))
        elif 6 < len(near) <= 120 and rng.random() < 0.5:
            move["trick"] = "fake"
    return move
