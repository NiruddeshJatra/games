"""Pieces shared by the screens: the window, buttons, chalk ink and dust, board geometry."""
import math
import random
import sys

import pygame as pg

from . import chalk
from .chalk import BLUE, CHALK, DIM, H, PINK, SLATE, W, YELLOW

WEB = sys.platform == "emscripten"
BOARD = pg.Rect(75, 190, 450, 450)
CELL = 150
COLOR = {"X": CHALK, "O": YELLOW, "T": PINK, "S": BLUE}

OK_KEYS = (pg.K_RETURN, pg.K_KP_ENTER, pg.K_SPACE)


def cell_size(n):
    """Width of one square on an n x n board (3x3, 4x4 or 5x5)."""
    return BOARD.width // n


def _origin(n):
    pad = (BOARD.width - n * cell_size(n)) // 2
    return BOARD.left + pad, BOARD.top + pad


def cell_center(i, n=3):
    cs = cell_size(n)
    x0, y0 = _origin(n)
    return x0 + (i % n) * cs + cs // 2, y0 + (i // n) * cs + cs // 2


def cell_at(pos, n=3):
    cs = cell_size(n)
    x0, y0 = _origin(n)
    col, row = (pos[0] - x0) // cs, (pos[1] - y0) // cs
    if not (0 <= col < n and 0 <= row < n):
        return None
    return row * n + col


def grid_lines(n):
    """The board's chalk lines as ((x1, y1), (x2, y2)) pairs: verticals, then horizontals."""
    cs = cell_size(n)
    x0, y0 = _origin(n)
    size = n * cs
    verticals = [((x0 + k * cs, y0 + 8), (x0 + k * cs, y0 + size - 8)) for k in range(1, n)]
    horizontals = [((x0 + 8, y0 + k * cs), (x0 + size - 8, y0 + k * cs)) for k in range(1, n)]
    return verticals + horizontals


def mark_strokes(mark, center, rng, scale=1.0, color=None):
    """A mark drawn in chalk: X, O, a triangle (T) or a square (S), in its seat colour or `color`."""
    cx, cy = center
    s = 44 * scale
    width = max(5, round(11 * scale))

    def j():
        return rng.uniform(-5, 5) * scale

    if mark == "X":
        return [chalk.line((cx - s + j(), cy - s + j()), (cx + s + j(), cy + s + j()), width, color or CHALK, rng),
                chalk.line((cx + s + j(), cy - s + j()), (cx - s + j(), cy + s + j()), width, color or CHALK, rng)]
    if mark == "T":
        top, left, right = (cx + j(), cy - s + j()), (cx - s + j(), cy + s * 0.8 + j()), (cx + s + j(), cy + s * 0.8 + j())
        return [chalk.line(a, b, width, color or PINK, rng) for a, b in ((top, right), (right, left), (left, top))]
    if mark == "S":
        k = s * 0.85
        corners = [(cx - k + j(), cy - k + j()), (cx + k + j(), cy - k + j()),
                   (cx + k + j(), cy + k + j()), (cx - k + j(), cy + k + j())]
        return [chalk.line(corners[i], corners[(i + 1) % 4], width, color or BLUE, rng) for i in range(4)]
    return [chalk.arc(center, rng.uniform(44, 48) * scale, rng.uniform(42, 46) * scale, rng.uniform(-2.4, -1.2),
                      math.tau * 1.08, max(5, round(10 * scale)), color or YELLOW, rng)]


def tally_stroke(side, k, color, rng):
    """The k-th tally mark (0-based) for the left or right player: |||| then a slash."""
    group, n = divmod(k, 5)
    x0 = 44 + group * 62 if side == "L" else W - 44 - 46 - group * 62
    if n < 4:
        x = x0 + n * 12 + rng.uniform(-2, 2)
        return chalk.line((x, 94 + rng.uniform(-3, 3)), (x + rng.uniform(-3, 3), 132 + rng.uniform(-3, 3)),
                          5, color, rng)
    return chalk.line((x0 - 8, 126), (x0 + 46, 98), 5, color, rng)


# ---------------------------------------------------------------- helpers

