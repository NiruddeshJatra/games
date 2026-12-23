"""Pieces shared by the screens: the window, buttons, the dial and keypad geometry."""
import math
import sys

import pygame as pg

from . import look
from .look import ACCENT, H, INK as PEN, PAPER, PENCIL, W

WEB = sys.platform == "emscripten"
COLOR = {"red": look.RED, "blue": look.BLUE, "green": look.GREEN, "purple": look.PURPLE}
DIAL, RADIUS = (300, 340), 150            # the dial's middle and size

OK_KEYS = (pg.K_RETURN, pg.K_KP_ENTER, pg.K_SPACE)
KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "del", "0", "ok"]
KEY_SIZE = (112, 46)


def key_rect(k):
    """Where keypad key number k (0..11) sits under the dial."""
    r = pg.Rect((0, 0), KEY_SIZE)
    r.center = (180 + (k % 3) * 120, 566 + (k // 3) * 54)
    return r


def key_at(pos):
    for k, label in enumerate(KEYS):
        if key_rect(k).collidepoint(pos):
            return label
    return None


def number_at(pos):
    """The dial number a click on the brass ring points at, or None."""
    dx, dy = pos[0] - DIAL[0], pos[1] - DIAL[1]
    if not RADIUS - 46 <= math.hypot(dx, dy) <= RADIUS + 8:
        return None
    turn = (math.atan2(dy, dx) + math.pi / 2) % math.tau / math.tau
    return round(turn * 100) % 100 or 100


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
        pg.draw.rect(self.outline, look.STEEL, plate, border_radius=10)
        pg.draw.rect(self.outline, look.BRASS, plate, 2, border_radius=10)
        self.glow = pg.Surface(size, pg.SRCALPHA)
        pg.draw.rect(self.glow, (255, 206, 96, 40), self.glow.get_rect(), border_radius=10)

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
