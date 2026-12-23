"""The card shown when a round or a match ends.

State, timing and layout only: each game draws it with its own text and strokes.
The finished board stays visible for a second, then the card slides over it, the
new point counts up, and the buttons wake a second later, so a tap meant for the
board can never skip the result.
"""
import math

import pygame as pg

SHOW_AFTER = 1.0       # seconds the finished board stays visible
SLIDE = 0.3            # seconds the card takes to slide in
GUARD = 1.0            # seconds the card is up before its buttons work
COUNT = 0.6            # seconds a number takes to count up
OLD_SERVER_WAIT = 3.0  # a server that cannot wait for players starts the next round soon after this
LEFT, WIDTH, MIDDLE = 35, 530, 448
CANVAS_H = 800


def _ease(p):
    """Fast, then slow."""
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


class RoundCard:
    """tone: "win", "lose" or "draw". score: round wins, yours first; gained: whose point is new.
    stars: 0-3 for a solo level, in place of the score. pips: one colour per round of the match.
    buttons: how many there will be; the game makes them at `slots` and puts them in `buttons`."""

    def __init__(self, title, tone, score=None, gained=None, stars=None, gold="", stats=(), xp=None,
                 pips=(), lines=(), buttons=1):
        self.title, self.tone, self.score, self.gained, self.stars = title, tone, score, gained, stars
        self.gold, self.stats, self.xp, self.pips, self.lines = gold, list(stats)[:4], xp, list(pips), list(lines)
        self.buttons, self.pressed, self.wait, self.age = [], False, "", 0.0
        self._lay_out(buttons)

    # timing ----------------------------------------------------------------
    def update(self, dt):
        self.age += dt

    @property
    def up(self):
        """Seconds since the card came up."""
        return self.age - SHOW_AFTER

    @property
    def visible(self):
        return self.up >= 0

    @property
    def settled(self):
        return self.up >= SLIDE

    @property
    def ready(self):
        return self.up >= GUARD

    @property
    def offset(self):
        """How far below its place the card is, while it slides in."""
        return round((1 - _ease(self.up / SLIDE)) * (CANVAS_H - self.rect.top))

    def count(self, n):
        return round(n * _ease(self.up / COUNT))

    def score_text(self):
        landed = self.up >= COUNT
        return " - ".join(str(n - (k == self.gained and not landed)) for k, n in enumerate(self.score))

    def xp_text(self):
        return f"+{self.count(self.xp)} xp"

    # layout ----------------------------------------------------------------
    def _lay_out(self, buttons):
        y, at = 40, {}
        for name, there, step in (("score", self.score, 60), ("stars", self.stars is not None, 58),
                                  ("xp", self.xp, 46), ("pips", self.pips, 40), ("gold", self.gold, 42)):
            if there:
                y += step
                at[name] = y
        at["stats"] = y + 44
        if self.stats:
            y += 44 + 34 * ((len(self.stats) - 1) // 2)
        at["lines"] = y + 36
        if self.lines:
            y += 36 + 26 * (len(self.lines) - 1)
        per_row = 2 if buttons == 4 else max(1, buttons)
        rows = math.ceil(buttons / per_row)
        at["buttons"] = y + 54
        y += 54 + 56 * (rows - 1)
        at["wait"] = y + 44
        height = y + 66
        self.rect = pg.Rect(LEFT, max(164, MIDDLE - height // 2), WIDTH, height)
        self._at = {k: v + self.rect.top for k, v in at.items()}
        self.pips_y, self.stars_y = self._at.get("pips", 0), self._at.get("stars", 0)
        width = {1: 240, 2: 200, 3: 150}[per_row]
        gap = 12
        self.slots = []
        for k in range(buttons):
            row, col = divmod(k, per_row)
            in_row = min(per_row, buttons - row * per_row)
            x = 300 + (col - (in_row - 1) / 2) * (width + gap)
            self.slots.append(((round(x), self._at["buttons"] + 56 * row), (width, 46)))

    def items(self):
        """Every line to write now: (role, words, size, (x, y), align, widest it may be)."""
        out = [("title", self.title, 46, (300, self.rect.top + 40), "center", WIDTH - 40)]
        if self.score:
            out.append(("score", self.score_text(), 60, (300, self._at["score"]), "center", WIDTH - 40))
        if self.xp:
            out.append(("xp", self.xp_text(), 28, (300, self._at["xp"]), "center", WIDTH - 40))
        if self.gold:
            out.append(("gold", self.gold, 26, (300, self._at["gold"]), "center", WIDTH - 40))
        for k, (label, value) in enumerate(self.stats):
            x, y = 66 + 256 * (k % 2), self._at["stats"] + 34 * (k // 2)
            out.append(("label", label, 22, (x, y), "midleft", 120))
            out.append(("value", str(value), 24, (x + 212, y), "midright", 92))
        for k, line in enumerate(self.lines):
            out.append(("line", line, 21, (300, self._at["lines"] + 26 * k), "center", WIDTH - 40))
        if self.wait:
            out.append(("wait", self.wait, 22, (300, self._at["wait"]), "center", WIDTH - 40))
        return out


class CardHost:
    """What the four apps share: `match.end` is the card (or None), and it guards its buttons.
    Each app sets CARD_BUTTON (its Button class) and CARD_COLOR (what its card is made of)."""

    def end_card(self):
        return self.match.end if self.scene == "play" and self.match and not self.paused else None

    def card_buttons(self):
        card = self.end_card()
        return card.buttons if card and card.settled and not card.pressed else []

    def card_blocks(self):
        """True while a tap or key must not press the card's buttons yet."""
        card = self.end_card()
        return bool(card) and not card.ready

    def make_card(self, title, tone, items, **kw):
        """Put the card up; items are its buttons as (label, action)."""
        card = RoundCard(title, tone, buttons=len(items), **kw)
        card.buttons = [self.CARD_BUTTON(label, spot, action, size=size, seed=111 + k)
                        for k, ((label, action), (spot, size)) in enumerate(zip(items, card.slots))]
        self.match.end, self.focus = card, 0
        return card

    def match_items(self, lost_to_a_person=False):
        """The buttons after an online match."""
        items = [("rematch", self.rematch), ("new game", self.new_opponent), ("menu", self.quit_match)]
        if lost_to_a_person:
            items.insert(1, ("revenge", self.revenge))
        return items

    def veil_buttons(self):
        """The card's buttons look asleep until they work."""
        card = self.end_card()
        if card and card.settled and not card.ready:
            for b in card.buttons:
                veil = pg.Surface((b.rect.width + 8, b.rect.height + 8), pg.SRCALPHA)
                veil.fill((*self.CARD_COLOR, 170))
                self.canvas.blit(veil, b.rect.move(-4, -4))

    def draw_pips(self):
        """One mark per round, in the winner's colour."""
        card = self.match.end
        for k, color in enumerate(card.pips):
            x = 300 + (k - (len(card.pips) - 1) / 2) * 26
            pg.draw.circle(self.canvas, color, (round(x), card.pips_y + card.offset), 8)

    def write_card(self, text, colors, kinds):
        """The card's words. text(words, size, color, kind) -> surface; a colour and a font per role."""
        card = self.match.end
        for role, words, size, (x, y), align, widest in card.items():
            surf = text(words, size, colors[role], kinds.get(role, "hand"))
            while surf.get_width() > widest and size > 13:
                size -= 1
                surf = text(words, size, colors[role], kinds.get(role, "hand"))
            self.canvas.blit(surf, surf.get_rect(**{align: (x, y + card.offset)}))

    # online, between rounds ------------------------------------------------
    def press_next(self):
        """"next round", online: tell the server; it starts the round once everyone still in is ready."""
        m = self.match
        if self.request:                                # something else is on its way: press again
            return
        m.end.pressed = True
        if m.view.get("starts_ms") is not None:
            self.send("games_ready", self.got_ready, p_token=self.token(), p_match=m.id)

    def got_ready(self, call):
        if call.ok:
            self.apply_view(call.data)
        elif self.match and self.match.end:
            self.match.end.pressed = False              # it did not get through: press again

    def round_card_done(self):
        """Every frame between online rounds: say who is waited for. True once the next round starts."""
        m, card = self.match, self.match.end
        if m.view.get("starts_ms") is None:
            return card.ready and card.pressed or card.age >= OLD_SERVER_WAIT
        left = m.starts_at - self.now - 1               # the last second draws the new board
        card.wait = waiting_words(m.view, m.seat_names, left)
        return left <= 0


# records and words --------------------------------------------------------------

def beats(options, key, value, low=False):
    """Keep a device record in the save file's options. True only if it beat an earlier one."""
    old = options.get(key)
    if not isinstance(old, int) or isinstance(old, bool):
        options[key] = value
        return False
    if (value < old) if low else (value > old):
        options[key] = value
        return True
    return False


def clock(seconds):
    seconds = round(seconds)
    return f"{seconds} s" if seconds < 60 else f"{seconds // 60}:{seconds % 60:02d}"


def in_a_row(winners, who):
    """How many rounds `who` has just won in a row."""
    n = 0
    for w in reversed(winners):
        if w != who:
            break
        n += 1
    return n


def waiting_words(view, names, starts_in):
    """Online, between rounds: who the next round is waiting for. starts_in: seconds until it starts anyway."""
    ready = view["state"].get("ready") or []
    people = [p["seat"] for p in view["players"] if not p["bot"] and not p["out"]]
    missing = [s for s in people if s not in ready and s != view["you"]]
    if view["you"] in ready:
        if not missing:
            return "starting..."
        left = math.ceil(starts_in)
        return f"waiting for {' and '.join(names[s] for s in missing)}..." + (f" {left}" if left <= 5 else "")
    here = [names[s] for s in people if s in ready]
    return f"{' and '.join(here)} {'are' if len(here) > 1 else 'is'} ready" if here else ""


def rematch_words(view, names, note=""):
    """Online, after a match: who wants another one. Falls back to `note`."""
    people = [p for p in view["players"] if not p["bot"] and p["out"] != "resign"]
    asked = [p for p in people if p["rematch"] and p["seat"] != view["you"]]
    mine = any(p["rematch"] for p in people if p["seat"] == view["you"])
    if mine:
        return ("waiting for them to say yes..." if view["seats"] == 2
                else f"{len(asked) + 1} of {len(people)} want a rematch...")
    if asked:
        return (f"{names[asked[0]['seat']]} wants a rematch!" if len(people) == 2
                else f"{len(asked)} of {len(people)} want a rematch!")
    return note


def match_lines(reason, hint, cheers, most=3):
    """The small print of a match card: how it ended and the rating, then the good news."""
    if len(cheers) > most:
        cheers = cheers[:most - 1] + [f"and {len(cheers) - most + 1} more"]
    return ["  ·  ".join(x for x in (reason, hint) if x)] * bool(reason or hint) + cheers
