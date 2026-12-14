"""Everything that makes the game look like chalk on a blackboard.

A chalk stroke is a list of little grains along a slightly wobbly line. The
grains can be painted bit by bit, so marks look like they are drawn by hand.
All randomness here is seeded, so the board looks the same on the desktop and
in a browser.
"""
import math
import os
import random
import sys

import pygame as pg

W, H = 600, 800                       # the game is drawn at this size, then scaled
SLATE = (37, 51, 46)
CHALK = (236, 233, 222)
YELLOW = (246, 212, 104)
PINK = (244, 132, 132)
DIM = (139, 156, 149)
WOOD = (120, 80, 46)
WOOD_DARK = (78, 50, 27)
WOOD_LIGHT = (156, 112, 70)
FELT = (70, 70, 78)
BLUE = (120, 180, 240)
BACKDROP = (20, 28, 25)               # around the board when the window is a different shape

# fonts sit next to main.py; a frozen .exe unpacks them into sys._MEIPASS
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FONT_FILES = {"title": "CaveatBrush-Regular.ttf", "hand": "PatrickHand-Regular.ttf"}


def mix(a, b, f):
    return tuple(round(x + (y - x) * f) for x, y in zip(a, b))


_fonts = {}


def font(kind, size):
    if (kind, size) not in _fonts:
        path = os.path.join(BASE_DIR, "fonts", FONT_FILES[kind])
        _fonts[kind, size] = pg.font.Font(path, size)
    return _fonts[kind, size]


_grain_tile = None


def _grain():
    """A small tile of uneven see-through specks that makes text look chalky."""
    global _grain_tile
    if _grain_tile is None:
        rng = random.Random(7)
        _grain_tile = pg.Surface((64, 64), pg.SRCALPHA)
        for y in range(64):
            for x in range(64):
                r = rng.random()
                _grain_tile.set_at((x, y), (255, 255, 255, 255 if r > 0.3 else 150 if r > 0.12 else 60))
    return _grain_tile


_texts = {}


def text(words, size, color=CHALK, kind="hand"):
    """Words written in chalk (cached, so it is cheap to call every frame)."""
    key = (words, size, color, kind)
    if key not in _texts:
        surf = font(kind, size).render(words, True, color)
        tile = _grain()
        shift = sum(map(ord, words)) % 64
        for y in range(-shift, surf.get_height(), 64):
            for x in range(-shift, surf.get_width(), 64):
                surf.blit(tile, (x, y), special_flags=pg.BLEND_RGBA_MULT)
        _texts[key] = surf.convert_alpha() if pg.display.get_surface() else surf
    return _texts[key]


def wrap(words, size, width, kind="hand"):
    """Split a sentence into lines that fit `width` pixels."""
    lines, line = [], ""
    for word in words.split():
        trial = f"{line} {word}".strip()
        if line and font(kind, size).size(trial)[0] > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


# ---------------------------------------------------------------- strokes

class Stroke:
    """One stroke of chalk that can be painted a little at a time."""

    def __init__(self, points, width, color, rng):
        self.grains = _grains(points, width, color, rng)
        self.done = 0                     # grains already painted
        self.head = points[0]             # where the chalk is now (for dust)

    def paint(self, surface, upto=1.0):
        """Paint the stroke up to `upto` (0..1). True once it is all drawn."""
        grains, i = self.grains, self.done
        while i < len(grains) and grains[i][4] <= upto:
            x, y, s, c, _ = grains[i]
            surface.fill(c, (x, y, s, s))
            i += 1
        if i:
            self.head = grains[i - 1][:2]
        self.done = i
        return i >= len(grains)


def _grains(points, width, color, rng):
    lengths = [0.0]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        lengths.append(lengths[-1] + math.hypot(x2 - x1, y2 - y1))
    total = lengths[-1] or 1.0
    steps = max(2, int(total / 1.3))
    per_step = max(2, round(width / 3.6))
    grains, seg = [], 0
    for k in range(steps + 1):
        d = total * k / steps
        while seg < len(points) - 2 and lengths[seg + 1] < d:
            seg += 1
        (x1, y1), (x2, y2) = points[seg], points[seg + 1]
        f = (d - lengths[seg]) / ((lengths[seg + 1] - lengths[seg]) or 1.0)
        x, y = x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
        t = k / steps
        half = width * (0.6 + 0.4 * min(1.0, t * 5, (1 - t) * 5)) / 2   # thinner at the ends
        for _ in range(per_step):
            if rng.random() < 0.2:
                continue
            shade = rng.randint(-34, 6)
            c = tuple(max(0, min(255, v + shade)) for v in color)
            grains.append((int(x + rng.uniform(-half, half)), int(y + rng.uniform(-half, half)),
                           rng.choice((1, 2, 2, 3)), c, t))
    return grains


