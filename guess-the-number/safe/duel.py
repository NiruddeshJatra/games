"""The rules of the Safecracker Duel: two hidden codes, cracked at the same time.

No pygame in here. The state has the same shape as the server's
(backend/0011_duel.sql): everything both players may see, plus "secret".
`public` and `mine` are what one player is sent, so the screens draw a duel
against the computer and an online one the same way. Seats are 1 and 2, "1" and
"2" as keys.
"""
from itertools import permutations

MOVES, ASKS = 7, 3                  # moves a round, and how many of them may be questions
HIDE_TIME, TURN_TIME = 20, 25       # seconds
OUT_AFTER = 3                       # missed turns in a row
CODES = ["".join(p) for p in permutations("0123456789", 4) if p[0] != "0"]
VALID = frozenset(CODES)

CARDS = {
    "sum": "sum of all four", "even": "how many are even", "big": "how many are 5 or more", "high": "the highest digit",
    "low": "the lowest digit", "spread": "highest minus lowest", "first": "first two added", "last": "last two added",
    "parity": "odd or even, in order", "climb": "up or down, in order", "outer": "outer two minus inner two"}


class Refused(Exception):
    """A move the rules do not allow; the text is for the player."""


def hint(code, guess):
    gold = (code[0] == guess[0]) + (code[1] == guess[1]) + (code[2] == guess[2]) + (code[3] == guess[3])
    same = (guess[0] in code) + (guess[1] in code) + (guess[2] in code) + (guess[3] in code)
    return [gold, same - gold]


def ask(card, code):
    """The answer on a card about a code, as text (the server's answers are text too)."""
    a, b, c, d = n = [int(x) for x in code]
    if card == "parity":
        return "".join("o" if x % 2 else "e" for x in n)
    if card == "climb":
        return "".join("u" if y > x else "d" for x, y in zip(n, n[1:]))
    return str({"sum": sum(n), "even": sum(x % 2 == 0 for x in n), "big": sum(x >= 5 for x in n), "high": max(n),
                "low": min(n), "spread": max(n) - min(n), "first": a + b, "last": c + d, "outer": a + d - b - c}[card])


def fits(code, clues):
    """Whether a code agrees with clues: ("guess", code guessed, hint) or ("ask", card, answer)."""
    return all((hint(code, what) if kind == "guess" else ask(what, code)) == told for kind, what, told in clues)


def fitting(clues, codes=CODES):
    return [c for c in codes if fits(c, clues)]


# ---------------------------------------------------------------- a match

def new_match(best, rng):
    d = {"mode": "duel", "best": best, "need": best // 2 + 1, "maxr": best + 2, "round": 0,
         "wins": {"1": 0, "2": 0}, "marks": {"1": "red", "2": "blue"}, "rounds": [], "reveal": None}
    _new_round(d, rng)
    return d


def _new_round(d, rng):
    d.update(round=d["round"] + 1, phase="hide", turn=0, cards=rng.sample(list(CARDS), 3), locked=[],
             left={"1": MOVES, "2": MOVES}, asks={"1": 0, "2": 0}, tries={"1": [], "2": []}, liar={},
             miss={"1": 0, "2": 0},
             secret={"codes": {}, "moves": {}, "answers": {"1": {}, "2": {}}, "tricks": {}, "true": {"1": {}, "2": {}}})


def other(seat):
    return 3 - seat


def public(d):
    return {k: v for k, v in d.items() if k != "secret"}


def mine(d, seat):
    """What only this player may see."""
    s, k = d["secret"], str(seat)
    return {"code": s["codes"].get(k), "answers": s["answers"][k], "trick": s["tricks"].get(k), "move": s["moves"].get(k)}


def clues(d, seat, true=False):
    """What `seat` was told about the rival's code; with `true`, the truth behind a faked hint."""
    s, k, out = d["secret"], str(seat), []
    for i, t in enumerate(d["tries"][k]):
        if t["k"] == "guess":
            out.append(("guess", t["g"], (s["true"][k].get(str(i)) if true else None) or t["h"]))
        elif t["k"] == "ask":
            out.append(("ask", t["q"], s["answers"][k][str(i)]))
    return out


