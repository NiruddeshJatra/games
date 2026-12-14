"""Notebook: ten pages against the computer, each with something new on the page.

No pygame in here. A level is an n x n page that can have boxes cut out ("holes"),
gold boxes worth two, lines already inked in, and a move clock ("blitz", seconds;
0 for none). One round clears a level: take more points than the computer.
"""
import math

from . import logic

STAR_SHARES = (0.6, 0.75)        # share of the page's points for 2 and 3 stars


def _level(name, about, teacher, n, holes=(), gold=(), inked=(), clock=0):
    return {"name": name, "about": about, "teacher": teacher, "n": n, "holes": tuple(holes),
            "gold": tuple(gold), "inked": tuple(inked), "clock": clock}


LEVELS = [
    _level("first page", "close a box, move again", "easy", 3),
    _level("a bigger page", "4x4 boxes", "easy", 4),
    _level("gold boxes", "gold boxes are worth 2", "medium", 4, gold=(5, 10)),
    _level("the L", "a page cut into an L", "medium", 5, holes=(3, 4, 8, 9)),
    _level("inked lines", "some lines are already drawn", "medium", 4, inked=(1, 6, 26, 33)),
    _level("a hole", "the middle box is cut out", "medium", 5, holes=(12,)),
    _level("blitz", "5 seconds a move", "medium", 4, clock=5),
    _level("the frame", "only a ring of boxes", "medium", 5, holes=(6, 7, 8, 11, 12, 13, 16, 17, 18)),
    _level("gold and ink", "gold boxes and inked lines", "hard", 5, gold=(6, 18), inked=(2, 22, 41, 52)),
    _level("last page", "holes, gold, 5 seconds a move", "hard", 6, holes=(0, 5, 30, 35, 14, 21),
           gold=(15, 20), clock=5),
]


def setup(level):
    """Fresh `lines` and `boxes` for a level."""
    n = level["n"]
    boxes = [""] * (n * n)
    for b in level["holes"]:
        boxes[b] = logic.BLOCK
    lines = [""] * logic.edge_count(n)
    for e in range(len(lines)):
        if all(boxes[b] == logic.BLOCK for b in logic.boxes_of(e, n)):
            lines[e] = logic.BLOCK
    for e in level["inked"]:
        lines[e] = logic.INKED
    return lines, boxes


def value(level, box):
    return 2 if box in level["gold"] else 1


def points(boxes, mark, level):
    return sum(value(level, b) for b, owner in enumerate(boxes) if owner == mark)


def total(level):
    return sum(value(level, b) for b in range(level["n"] ** 2) if b not in level["holes"])


def targets(level):
    """Points needed for 2 and 3 stars."""
    whole = total(level)
    return tuple(math.ceil(round(share * whole, 6)) for share in STAR_SHARES)


def stars(mine, theirs, level):
    """0 when the level isn't cleared (not more points than the computer)."""
    if mine <= theirs:
        return 0
    two, three = targets(level)
    return 3 if mine >= three else 2 if mine >= two else 1
