"""Pieces shared by the screens: the window, buttons, pen strokes, board geometry."""
import math
import random
import sys

import pygame as pg

from . import paper
from .paper import ACCENT, H, INK as PEN, PAPER, PENCIL, W

WEB = sys.platform == "emscripten"
BOARD = pg.Rect(75, 190, 450, 450)
INK = {"blue": paper.BLUE, "red": paper.RED, "green": paper.GREEN, "purple": paper.PURPLE}
# a player's look (engine.progress.LOOKS) as a pen on paper; the chalk colours are too pale to read here
LOOK_INK = {"rose": (205, 70, 130), "sky": (20, 150, 200), "mint": (25, 160, 140), "gold": (190, 145, 20)}

OK_KEYS = (pg.K_RETURN, pg.K_KP_ENTER, pg.K_SPACE)


def gap(n):
    """Distance between neighbouring dots on an n x n board (4, 5 or 6 boxes)."""
    return BOARD.width // n


def dot_pos(r, c, n):
    g = gap(n)
    pad = (BOARD.width - n * g) // 2
    return BOARD.left + pad + c * g, BOARD.top + pad + r * g


def edge_ends(edge, n):
    """The two dots an edge joins (same numbering as logic and the server)."""
    if edge < n * (n + 1):
        r, c = divmod(edge, n)
        return dot_pos(r, c, n), dot_pos(r, c + 1, n)
    r, c = divmod(edge - n * (n + 1), n + 1)
    return dot_pos(r, c, n), dot_pos(r + 1, c, n)


def box_rect(box, n):
    r, c = divmod(box, n)
    x, y = dot_pos(r, c, n)
    return pg.Rect(x, y, gap(n), gap(n))


def edge_at(pos, n, reach=18):
    """The edge a click or tap is meant for: the nearest one within `reach`
    pixels of its middle stretch, or None."""
    best, best_d = None, reach
    for e in range(2 * n * (n + 1)):
        (x1, y1), (x2, y2) = edge_ends(e, n)
        if x1 == x2:                                    # vertical
            along, across = pos[1] - min(y1, y2), abs(pos[0] - x1)
        else:
            along, across = pos[0] - min(x1, x2), abs(pos[1] - y1)
        if 6 <= along <= gap(n) - 6 and across < best_d:
            best, best_d = e, across
    return best


# ---------------------------------------------------------------- helpers

class Ink:
    """Strokes being drawn right now, each with its own start time and speed."""

    def __init__(self):
        self.queue = []

    def add(self, stroke, start, duration):
        self.queue.append((stroke, start, duration))

    def busy(self):
        return bool(self.queue)

    def update(self, layer, now):
        for item in list(self.queue):
            stroke, start, duration = item
            if now < start:
                continue
            if stroke.paint(layer, min(1.0, (now - start) / duration)):
                self.queue.remove(item)


class Button:
    def __init__(self, label, center, action, size=(360, 58), sub=None, seed=1, on=False):
        self.label, self.sub, self.action, self.on = label, sub, action, on
        self.rect = pg.Rect((0, 0), size)
        self.rect.center = center
        rng = random.Random(seed)
        self.outline = paper.drawn(paper.box(pg.Rect((12, 12), size), PEN, 3, rng),
                                   (size[0] + 24, size[1] + 24))
        self.glow = pg.Surface(size, pg.SRCALPHA)
        self.glow.fill((214, 120, 30, 22))

    def draw(self, surf, focused, arrow):
        if focused:
            surf.blit(self.glow, self.rect)
            surf.blit(arrow, (self.rect.left - 52, self.rect.centery - arrow.get_height() // 2))
        self.outline.set_alpha(255 if focused or self.on else 140)
        surf.blit(self.outline, self.rect.move(-12, -12))
        color = ACCENT if self.on else PEN if focused else paper.mix(PEN, PAPER, 0.3)
        label = paper.text(self.label, 30, color)
        if self.sub:
            surf.blit(label, label.get_rect(center=(self.rect.centerx, self.rect.centery - 13)))
            sub = paper.text(self.sub, 22, PENCIL)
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
        window.fill(paper.BACKDROP)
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
