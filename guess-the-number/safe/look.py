"""Everything that makes the game look like a brass safe on a steel door.

Lines are painted as little dots along a path (the same machinery the other
games use), but here they are straight and clean, like engraving. All
randomness is seeded, so the door looks the same on the desktop and in a
browser.
"""
import math
import random

import pygame as pg

W, H = 600, 800                       # the game is drawn at this size, then scaled
PAPER = (28, 33, 40)                  # the steel door (named PAPER so shared code can mix with it)
STEEL = (58, 66, 77)
INK = (236, 230, 214)                 # engraved white, for writing
PENCIL = (138, 148, 160)              # dim steel, for small print
BRASS = (212, 172, 88)
BRASS_DARK = (138, 106, 44)
ACCENT = (255, 206, 96)               # bright brass, for what is chosen
RED = (232, 88, 76)
BLUE = (86, 156, 236)
GREEN = (92, 196, 124)
PURPLE = (178, 128, 232)
BACKDROP = (14, 17, 21)               # around the door when the window is a different shape


def mix(a, b, f):
    return tuple(round(x + (y - x) * f) for x, y in zip(a, b))


_fonts = {}


def font(kind, size):
    """pygame's own sans (ships with pygame, desktop and browser); titles are bold."""
    if (kind, size) not in _fonts:
        f = pg.font.Font(None, round(size * 1.12))
        f.set_bold(kind == "title")
        _fonts[kind, size] = f
    return _fonts[kind, size]


_texts = {}


def text(words, size, color=INK, kind="hand"):
    """Words on the door (cached, so it is cheap to call every frame)."""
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
        shade = rng.randint(-4, 4)
        c = tuple(max(0, min(255, v + shade)) for v in color)
        dots.append((x1 + (x2 - x1) * f, y1 + (y2 - y1) * f, max(1.0, r), c, t))
    return dots


def line(p1, p2, width, color, rng, wobble=0.0):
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


def arc(center, rx, ry, start, sweep, width, color, rng, wobble=0.0):
    """A hand-drawn circle; it overshoots a little, like real pen circles."""
    cx, cy = center
    n = max(8, int(abs(sweep) * max(rx, ry) / 10))
    phase = rng.uniform(0, math.tau)
    points = []
    for k in range(n + 1):
        t = k / n
        a = start + sweep * t
        grow = 1
        off = wobble * math.sin(phase + t * 5)
        points.append((cx + (rx * grow + off) * math.cos(a), cy + (ry * grow + off) * math.sin(a)))
    return Stroke(points, width, color, rng)


def box(rect, color, width, rng):
    """Four strokes around a rectangle, crossing at the corners."""
    r, o = pg.Rect(rect), 0

    def j():
        return 0

    sides = [((r.left - o, r.top + j()), (r.right + o * 0.4, r.top + j())),
             ((r.right + j(), r.top - o * 0.4), (r.right + j(), r.bottom + o)),
             ((r.right + o * 0.4, r.bottom + j()), (r.left - o, r.bottom + j())),
             ((r.left + j(), r.bottom + o * 0.4), (r.left + j(), r.top - o))]
    return [line(a, b, width, color, rng, wobble=0.0) for a, b in sides]


def hatch(rect, color, rng, gap=7):
    """Diagonal shading that fills a box, the way you colour one in by hand."""
    r = pg.Rect(rect)
    strokes = []
    for k in range(-r.height, r.width, gap):
        a = (r.left + max(k, 0), r.top + max(-k, 0))
        b = (r.left + min(k + r.height, r.width), r.top + min(r.height, r.width - k))
        if math.dist(a, b) > 4:
            strokes.append(line(a, b, 2, color, rng, wobble=0.0))
    return strokes


def drawn(strokes, size):
    """A transparent picture with the given strokes fully painted on it."""
    surf = pg.Surface(size, pg.SRCALPHA)
    for stroke in strokes:
        stroke.paint(surf)
    return surf


# ---------------------------------------------------------------- scenery

def rivet(surf, pos, r=6):
    pg.draw.circle(surf, mix(STEEL, (0, 0, 0), 0.4), (pos[0] + 1, pos[1] + 2), r)
    pg.draw.circle(surf, mix(STEEL, INK, 0.25), pos, r)
    pg.draw.circle(surf, mix(STEEL, INK, 0.55), (pos[0] - r // 3, pos[1] - r // 3), max(1, r // 3))


def background(seed=3):
    """A brushed steel door with a rivet in each corner."""
    rng = random.Random(seed)
    surf = pg.Surface((W, H))
    surf.fill(PAPER)
    for y in range(H):                                     # brushed grain
        if rng.random() < 0.55:
            shade = mix(PAPER, STEEL if rng.random() < 0.5 else (0, 0, 0), rng.uniform(0.06, 0.22))
            x = rng.uniform(-200, W)
            pg.draw.line(surf, shade, (x, y), (x + rng.uniform(80, 500), y))
    pg.draw.rect(surf, mix(PAPER, (0, 0, 0), 0.35), (10, 10, W - 20, H - 20), 3, border_radius=18)
    pg.draw.rect(surf, mix(PAPER, STEEL, 0.6), (13, 13, W - 26, H - 26), 1, border_radius=16)
    for pos in ((30, 30), (W - 30, 30), (30, H - 30), (W - 30, H - 30)):
        rivet(surf, pos)
    return surf


def dial_face(radius):
    """The brass dial with 100 ticks; every tenth is numbered."""
    size = radius * 2 + 8
    surf = pg.Surface((size, size), pg.SRCALPHA)
    c = size // 2
    pg.draw.circle(surf, BRASS_DARK, (c, c + 3), radius)
    pg.draw.circle(surf, BRASS, (c, c), radius)
    pg.draw.circle(surf, mix(BRASS, INK, 0.25), (c, c), radius - 4, 2)
    pg.draw.circle(surf, mix(BRASS, BRASS_DARK, 0.5), (c, c), radius - 30)
    pg.draw.circle(surf, BRASS_DARK, (c, c), radius - 30, 2)
    for k in range(100):
        a = tick_angle(k + 1)
        long = (k + 1) % 10 == 0
        r1 = radius - (22 if long else 14)
        pg.draw.line(surf, mix(BRASS_DARK, (0, 0, 0), 0.4),
                     (c + math.cos(a) * r1, c + math.sin(a) * r1),
                     (c + math.cos(a) * (radius - 6), c + math.sin(a) * (radius - 6)), 3 if long else 1)
    return surf


def tick_angle(number):
    """Where a number sits on the dial: 100 at the top, going clockwise."""
    return -math.pi / 2 + (number % 100) / 100 * math.tau


def icon(size=256):
    """The app icon: a brass dial on a steel square."""
    big = pg.Surface((256, 256), pg.SRCALPHA)
    pg.draw.rect(big, STEEL, (6, 6, 244, 244), border_radius=40)
    pg.draw.rect(big, mix(STEEL, (0, 0, 0), 0.4), (6, 6, 244, 244), 6, border_radius=40)
    face = dial_face(96)
    big.blit(face, face.get_rect(center=(128, 128)))
    pg.draw.circle(big, PAPER, (128, 128), 40)
    pg.draw.circle(big, BRASS, (128, 128), 40, 5)
    pg.draw.polygon(big, RED, [(128, 22), (116, 4), (140, 4)])
    for a in range(0, 360, 90):
        x = 128 + math.cos(math.radians(a)) * 20
        y = 128 + math.sin(math.radians(a)) * 20
        pg.draw.circle(big, BRASS, (round(x), round(y)), 7)
    return pg.transform.smoothscale(big, (size, size))