def line(p1, p2, width, color, rng, wobble=1.6):
    (x1, y1), (x2, y2) = p1, p2
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length, dx / length
    phase, waves = rng.uniform(0, math.tau), rng.uniform(0.6, 1.4)
    n = max(2, int(length / 25))
    points = []
    for k in range(n + 1):
        t = k / n
        off = wobble * math.sin(phase + t * math.tau * waves)
        points.append((x1 + dx * t + nx * off, y1 + dy * t + ny * off))
    return Stroke(points, width, color, rng)


def arc(center, rx, ry, start, sweep, width, color, rng, wobble=2.0):
    """A hand-drawn circle; it overshoots a little, like real chalk circles."""
    cx, cy = center
    n = max(8, int(abs(sweep) * max(rx, ry) / 10))
    phase = rng.uniform(0, math.tau)
    points = []
    for k in range(n + 1):
        t = k / n
        a = start + sweep * t
        grow = 1 + 0.06 * t
        off = wobble * math.sin(phase + t * 5)
        points.append((cx + (rx * grow + off) * math.cos(a), cy + (ry * grow + off) * math.sin(a)))
    return Stroke(points, width, color, rng)


def box(rect, color, width, rng):
    """Four strokes around a rectangle, crossing at the corners."""
    r, o = pg.Rect(rect), 7

    def j():
        return rng.uniform(-2.5, 2.5)

    sides = [((r.left - o, r.top + j()), (r.right + o * 0.4, r.top + j())),
             ((r.right + j(), r.top - o * 0.4), (r.right + j(), r.bottom + o)),
             ((r.right + o * 0.4, r.bottom + j()), (r.left - o, r.bottom + j())),
             ((r.left + j(), r.bottom + o * 0.4), (r.left + j(), r.top - o))]
    return [line(a, b, width, color, rng, wobble=1.0) for a, b in sides]


def drawn(strokes, size):
    """A transparent picture with the given strokes fully painted on it."""
    surf = pg.Surface(size, pg.SRCALPHA)
    for stroke in strokes:
        stroke.paint(surf)
    return surf


# ---------------------------------------------------------------- scenery

def blackboard(seed=3):
    """A plain slate filling the whole screen, with old smudges and chalk dust."""
    rng = random.Random(seed)
    surf = pg.Surface((W, H))
    surf.fill(SLATE)
    smudges = pg.Surface((W, H), pg.SRCALPHA)               # old erased chalk
    for _ in range(16):
        cx, cy = rng.uniform(0, W), rng.uniform(0, H)
        w, h = rng.uniform(160, 360), rng.uniform(50, 130)
        for k in range(6):                                  # soft edges: rings fading out
            f = 1 - k / 6
            pg.draw.ellipse(smudges, (255, 255, 255, 2), (cx - w * f / 2, cy - h * f / 2, w * f, h * f))
            surf.blit(smudges, (0, 0))
            smudges.fill((0, 0, 0, 0))
    for _ in range(1600):                                   # chalk dust
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        surf.fill(mix(SLATE, CHALK, rng.uniform(0.08, 0.3)), (x, y, 1, 1))
    return surf


def eraser():
    surf = pg.Surface((100, 40), pg.SRCALPHA)
    pg.draw.rect(surf, WOOD_LIGHT, (0, 0, 100, 16), border_radius=4)
    pg.draw.line(surf, WOOD, (6, 6), (94, 7))
    pg.draw.rect(surf, FELT, (2, 16, 96, 22), border_radius=3)
    pg.draw.rect(surf, mix(FELT, CHALK, 0.25), (2, 33, 96, 5), border_radius=3)
    return surf


def icon(size=256):
    """The app icon: a little slate with a game on it."""
    rng = random.Random(11)
    big = pg.Surface((256, 256), pg.SRCALPHA)
    pg.draw.rect(big, SLATE, (6, 6, 244, 244), border_radius=40)
    pg.draw.rect(big, DIM, (6, 6, 244, 244), 5, border_radius=40)
    strokes = [line((96, 44), (96, 212), 9, CHALK, rng), line((160, 44), (160, 212), 9, CHALK, rng),
               line((44, 96), (212, 96), 9, CHALK, rng), line((44, 160), (212, 160), 9, CHALK, rng),
               line((48, 48), (80, 80), 11, CHALK, rng), line((80, 48), (48, 80), 11, CHALK, rng),
               arc((128, 128), 20, 19, -2, math.tau * 1.08, 10, YELLOW, rng),
               line((176, 176), (208, 208), 11, CHALK, rng), line((208, 176), (176, 208), 11, CHALK, rng)]
    for stroke in strokes:
        stroke.paint(big)
    return pg.transform.smoothscale(big, (size, size))
