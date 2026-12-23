"""The brass plate at the end of a round, a lock and a match."""
import pygame as pg

from engine import roundcard as rc

from . import look, store
from .look import ACCENT, BRASS, BRASS_DARK, INK, PAPER, PENCIL, RED, STEEL
from .ui import Button, star

TONE = {"win": ACCENT, "lose": RED, "draw": INK}


def round_entry(log, seconds):
    """A cracked safe as the server writes it: who, how long, and each seat's guesses and closest miss."""
    secret, mv, miss = log[-1]["g"], {}, {}
    for e in log:
        seat = str(e["s"])
        mv[seat] = mv.get(seat, 0) + 1
        if e["r"] != "hit":
            miss[seat] = min(miss.get(seat, 100), abs(e["g"] - secret))
    return {"w": log[-1]["s"], "s": seconds, "mv": mv, "miss": miss}


class EndCardMixin(rc.CardHost):
    CARD_BUTTON, CARD_COLOR = Button, look.mix(PAPER, STEEL, 0.35)

    def card_stats(self, rounds, winner, winners):
        if self.match.duel:
            return self.duel_stats(rounds, winner, winners)
        me = str(self.match.you)
        rounds = [r for r in rounds if r]
        if not rounds:
            return []
        miss = [r["miss"][me] for r in rounds if me in r["miss"]]
        return [("your guesses", str(sum(r["mv"].get(me, 0) for r in rounds))),
                ("closest miss", f"off by {min(miss)}" if miss else "-"),
                ("time", rc.clock(sum(r["s"] for r in rounds))),
                ("wins in a row", str(rc.in_a_row(winners, winner) if winner else 0))]

    def crack_gold(self, entry):
        """The gold line if you never cracked a safe in so few guesses on this device."""
        me = self.match.you
        if not entry or entry["w"] != me:
            return ""
        guesses = entry["mv"][str(me)]
        new = rc.beats(self.data["options"], "fewest_guesses", guesses, low=True)
        store.save(self.data)
        return f"cracked in fewest guesses yet: {guesses}" if new else ""

    def round_card(self, seat, secret, rounds, action):
        """A safe was cracked and the match goes on."""
        m = self.match
        seats = sorted(m.seat_names, key=lambda s: s != m.you)
        self.make_card("you cracked it!" if seat == m.you else f"{m.seat_names.get(seat, '?')} cracked it",
                       "win" if seat == m.you else "lose", [("next round", action)],
                       score=[m.state["wins"].get(str(s), 0) for s in seats], gained=seats.index(seat),
                       stats=self.card_stats(rounds[-1:], seat, [r["w"] for r in rounds]),
                       gold=self.crack_gold(rounds[-1] if rounds else None), lines=[f"the safe opened on {secret}"])

    def match_card(self, tone, winner, rounds, items, **kw):
        m = self.match
        seats = sorted(m.seat_names, key=lambda s: s != m.you)
        wins = [m.state["wins"].get(str(s), 0) for s in seats]
        card = self.make_card(m.banner, tone, items, score=wins if any(wins) else None,
                              pips=[m.colour(r["w"]) for r in rounds],
                              stats=self.card_stats(rounds, winner, [r["w"] for r in rounds]), **kw)
        self.sounds.music("win" if tone == "win" else "lose")
        return card

    def draw_end_card(self):
        card = self.end_card()
        if not card or not card.visible:
            return
        c, r = self.canvas, card.rect.move(0, card.offset)
        pg.draw.rect(c, self.CARD_COLOR, r, border_radius=12)
        pg.draw.rect(c, BRASS_DARK, r, 7, border_radius=12)
        pg.draw.rect(c, BRASS, r.inflate(-4, -4), 2, border_radius=11)
        for corner in (r.topleft, r.topright, r.bottomleft, r.bottomright):
            dx, dy = (1 if corner[0] == r.left else -1), (1 if corner[1] == r.top else -1)
            look.rivet(c, (corner[0] + 19 * dx, corner[1] + 19 * dy))
        self.write_card(look.text, {"title": TONE[card.tone], "score": INK, "xp": ACCENT, "gold": ACCENT,
                                    "label": PENCIL, "value": INK, "line": PENCIL, "wait": ACCENT},
                        {"title": "title", "score": "title", "xp": "title"})
        self.draw_pips()
        if card.stars is not None:
            for k in range(3):
                star(c, (300 + (k - 1) * 62, card.stars_y + card.offset), 24,
                     ACCENT if k < card.stars else PENCIL, k < card.stars)