def other_codes(d, seat):
    """Where this player's lock could move: every other code that fits all the rival has been told."""
    now = d["secret"]["codes"][str(seat)]
    return [c for c in fitting(clues(d, other(seat))) if c != now]


def hide(d, seat, code):
    if d["phase"] != "hide" or seat in d["locked"]:
        raise Refused("your code is set")
    if code not in VALID:
        raise Refused("four different digits, not starting with 0")
    d["secret"]["codes"][str(seat)] = code
    d["locked"] = sorted(d["locked"] + [seat])
    if len(d["locked"]) == 2:
        d.update(phase="play", turn=1, locked=[])


def lock_in(d, seat, move):
    """Lock in this turn's move: {"guess": code} or {"ask": card}, perhaps with a "trick"."""
    s, k = d["secret"], str(seat)
    if d["phase"] != "play" or seat in d["locked"] or not d["left"][k]:
        raise Refused("you are locked in")
    if "ask" in move:
        if d["asks"][k] >= ASKS:
            raise Refused("no questions left")
        if move["ask"] not in d["cards"]:
            raise Refused("that card is gone")
    elif move.get("guess") not in VALID:
        raise Refused("four different digits, not starting with 0")
    trick = move.get("trick")
    if trick is not None:
        if trick not in ("fake", "move"):
            raise Refused("no such trick")
        if k in s["tricks"]:
            raise Refused("one trick a round")
        if trick == "move" and (move.get("code") not in VALID or move["code"] == s["codes"][k]
                                or not fits(move["code"], clues(d, other(seat)))):
            raise Refused("that code does not fit what they know")
    s["moves"][k] = dict(move)
    d["miss"][k] = 0
    d["locked"] = sorted(d["locked"] + [seat])


def liar(d, seat, i):
    """Call one of your hints a lie. True if it was: you see the true one. If not, a move is gone."""
    s, k = d["secret"], str(seat)
    if d["phase"] != "play" or seat in d["locked"] or not d["left"][k]:
        raise Refused("you are locked in")
    if k in d["liar"]:
        raise Refused("one call a round")
    if not (isinstance(i, int) and 0 <= i < len(d["tries"][k]) and d["tries"][k][i]["k"] == "guess"):
        raise Refused("pick one of your hints")
    truth = s["true"][k].get(str(i))
    if truth:
        t = d["tries"][k][i]
        t["was"], t["h"] = t["h"], truth
    else:
        d["left"][k] -= 1
    d["liar"][k] = {"i": i, "right": bool(truth)}
    return bool(truth)


def ready(d):
    """Whether the turn can be settled: everyone with a move left has locked in."""
    return d["phase"] == "play" and all(k in d["locked"] or not d["left"][str(k)] for k in (1, 2))


def time_up(d, rng):
    """The clock ran out: a random code, or a lost move. Returns the seats now out of the match."""
    out = []
    for seat in (1, 2):
        k = str(seat)
        if seat in d["locked"]:
            continue
        if d["phase"] == "hide":
            d["secret"]["codes"][k] = rng.choice(CODES)
        elif d["left"][k]:
            d["miss"][k] += 1
            d["secret"]["moves"][k] = {"miss": True}
            if d["miss"][k] >= OUT_AFTER:
                out.append(seat)
    if d["phase"] == "hide":
        d.update(phase="play", turn=1, locked=[])
    else:
        d["locked"] = [1, 2]
    return out


def false_hint(code, guess, shown):
    """A wrong hint that fits everything shown so far, as close to the true one as can be; None if there is none."""
    truth, count = hint(code, guess), {}
    for c in fitting(shown):
        h = tuple(hint(c, guess))
        count[h] = count.get(h, 0) + 1
    lies = [h for h in count if list(h) != truth and h != (4, 0)]
    if not lies:
        return None
    return list(min(lies, key=lambda h: (abs(h[0] - truth[0]) + abs(h[1] - truth[1]), -count[h], h)))


