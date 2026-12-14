"""The solo campaign: ten wall layouts, each with a food goal and a par time.

No pygame in here. A Run plays one level: the snake gets a step faster every
5 foods, every 7th food brings a bonus that fades after a few seconds, from
level 4 every 5th food brings a pill that shortens the snake, and a cleared
level earns 1 to 3 stars.
"""
from . import logic

START_TICK, MIN_TICK, FASTER = 0.15, 0.07, 0.88     # seconds per step, and the ramp every SPEED_EVERY foods
SPEED_EVERY = 5
BONUS_EVERY, BONUS_TIME = 7, 5.0                     # every 7th food a bonus shows, for 5 seconds
PILL_FROM, PILL_EVERY, PILL_TIME, PILL_CUT = 3, 5, 8.0, 3   # from level 4, every 5th food: a pill, 8 s, -3 tail


def _rooms():                                        # a cross with doorways
    return [(15, 0, 1, 6), (15, 9, 1, 12), (15, 24, 1, 6), (0, 15, 6, 1), (9, 15, 12, 1), (24, 15, 6, 1)]


def _posts(xs, ys, size=2):
    return [(x, y, size, size) for x in xs for y in ys]


# name, food to eat, par seconds (for the second star: about 1.4x the hard computer's time), walls as (x, y, w, h)
LEVELS = [
    {"name": "open field", "goal": 10, "par": 40, "rects": []},
    {"name": "four posts", "goal": 11, "par": 44, "rects": _posts((6, 22), (14,)) + _posts((14,), (3, 22))},
    {"name": "two bars", "goal": 12, "par": 52, "rects": [(5, 12, 20, 1), (5, 19, 20, 1)]},
    {"name": "the cross", "goal": 13, "par": 52, "rects": [(14, 10, 2, 10), (10, 14, 10, 2)]},
    {"name": "the ring", "goal": 14, "par": 60,
     "rects": [(3, 3, 10, 1), (17, 3, 10, 1), (3, 26, 10, 1), (17, 26, 10, 1),
               (3, 3, 1, 3), (3, 10, 1, 7), (3, 21, 1, 6), (26, 3, 1, 10), (26, 17, 1, 10)]},
    {"name": "corridors", "goal": 15, "par": 72, "rects": [(10, 10, 1, 20), (19, 0, 1, 20)]},
    {"name": "four rooms", "goal": 16, "par": 64, "rects": _rooms()},
    {"name": "pillars", "goal": 17, "par": 68, "rects": _posts((5, 11, 17, 23), (11, 17, 23))},
    {"name": "the spiral", "goal": 18, "par": 130,
     "rects": [(3, 3, 24, 1), (26, 3, 1, 24), (6, 26, 21, 1), (6, 10, 1, 17), (6, 10, 15, 1),
               (20, 10, 1, 11), (11, 20, 10, 1)]},
    {"name": "the maze", "goal": 19, "par": 78, "rects": _rooms() + _posts((7, 22), (22,)) + [(22, 6, 2, 2)]},
]


def walls(level):
    return {(x + i, y + j) for x, y, w, h in LEVELS[level]["rects"] for i in range(w) for j in range(h)
            if 0 <= x + i < logic.SIZE and 0 <= y + j < logic.SIZE}


def tick(eaten):
    """Seconds per step after `eaten` foods: a step faster every SPEED_EVERY foods."""
    return max(MIN_TICK, round(START_TICK * FASTER ** (eaten // SPEED_EVERY), 4))


def stars(cleared, seconds, par, shown, got):
    """1 for reaching the goal, 2 if under par time, 3 if also every bonus was eaten."""
    if not cleared:
        return 0
    if seconds > par:
        return 1
    return 3 if got >= shown else 2


class Run:
    """One go at one level."""

    def __init__(self, level, rng):
        self.level = level
        self.goal, self.par = LEVELS[level]["goal"], LEVELS[level]["par"]
        self.state = logic.new_game(1, rng, walls=sorted(walls(level)))
        self.eaten, self.elapsed, self.acc = 0, 0.0, 0.0
        self.bonus, self.bonus_left, self.bonus_shown, self.bonus_got = None, 0.0, 0, 0
        self.pill, self.pill_left = None, 0.0
        self.done = None                                  # "clear" or "crash" once it ends

    def update(self, dt, rng):
        """Play `dt` seconds. Returns what happened: "eat", "bonus", "clear", "crash"."""
        if self.done:
            return []
        events = []
        self.elapsed += dt
        self.acc += dt
        if self.bonus:
            self.bonus_left -= dt
            if self.bonus_left <= 0:
                self.bonus = None
        if self.pill:
            self.pill_left -= dt
            if self.pill_left <= 0:
                self.pill = None
        while self.acc >= tick(self.eaten) and not self.done:
            self.acc -= tick(self.eaten)
            events += self._step(rng)
        return events

    def _step(self, rng):
        s = self.state["snakes"]["1"]
        grown = len(s["body"]) + s["grow"]
        if logic.step(self.state, rng):
            self.done = "crash"
            return ["crash"]
        events = []
        if len(s["body"]) + s["grow"] > grown:
            self.eaten += 1
            events.append("eat")
            if self.eaten >= self.goal:
                self.done = "clear"
                return events + ["clear"]
            if self.eaten % BONUS_EVERY == 0:
                self.bonus = self._free_cell(rng)
                if self.bonus:
                    self.bonus_left, self.bonus_shown = BONUS_TIME, self.bonus_shown + 1
            if self.level >= PILL_FROM and self.eaten % PILL_EVERY == 0:
                self.pill, self.pill_left = self._free_cell(rng), PILL_TIME
        if self.bonus and s["body"][0] == self.bonus:
            self.bonus, self.bonus_got = None, self.bonus_got + 1
            events.append("bonus")
        if self.pill and s["body"][0] == self.pill:
            self.pill = None
            del s["body"][max(logic.START_LEN, len(s["body"]) - PILL_CUT):]
            events.append("shrink")
        return events

    def _free_cell(self, rng):
        taken = logic.blocked(self.state) | {tuple(f) for f in self.state["food"]}
        taken |= {tuple(c) for c in (self.bonus, self.pill) if c}
        free = [[x, y] for x in range(logic.SIZE) for y in range(logic.SIZE) if (x, y) not in taken]
        return rng.choice(free) if free else None

    def stars(self):
        return stars(self.done == "clear", self.elapsed, self.par, self.bonus_shown, self.bonus_got)
