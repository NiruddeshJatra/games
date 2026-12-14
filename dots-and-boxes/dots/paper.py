"""Everything that makes the game look like pen on graph paper.

A pen stroke is a list of little dots of ink along a slightly wobbly line. The
dots can be painted bit by bit, so lines look like they are drawn by hand.
All randomness here is seeded, so the page looks the same on the desktop and
in a browser.
"""
import math
import os
import random
import sys

import pygame as pg

W, H = 600, 800                       # the game is drawn at this size, then scaled
PAPER = (248, 246, 238)               # off-white notebook page
GRID = (200, 216, 234)                # faint blue squares
MARGIN = (228, 128, 128)              # the red margin line
INK = (38, 44, 70)                    # dark blue-black pen, for writing
PENCIL = (120, 124, 134)              # grey pencil, for small print
ACCENT = (214, 120, 30)               # orange, for what is chosen
RED = (196, 52, 52)
BLUE = (38, 92, 190)
GREEN = (32, 132, 72)
PURPLE = (124, 60, 170)
RUBBER = (232, 140, 150)              # the pink eraser
BACKDROP = (40, 46, 58)               # the desk around the page when the window is a different shape
SQUARE = 25                           # graph paper square size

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


_texts = {}


def text(words, size, color=INK, kind="hand"):
    """Words written in pen (cached, so it is cheap to call every frame)."""
    key = (words, size, color, kind)
    if key not in _texts:
        surf = font(kind, size).render(words, True, color)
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
    """One pen stroke that can be painted a little at a time."""

    def __init__(self, points, width, color, rng):
        self.dots = _dots(points, width, color, rng)
        self.done = 0                     # dots already painted
        self.head = points[0]             # where the pen is now

    def paint(self, surface, upto=1.0):
        """Paint the stroke up to `upto` (0..1). True once it is all drawn."""
        dots, i = self.dots, self.done
        while i < len(dots) and dots[i][4] <= upto:
            x, y, r, c, _ = dots[i]
            pg.draw.circle(surface, c, (x, y), r)
            i += 1
        if i:
            self.head = dots[i - 1][:2]
        self.done = i
        return i >= len(dots)


def _dots(points, width, color, rng):
    lengths = [0.0]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        lengths.append(lengths[-1] + math.hypot(x2 - x1, y2 - y1))
    total = lengths[-1] or 1.0
    steps = max(2, int(total / 1.2))
    dots, seg = [], 0
    for k in range(steps + 1):
        d = total * k / steps
        while seg < len(points) - 2 and lengths[seg + 1] < d:
            seg += 1
        (x1, y1), (x2, y2) = points[seg], points[seg + 1]
        f = (d - lengths[seg]) / ((lengths[seg + 1] - lengths[seg]) or 1.0)
        t = k / steps
        r = width * (0.75 + 0.25 * min(1.0, t * 6, (1 - t) * 6)) / 2   # a little thinner at the ends
        shade = rng.randint(-10, 8)
        c = tuple(max(0, min(255, v + shade)) for v in color)
        dots.append((x1 + (x2 - x1) * f, y1 + (y2 - y1) * f, max(1.0, r), c, t))
    return dots


def line(p1, p2, width, color, rng, wobble=1.2):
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


def arc(center, rx, ry, start, sweep, width, color, rng, wobble=1.5):
    """A hand-drawn circle; it overshoots a little, like real pen circles."""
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
    r, o = pg.Rect(rect), 5

    def j():
        return rng.uniform(-2, 2)

    sides = [((r.left - o, r.top + j()), (r.right + o * 0.4, r.top + j())),
             ((r.right + j(), r.top - o * 0.4), (r.right + j(), r.bottom + o)),
             ((r.right + o * 0.4, r.bottom + j()), (r.left - o, r.bottom + j())),
             ((r.left + j(), r.bottom + o * 0.4), (r.left + j(), r.top - o))]
    return [line(a, b, width, color, rng, wobble=0.8) for a, b in sides]


def hatch(rect, color, rng, gap=7):
    """Diagonal shading that fills a box, the way you colour one in by hand."""
    r = pg.Rect(rect)
    strokes = []
    for k in range(-r.height, r.width, gap):
        a = (r.left + max(k, 0), r.top + max(-k, 0))
        b = (r.left + min(k + r.height, r.width), r.top + min(r.height, r.width - k))
        if math.dist(a, b) > 4:
            strokes.append(line(a, b, 2, color, rng, wobble=0.6))
    return strokes


def drawn(strokes, size):
    """A transparent picture with the given strokes fully painted on it."""
    surf = pg.Surface(size, pg.SRCALPHA)
    for stroke in strokes:
        stroke.paint(surf)
    return surf


# ---------------------------------------------------------------- scenery

def background(seed=3):
    """A page of graph paper: faint blue squares and a red margin."""
    rng = random.Random(seed)
    surf = pg.Surface((W, H))
    surf.fill(PAPER)
    for _ in range(900):                                    # paper fibres
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        surf.fill(mix(PAPER, PENCIL, rng.uniform(0.04, 0.12)), (x, y, 1, 1))
    for x in range(0, W + 1, SQUARE):
        pg.draw.line(surf, GRID, (x, 0), (x, H))
    for y in range(0, H + 1, SQUARE):
        pg.draw.line(surf, GRID, (0, y), (W, y))
    pg.draw.line(surf, MARGIN, (48, 0), (48, H), 2)
    return surf


def eraser():
    """A pink rubber, used to wipe the page between rounds."""
    surf = pg.Surface((100, 40), pg.SRCALPHA)
    pg.draw.rect(surf, RUBBER, (0, 4, 100, 32), border_radius=8)
    pg.draw.rect(surf, mix(RUBBER, (255, 255, 255), 0.35), (4, 8, 92, 10), border_radius=5)
    pg.draw.rect(surf, mix(RUBBER, INK, 0.25), (0, 4, 100, 32), 2, border_radius=8)
    return surf


def icon(size=256):
    """The app icon: a scrap of graph paper with dots and two coloured boxes."""
    rng = random.Random(11)
    big = pg.Surface((256, 256), pg.SRCALPHA)
    pg.draw.rect(big, PAPER, (6, 6, 244, 244), border_radius=40)
    for k in range(22, 240, 26):
        pg.draw.line(big, GRID, (k, 10), (k, 246), 2)
        pg.draw.line(big, GRID, (10, k), (246, k), 2)
    pg.draw.rect(big, PENCIL, (6, 6, 244, 244), 5, border_radius=40)
    pts = [52, 128, 204]
    strokes = hatch((56, 56, 68, 68), BLUE, rng, gap=11) + hatch((132, 132, 68, 68), RED, rng, gap=11)
    strokes += [line((52, 52), (128, 52), 10, BLUE, rng), line((52, 52), (52, 128), 10, BLUE, rng),
                line((128, 52), (128, 128), 10, BLUE, rng), line((52, 128), (128, 128), 10, RED, rng),
                line((128, 128), (204, 128), 10, RED, rng), line((204, 128), (204, 204), 10, RED, rng),
                line((128, 204), (204, 204), 10, BLUE, rng), line((128, 128), (128, 204), 10, RED, rng)]
    for stroke in strokes:
        stroke.paint(big)
    for x in pts:
        for y in pts:
            pg.draw.circle(big, INK, (x, y), 11)
    return pg.transform.smoothscale(big, (size, size))