def settle(d, rng, seconds=0):
    """Show both moves. Returns {} while the round goes on, {"round": winner or 0} when it
    ends, and "match" with it when that was the last one."""
    s, turn, cracked, taken = d["secret"], d["turn"], [], []
    for k, m in s["moves"].items():                            # tricks first: a lock moves before a guess lands
        if m.get("trick") == "move":
            s["tricks"][k] = {"k": "move", "t": turn, "from": s["codes"][k]}
            s["codes"][k] = m["code"]
        elif m.get("trick") == "fake":
            s["tricks"][k] = {"k": "fake", "t": turn, "i": None}
    for seat in (1, 2):
        k, them, m = str(seat), str(other(seat)), s["moves"].get(str(seat))
        if not m:
            continue
        i, code = len(d["tries"][k]), s["codes"][them]
        d["left"][k] -= 1
        if "miss" in m:
            d["tries"][k].append({"t": turn, "k": "miss"})
        elif "ask" in m:
            d["asks"][k] += 1
            taken.append(m["ask"])
            s["answers"][k][str(i)] = ask(m["ask"], code)
            d["tries"][k].append({"t": turn, "k": "ask", "q": m["ask"]})
        else:
            h = truth = hint(code, m["guess"])
            fake = s["tricks"].get(them)
            if h == [4, 0]:
                cracked.append(seat)
            elif fake and fake["k"] == "fake" and fake["i"] is None:
                h = false_hint(code, m["guess"], clues(d, seat))
                if h:
                    s["true"][k][str(i)], fake["i"] = truth, i
                else:                                          # nobody would believe any: the trick is kept
                    h = truth
                    del s["tricks"][them]
            d["tries"][k].append({"t": turn, "k": "guess", "g": m["guess"], "h": h})
    for card in set(taken):
        d["cards"][d["cards"].index(card)] = rng.choice([c for c in CARDS if c not in d["cards"]])
    s["moves"], d["locked"] = {}, []
    if cracked or not any(d["left"].values()):
        return _end_round(d, cracked, rng, seconds)
    d["turn"] += 1
    return {}


def codes_left(d, turn):
    """How many codes fit everything each player had truly been told by the end of a turn."""
    out = {}
    for k in ("1", "2"):
        told = [t["t"] for t in d["tries"][k] if t["k"] != "miss"]
        out[k] = len(fitting([c for t, c in zip(told, clues(d, int(k), true=True)) if t <= turn]))
    return out


def _fewer(count):
    """The seat with the smaller number, 0 when they are level."""
    return 0 if count["1"] == count["2"] else 1 if count["1"] < count["2"] else 2


def _end_round(d, cracked, rng, seconds):
    s, left = d["secret"], None
    if len(cracked) == 1:
        win, why = cracked[0], "crack"
    elif cracked:                                              # both, on the same turn
        win, why = _fewer(d["asks"]), "asks"
    else:
        left = codes_left(d, d["turn"])
        win, why = _fewer(left), "left"
    for back in range(d["turn"] - 1, 0, -1):                   # level: who was closer a turn ago, or before that
        if win:
            break
        win, why = _fewer(codes_left(d, back)), "closer"
    why = why if win else "level"
    if win:
        d["wins"][str(win)] += 1
    d["reveal"] = {"round": d["round"], "winner": win, "why": why, "codes": s["codes"], "tricks": s["tricks"],
                   "true": s["true"], "answers": s["answers"], "tries": d["tries"], "left": left, "liar": d["liar"]}
    d["rounds"] = d["rounds"] + [{"w": win, "s": seconds, "mv": {k: len(d["tries"][k]) for k in ("1", "2")},
                                  "asks": d["asks"]}]
    out = {"round": win}
    a, b = d["wins"]["1"], d["wins"]["2"]
    if max(a, b) >= d["need"] or d["round"] >= d["maxr"]:
        out["match"] = 0 if a == b else 1 if a > b else 2
        d["phase"] = "over"
    else:
        _new_round(d, rng)
    return out
