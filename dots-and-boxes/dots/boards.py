"""The boards and modes of Dots & Boxes, their points and the endgame checks. No pygame.

Online the server (backend/0009) makes the boards and judges the rules; keep the
rules here and there in step. The boards themselves only need the same shape.
"""
import random
from datetime import date, datetime, timezone

from . import logic
from .logic import BLOCK, INKED

ORDER = ("mixed", "classic", "gold", "shapes", "inked", "misere", "blitz", "blueprints", "blots", "tools", "teams")
NAMES = {"mixed": "mixed", "classic": "classic", "gold": "gold boxes", "shapes": "shaped pages",
         "inked": "pre-drawn", "misere": "misère", "blitz": "blitz", "blueprints": "blueprints",
         "blots": "ink blots", "tools": "ink tools", "teams": "teams"}
HOW_TO = {
    "mixed": ("mixed", "Every round is a different board.", "Most round wins takes the match."),
    "classic": ("classic", "Close a box and it is yours: you go again.", "Most points wins."),
    "gold": ("gold boxes", "A box with a gold star is worth 2 points.", "The rest are worth 1."),
    "shapes": ("shaped pages", "Some squares are cut out of the page.", "The chains run round the holes."),
    "inked": ("pre-drawn", "A few lines are inked before the game,", "always in mirror pairs."),
    "misere": ("misère", "Fewest points wins.", "Make the others take the boxes."),
    "blitz": ("blitz", "5 seconds a move.", "Run out and a line is drawn for you."),
    "blueprints": ("blueprints", "You hold 2 secret shapes. Own every box of one,",
                   "anywhere and any way round: +3."),
    "blots": ("ink blots", "First everyone secretly blots a box. Close a",
              "blotted box: no point, and your turn ends."),
    "tools": ("ink tools", "Once a game: the eraser rubs out a line of an open",
              "box; the highlighter makes an open box worth 2."),
    "teams": ("teams", "Two against two: partners sit opposite", "and share their points. Not rated."),
}
WEEKLY = ("gold", "shapes", "inked", "misere", "blitz", "blueprints", "blots")   # quick match's board of the week
CLOCK, BLITZ, BLOT_CLOCK = 15, 5, 12      # seconds a move, a blitz move, picking a blot
GRACE = 2                                 # the server waits this much longer, for slow phones
MISSES = 3                                # missed turns in a row before you are out (online)
BLOT = "x"                                # a blotted box: closed, but nobody's
GOLD = {2: 4, 3: 4, 4: 6}                 # players -> gold boxes
SHAPE_NAMES = ("L", "frame", "cross", "hole")

_BASE = {"I": ((0, 0), (1, 0), (2, 0), (3, 0)), "O": ((0, 0), (0, 1), (1, 0), (1, 1)),
         "T": ((0, 0), (0, 1), (0, 2), (1, 1)), "S": ((0, 1), (0, 2), (1, 0), (1, 1)),
         "L": ((0, 0), (1, 0), (2, 0), (2, 1))}


def _turns(cells):
    """Every distinct rotation and mirror image of a shape, each moved to the corner."""
    out = []
    for flip in (False, True):
        pts = [(r, -c) if flip else (r, c) for r, c in cells]
        for _ in range(4):
            pts = [(c, -r) for r, c in pts]
            r0, c0 = min(r for r, _ in pts), min(c for _, c in pts)
            shape = sorted((r - r0, c - c0) for r, c in pts)
            if shape not in out:
                out.append(shape)
    return out


SHAPES = {name: _turns(cells) for name, cells in _BASE.items()}


