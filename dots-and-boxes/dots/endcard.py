"""The slip of paper at the end of a round and of a match."""
import pygame as pg

from engine import roundcard as rc

from . import paper, store
from .paper import ACCENT, INK, PAPER, PENCIL, RED
from .ui import Button, star

TONE = {"win": ACCENT, "lose": RED, "draw": PENCIL}

# A round's scoring moves are [who, boxes, turn], in order; `turn` counts the moves that took nothing.


def longest_chain(gains, mine):
    """The most boxes one of `mine` took in a single turn."""
    turns = {}
    for who, boxes, turn in gains:
        if who in mine:
            turns[who, turn] = turns.get((who, turn), 0) + boxes
    return max(turns.values(), default=0)


def turning_point(gains, winner, misere=False):
    """The box after which the winner stayed ahead (in misère: behind) on boxes to the end."""
    count, total, since, sign = {winner: 0}, 0, None, -1 if misere else 1
    for who, boxes, _ in gains:
        count[who], total = count.get(who, 0) + boxes, total + boxes
        ahead = all(sign * count[winner] > sign * n for k, n in count.items() if k != winner)
        since = (since or total) if ahead and len(count) > 1 - (sign > 0) else None
    if not winner or since is None:
        return "-"
    return "never behind" if since == gains[0][1] else f"box {since}"


class EndCardMixin(rc.CardHost):
    CARD_BUTTON, CARD_COLOR = Button, paper.mix(PAPER, (255, 255, 255), 0.6)

    def card_stats(self, rounds, mine, winner, misere=False, side=lambda who: who):
        """The 2 x 2 numbers of one round, or the totals of several. mine: your seats or inks."""
        rounds = [r for r in rounds if r and "g" in r]
        if not rounds:
            return []
        took = [sum(n for who, n, _ in r["g"] if who in mine) for r in rounds]
        last = (("turning point", turning_point([[side(w), n, t] for w, n, t in rounds[0]["g"]], winner, misere))
                if len(rounds) == 1 else ("best round", f"{max(took)} boxes"))
        return [("boxes", str(sum(took))),
                ("longest chain", str(max(longest_chain(r["g"], mine) for r in rounds))),
                ("time", rc.clock(sum(r["s"] for r in rounds))), last]

    def chain_gold(self, gains, mine):
        """The gold line if this was the longest chain on this device."""
        chain = longest_chain(gains, mine)
        new = chain and rc.beats(self.data["options"], "chain", chain)
        store.save(self.data)
        return f"longest chain yet: {chain} boxes" if new and chain > 1 else ""

    def draw_end_card(self):
        card = self.end_card()
        if not card or not card.visible:
            return
        c, r = self.canvas, card.rect.move(0, card.offset)
        pg.draw.rect(c, paper.mix(PAPER, PENCIL, 0.35), r.move(5, 6))          # its shadow on the page
        pg.draw.rect(c, self.CARD_COLOR, r)
        for y in range(r.top + 30, r.bottom - 8, 26):                          # ruled, like a notebook slip
            pg.draw.line(c, paper.mix(self.CARD_COLOR, paper.GRID, 0.45), (r.left, y), (r.right - 1, y))
        pg.draw.rect(c, INK, r, 3)
        self.write_card(paper.text, {"title": TONE[card.tone], "score": INK, "xp": ACCENT, "gold": ACCENT,
                                     "label": PENCIL, "value": INK, "line": PENCIL, "wait": ACCENT},
                        {"title": "title", "score": "title", "xp": "title"})
        self.draw_pips()
        if card.stars is not None:
            for k in range(3):
                star(c, (300 + (k - 1) * 62, card.stars_y + card.offset), 24,
                     ACCENT if k < card.stars else PENCIL, k < card.stars)
