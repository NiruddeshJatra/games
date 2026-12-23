"""Pieces shared by the screens: the window, buttons, the board and the touch pad."""
import math
import sys

import pygame as pg

from . import look
from .look import ACCENT, H, INK as PEN, PAPER, PENCIL, W

WEB = sys.platform == "emscripten"
BOARD = pg.Rect(60, 166, 30 * look.CELL, 30 * look.CELL)

OK_KEYS = (pg.K_RETURN, pg.K_KP_ENTER, pg.K_SPACE)
ARROWS = {pg.K_LEFT: [-1, 0], pg.K_RIGHT: [1, 0], pg.K_UP: [0, -1], pg.K_DOWN: [0, 1],
          pg.K_a: [-1, 0], pg.K_d: [1, 0], pg.K_w: [0, -1], pg.K_s: [0, 1]}
PAD = {"up": ((300, 684), [0, -1]), "left": ((176, 724), [-1, 0]),
       "right": ((424, 724), [1, 0]), "down": ((300, 764), [0, 1])}
PAD_SIZE = (116, 38)


def pad_rect(name):
    r = pg.Rect((0, 0), PAD_SIZE)
    r.center = PAD[name][0]
    return r


def pad_at(pos):
    """The direction of the on-screen pad button under a tap, or None."""
    for name, (_, d) in PAD.items():
        if pad_rect(name).inflate(8, 6).collidepoint(pos):
            return d
    return None


def swipe(start, end, reach=24):
    """The direction of a drag across the board, or None if it was a tap."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    if max(abs(dx), abs(dy)) < reach:
        return None
    if abs(dx) > abs(dy):
        return [1 if dx > 0 else -1, 0]
    return [0, 1 if dy > 0 else -1]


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
    def __init__(self, label, center, action, size=(360, 58), sub=None, seed=1, on=False):  # noqa: ARG002 (seed: same signature as the other games)
        self.label, self.sub, self.action, self.on = label, sub, action, on
        self.rect = pg.Rect((0, 0), size)
        self.rect.center = center
        self.outline = pg.Surface((size[0] + 24, size[1] + 24), pg.SRCALPHA)
        plate = pg.Rect((12, 12), size)
        pg.draw.rect(self.outline, look.INK, plate, 3)
        self.glow = pg.Surface(size, pg.SRCALPHA)
        self.glow.fill((*look.INK, 30))

    def draw(self, surf, focused, arrow):
        if focused:
            surf.blit(self.glow, self.rect)
            surf.blit(arrow, (self.rect.left - 52, self.rect.centery - arrow.get_height() // 2))
        self.outline.set_alpha(255 if focused or self.on else 140)
        surf.blit(self.outline, self.rect.move(-12, -12))
        color = ACCENT if self.on else PEN if focused else look.mix(PEN, PAPER, 0.3)
        label = look.text(self.label, 28, color)
        if self.sub:
            surf.blit(label, label.get_rect(center=(self.rect.centerx, self.rect.centery - 13)))
            sub = look.text(self.sub, 22, PENCIL)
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
        window.fill(look.BACKDROP)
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