def week_mode(day=None):
    day = day or datetime.now(timezone.utc).date()
    return WEEKLY[(day - date(1970, 1, 5)).days // 7 % 7]


def available(players, where, day=None):
    """The modes on offer: in quick match, against the computer, or at an invite table."""
    if where == "quick":
        return ("classic", week_mode(day))
    skip = {"teams"} if where == "cpu" or players != 4 else set()
    if where == "cpu":
        skip.add("mixed")
    return tuple(m for m in ORDER if m not in skip)


def mirror_edge(edge, n):
    if logic.is_horizontal(edge, n):
        r, c = divmod(edge, n)
        return (n - r) * n + (n - 1 - c)
    r, c = divmod(edge - n * (n + 1), n + 1)
    return n * (n + 1) + (n - 1 - r) * (n + 1) + (n - c)


def _cuts(shape, n, rng):
    """The boxes a shaped page cuts out."""
    def block(r0, c0, k):
        return {(r0 + r) * n + c0 + c for r in range(k) for c in range(k)}
    if shape == "L":
        k = n // 2
        return block(rng.choice((0, n - k)), rng.choice((0, n - k)), k)
    if shape == "frame":
        w = 1 if n == 5 else 2
        return block(w, w, n - 2 * w)
    if shape == "cross":
        k = n // 3
        return block(0, 0, k) | block(0, n - k, k) | block(n - k, 0, k) | block(n - k, n - k, k)
    return block(n // 2, n // 2, 1) if n % 2 else block(n // 2 - 1, n // 2 - 1, 2)


def make_board(mode, players, rng=random):
    """A fresh page for one round of a mode."""
    n = logic.SIZES[players] + (1 if mode == "shapes" else 0)
    lines, boxes, gold, shape = [""] * logic.edge_count(n), [""] * (n * n), set(), None
    if mode == "shapes":
        shape = rng.choice(SHAPE_NAMES)
        for b in _cuts(shape, n, rng):
            boxes[b] = BLOCK
        for e in range(len(lines)):
            if all(boxes[b] == BLOCK for b in logic.boxes_of(e, n)):
                lines[e] = BLOCK
    elif mode == "gold":
        pool = [b for b in range(n * n) if b < n * n - 1 - b]
        for b in rng.sample(pool, GOLD[players] // 2):
            gold |= {b, n * n - 1 - b}
    elif mode == "inked":
        want, tries = n // 2 + 1, 0
        while sum(x == INKED for x in lines) < 2 * want and tries < 1000:
            tries += 1
            e = rng.randrange(len(lines))
            m = mirror_edge(e, n)
            touched = logic.boxes_of(e, n) + logic.boxes_of(m, n)
            if e == m or lines[e] or lines[m] or len(set(touched)) < len(touched):
                continue
            if any(lines[s] == INKED for b in touched for s in logic.sides(b, n)):
                continue
            lines[e] = lines[m] = INKED
    return {"n": n, "lines": lines, "boxes": boxes, "gold": gold, "shape": shape,
            "clock": BLITZ if mode == "blitz" else CLOCK, "misere": mode == "misere"}


def value(box, gold, hl):
    return 2 if box in gold or box in hl else 1


def points(boxes, mark, gold, hl, done_cards):
    return sum(value(b, gold, hl) for b, owner in enumerate(boxes) if owner == mark) + 3 * len(done_cards)


def _open(boxes, b):
    return not boxes[b]


def safe_count(lines, boxes, n):
    """Lines that give no box a third side."""
    return sum(1 for e in logic.free(lines)
               if all(not _open(boxes, b) or logic.drawn(lines, b, n) < 2 for b in logic.boxes_of(e, n)))


def double_cross(lines, boxes, n):
    """True when one open line would take two boxes at once."""
    for e in logic.free(lines):
        pair = logic.boxes_of(e, n)
        if len(pair) == 2 and all(_open(boxes, b) and logic.drawn(lines, b, n) == 3 for b in pair):
            return True
    return False


def remaining(boxes, gold, hl, tools_left, cards_left):
    """Every point still to be had: open boxes, unused highlighters, unfinished blueprints."""
    return sum(value(b, gold, hl) for b in range(len(boxes)) if _open(boxes, b)) + tools_left + 3 * cards_left


def settled(scores, remaining_points, misere):
    """True when the result can no longer change."""
    if len(scores) < 2:
        return False
    vals = sorted(scores.values())
    if misere:
        return vals[0] + remaining_points < vals[1]
    return vals[-1] > vals[-2] + remaining_points


def fits(boxes, n, mark, shape):
    """True when `mark` owns every box of the shape somewhere on the page."""
    for cells in SHAPES[shape]:
        h, w = max(r for r, _ in cells) + 1, max(c for _, c in cells) + 1
        for r0 in range(n - h + 1):
            for c0 in range(n - w + 1):
                if all(boxes[(r0 + r) * n + c0 + c] == mark for r, c in cells):
                    return True
    return False


def deal(rng, players):
    """Two different blueprint cards for each player."""
    return [rng.sample(sorted(SHAPES), 2) for _ in range(players)]