class Ink:
    """Strokes being drawn right now, each with its own start time and speed."""

    def __init__(self):
        self.queue = []

    def add(self, stroke, start, duration):
        self.queue.append((stroke, start, duration))

    def busy(self):
        return bool(self.queue)

    def update(self, layer, now, dust):
        for item in list(self.queue):
            stroke, start, duration = item
            if now < start:
                continue
            if stroke.paint(layer, min(1.0, (now - start) / duration)):
                self.queue.remove(item)
            dust.emit(stroke.head)


class Dust:
    """Specks of chalk that fall off the chalk and the eraser."""

    def __init__(self):
        self.bits = []
        self.rng = random.Random()

    def emit(self, pos, chance=0.6):
        if self.rng.random() < chance and len(self.bits) < 200:
            r = self.rng
            self.bits.append([pos[0], pos[1], r.uniform(-25, 25), r.uniform(-15, 15), r.uniform(0.4, 0.9)])

    def update(self, dt):
        for b in self.bits:
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            b[3] += 200 * dt
            b[4] -= dt
        self.bits = [b for b in self.bits if b[4] > 0]

    def draw(self, surf):
        for x, y, _, _, life in self.bits:
            surf.fill(chalk.mix(SLATE, CHALK, min(1.0, life * 1.4) * 0.8), (int(x), int(y), 2, 2))


class Button:
    def __init__(self, label, center, action, size=(360, 58), sub=None, seed=1, on=False):
        self.label, self.sub, self.action, self.on = label, sub, action, on
        self.rect = pg.Rect((0, 0), size)
        self.rect.center = center
        rng = random.Random(seed)
        self.outline = chalk.drawn(chalk.box(pg.Rect((12, 12), size), CHALK, 3, rng),
                                   (size[0] + 24, size[1] + 24))
        self.glow = pg.Surface(size, pg.SRCALPHA)
        self.glow.fill((255, 255, 255, 16))

    def draw(self, surf, focused, arrow):
        if focused:
            surf.blit(self.glow, self.rect)
            surf.blit(arrow, (self.rect.left - 52, self.rect.centery - arrow.get_height() // 2))
        self.outline.set_alpha(255 if focused or self.on else 140)
        surf.blit(self.outline, self.rect.move(-12, -12))
        color = YELLOW if self.on else CHALK if focused else chalk.mix(CHALK, SLATE, 0.18)
        label = chalk.text(self.label, 30, color)
        if self.sub:
            surf.blit(label, label.get_rect(center=(self.rect.centerx, self.rect.centery - 13)))
            sub = chalk.text(self.sub, 22, DIM)
            surf.blit(sub, sub.get_rect(center=(self.rect.centerx, self.rect.centery + 17)))
        else:
            surf.blit(label, label.get_rect(center=self.rect.center))


class Screen:
    """The window. The game is drawn at 600x800 and scaled to fit the window."""

    def __init__(self):
        if WEB:
            pg.display.set_mode((W, H))
        else:
            screen_h = pg.display.get_desktop_sizes()[0][1]
            h = max(480, min(H, screen_h - 110))
            pg.display.set_mode((round(h * W / H), h), pg.RESIZABLE)
        self.scale, self.offset = 1.0, (0, 0)

    def present(self, canvas, shake=(0, 0)):
        window = pg.display.get_surface()
        ww, wh = window.get_size()
        self.scale = min(ww / W, wh / H)
        size = (round(W * self.scale), round(H * self.scale))
        self.offset = ((ww - size[0]) // 2, (wh - size[1]) // 2)
        window.fill(chalk.BACKDROP)
        pos = (self.offset[0] + shake[0] * self.scale, self.offset[1] + shake[1] * self.scale)
        window.blit(canvas if size == (W, H) else pg.transform.smoothscale(canvas, size), pos)
        pg.display.flip()

    def to_canvas(self, pos):
        return (int((pos[0] - self.offset[0]) / self.scale), int((pos[1] - self.offset[1]) / self.scale))


def star(surf, center, radius, color, filled=True):
    x, y = center
    pts = [(x + math.sin(k * math.pi / 5) * (radius if k % 2 == 0 else radius * 0.45),
            y - math.cos(k * math.pi / 5) * (radius if k % 2 == 0 else radius * 0.45)) for k in range(10)]
    pg.draw.polygon(surf, color, pts, 0 if filled else 2)
