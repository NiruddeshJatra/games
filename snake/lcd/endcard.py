"""The box on the LCD at the end of a round, a level, a practice run and an online match."""
import pygame as pg

from engine import roundcard as rc

from . import logic, look, store
from .look import ACCENT, INK, PAPER, PENCIL, RED
from .ui import Button, star

TONE = {"win": ACCENT, "lose": RED, "draw": INK}


def new_tally():
    """What the card needs of a round: food you ate, your longest, the second you crashed and on what."""
    return {"food": 0, "longest": logic.START_LEN, "time": None, "crash": ""}


class EndCardMixin(rc.CardHost):
    CARD_BUTTON, CARD_COLOR = Button, look.mix(PAPER, (255, 255, 255), 0.22)

    def note_growth(self, before, dead, seconds):
        """Called after every step with your length before it."""
        m, me = self.match, str(self.match.you)
        s, t = m.state["snakes"].get(me), m.tally
        if not s:
            return
        length = len(s["body"]) + s["grow"]
        t["food"] += max(0, length - before.get(me, length)) // logic.GROW
        t["longest"] = max(t["longest"], length)
        if me in dead:
            t["time"], t["crash"] = seconds, logic.crash(m.state, me, m.seat_names)

    def snake_stats(self, food=None, seconds=0.0):
        t = self.match.tally
        return [("length", str(t["longest"])), ("food", food or str(t["food"])),
                ("time", rc.clock(seconds if t["time"] is None else t["time"])), ("you", t["crash"] or "still moving")]

    def longest_gold(self, key="longest_snake"):
        longest = self.match.tally["longest"]
        new = rc.beats(self.data["options"], key, longest)
        store.save(self.data)
        return f"longest snake yet: {longest}" if new else ""

    def draw_end_card(self):
        card = self.end_card()
        if not card or not card.visible:
            return
        c, r = self.canvas, card.rect.move(0, card.offset)
        pg.draw.rect(c, PENCIL, r.move(6, 6))                       # a hard LCD shadow
        pg.draw.rect(c, self.CARD_COLOR, r)
        pg.draw.rect(c, INK, r, 4)
        self.write_card(look.text, {"title": TONE[card.tone], "score": INK, "xp": ACCENT, "gold": ACCENT,
                                    "label": PENCIL, "value": INK, "line": PENCIL, "wait": ACCENT},
                        {"title": "title", "score": "title", "xp": "title"})
        self.draw_pips()
        if card.stars is not None:
            for k in range(3):
                star(c, (300 + (k - 1) * 62, card.stars_y + card.offset), 24,
                     INK if k < card.stars else PENCIL, k < card.stars)
