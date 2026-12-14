"""Everything that makes the game look like an old phone's green LCD.

Dark pixels on a pale green screen, a faint grid where the pixels sit, and
chunky pixel writing (small text drawn without smoothing, then doubled).
"""
import math
import random

import pygame as pg

W, H = 600, 800                       # the game is drawn at this size, then scaled
PAPER = (172, 198, 126)               # the LCD (named PAPER so shared code can mix with it)
INK = (34, 46, 26)                    # a lit pixel
PENCIL = (96, 116, 70)                # half-lit, for small print
ACCENT = (20, 26, 14)                 # what is chosen: the darkest
RED = (122, 34, 30)                   # only for warnings
GRID = (160, 186, 116)
BACKDROP = (18, 22, 28)               # the phone around the screen when the window is a different shape
CELL = 16                             # one board square


def mix(a, b, f):
    return tuple(round(x + (y - x) * f) for x, y in zip(a, b))


_fonts = {}


def font(kind, size):
    """pygame's own font at half size: it is drawn blocky, then doubled."""
    if (kind, size) not in _fonts:
        f = pg.font.Font(None, max(8, round(size * 0.58)))
        f.set_bold(kind == "title")
        _fonts[kind, size] = f
    return _fonts[kind, size]


_texts = {}


def text(words, size, color=INK, kind="hand"):
    """Pixel writing (cached, so it is cheap to call every frame)."""
    key = (words, size, color, kind)
    if key not in _texts:
        small = font(kind, size).render(words, False, color)
        surf = pg.transform.scale(small, (small.get_width() * 2, small.get_height() * 2))
        _texts[key] = surf.convert_alpha() if pg.display.get_surface() else surf
    return _texts[key]


def wrap(words, size, width, kind="hand"):
    lines, line = [], ""
    for word in words.split():
        trial = f"{line} {word}".strip()
        if line and font(kind, size).size(trial)[0] * 2 > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


def background(seed=3):
    """The LCD: pale green with a faint pixel grid and a soft shadow at the top."""
    rng = random.Random(seed)
    surf = pg.Surface((W, H))
    surf.fill(PAPER)
    for x in range(0, W, 4):
        pg.draw.line(surf, mix(PAPER, GRID, 0.5), (x, 0), (x, H))
    for y in range(0, H, 4):
        pg.draw.line(surf, mix(PAPER, GRID, 0.5), (0, y), (W, y))
    for y in range(24):
        pg.draw.line(surf, mix(PAPER, INK, 0.18 * (1 - y / 24)), (0, y), (W, y))
    for _ in range(400):
        surf.fill(mix(PAPER, GRID, rng.uniform(0.3, 0.9)), (rng.randrange(W), rng.randrange(H), 2, 2))
    return surf


def cell(surf, x, y, pattern, size=CELL, color=INK):
    """One square of a snake, in its player's pattern (the screen has only one colour)."""
    r = pg.Rect(x + 1, y + 1, size - 2, size - 2)
    if pattern == "solid":
        pg.draw.rect(surf, color, r)
    elif pattern == "hollow":
        pg.draw.rect(surf, color, r, max(2, size // 6))
    elif pattern == "striped":
        pg.draw.rect(surf, color, r, 2)
        for k in range(0, size, max(4, size // 4)):
            pg.draw.line(surf, color, (r.left, r.top + k), (r.left + k, r.top), 2)
            pg.draw.line(surf, color, (r.right - k, r.bottom), (r.right, r.bottom - k), 2)
    else:                                   # dotted
        pg.draw.rect(surf, color, r, 2)
        pg.draw.rect(surf, color, r.inflate(-size // 2, -size // 2))


def food(surf, x, y, t=0.0, size=CELL):
    """A blinking diamond."""
    c = (x + size // 2, y + size // 2)
    k = size // 2 - 2 - (1 if math.sin(t * 8) > 0 else 0)
    pg.draw.polygon(surf, INK, [(c[0], c[1] - k), (c[0] + k, c[1]), (c[0], c[1] + k), (c[0] - k, c[1])])


def icon(size=256):
    """The app icon: a snake on a green LCD."""
    big = pg.Surface((256, 256), pg.SRCALPHA)
    pg.draw.rect(big, BACKDROP, (6, 6, 244, 244), border_radius=40)
    pg.draw.rect(big, PAPER, (28, 28, 200, 200), border_radius=14)
    for k, (x, y) in enumerate([(3, 7), (4, 7), (5, 7), (6, 7), (6, 6), (6, 5), (6, 4), (7, 4), (8, 4)]):
        cell(big, 20 + x * 20, 20 + y * 20, "solid")
    food(big, 20 + 8 * 20, 20 + 7 * 20)
    return pg.transform.smoothscale(big, (size, size))
