"""The chalk card at the end of a round and of a match."""
import pygame as pg

from engine import roundcard as rc

from . import chalk, store
from .chalk import CHALK, DIM, PINK, SLATE, YELLOW
from .ui import Button, star

TONE = {"win": YELLOW, "lose": PINK, "draw": CHALK}


class EndCardMixin(rc.CardHost):
    def log_move(self):
        """Offline: count the move just made, and how long the player took over it."""
        m = self.match
        tally = m.tally
        tally["mv"][m.turn] = tally["mv"].get(m.turn, 0) + 1
        if m.human_turn():
            tally["slow"][m.turn] = max(tally["slow"].get(m.turn, 0), self.now - m.turn_at)

    def card_stats(self, rounds, me, winner):
        """The 2 x 2 numbers for one round, or the totals of several. me None: anyone's slowest move."""
        rounds = [r for r in rounds if r]
        if not rounds:
            return []
        slow = [s for r in rounds for who, s in r["slow"].items() if me is None or who == str(me)]
        return [("moves", str(sum(sum(r["mv"].values()) for r in rounds))),
                ("time", rc.clock(sum(r["s"] for r in rounds))),
                ("slowest move", rc.clock(max(slow)) if slow else "-"),
                ("wins in a row", str(rc.in_a_row(self.match.winners, winner) if winner else 0))]

    def fastest_win(self, seconds):
        """The gold line if this was the quickest win on this board on this device."""
        m = self.match
        key = f"fast_{m.rmode or m.mode}_{m.n}" + (f"_{m.level}" if m.mode == "school" else "")
        new = rc.beats(self.data["options"], key, max(1, round(seconds * 10)), low=True)
        store.save(self.data)
        return f"fastest win yet: {rc.clock(seconds)}" if new else ""

    def make_card(self, title, tone, items, **kw):
        """Put the card up; items are its buttons as (label, action)."""
        card = rc.RoundCard(title, tone, buttons=len(items), **kw)
        card.buttons = [Button(label, spot, action, size=size, seed=111 + k)
                        for k, ((label, action), (spot, size)) in enumerate(zip(items, card.slots))]
        self.match.end, self.focus = card, 0
        return card

    def draw_end_card(self):
        card = self.end_card()
        if not card or not card.visible:
            return
        c, r = self.canvas, card.rect.move(0, card.offset)
        pg.draw.rect(c, chalk.mix(SLATE, (0, 0, 0), 0.25), r, border_radius=8)
        pg.draw.rect(c, CHALK, r, 3, border_radius=8)
        pg.draw.rect(c, DIM, r.inflate(-14, -14), 1, border_radius=5)
        self.write_card(chalk.text, {"title": TONE[card.tone], "score": CHALK, "xp": YELLOW, "gold": YELLOW,
                                     "label": DIM, "value": CHALK, "line": DIM, "wait": YELLOW},
                        {"title": "title", "score": "title", "xp": "title"})
        for k, color in enumerate(card.pips):
            x = 300 + (k - (len(card.pips) - 1) / 2) * 26
            pg.draw.circle(c, color, (round(x), card.pips_y + card.offset), 8)
        if card.stars is not None:
            for k in range(3):
                star(c, (300 + (k - 1) * 62, card.stars_y + card.offset), 24,
                     YELLOW if k < card.stars else DIM, k < card.stars)

    def veil_buttons(self):
        """The card's buttons look asleep until they work."""
        card = self.end_card()
        if card and card.settled and not card.ready:
            for b in card.buttons:
                veil = pg.Surface((b.rect.width + 8, b.rect.height + 8), pg.SRCALPHA)
                veil.fill((*chalk.mix(SLATE, (0, 0, 0), 0.25), 170))
                self.canvas.blit(veil, b.rect.move(-4, -4))
