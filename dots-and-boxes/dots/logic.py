"""The rules of Dots & Boxes and the computer player.

No pygame in here, so this part can be tested on its own.

A board is n x n boxes (n = players + 2). Edges are numbered like the server:
  horizontal edge (row r 0..n, col c 0..n-1)  = r*n + c
  vertical edge   (row r 0..n-1, col c 0..n)  = n*(n+1) + r*(n+1) + c
  box (r, c)                                  = r*n + c
`lines` and `boxes` are lists holding "" or the mark (ink) that drew/took them.
A notebook level can cut boxes out (BLOCK in `boxes`, and in every line that only
borders cut-out boxes) and start with lines already inked (INKED).
"""
import random

LEVELS = ("easy", "medium", "hard")
INKS = ("blue", "red", "green", "purple")      # in turn order
SIZES = {2: 4, 3: 5, 4: 6}                     # players -> boxes a side
BLOCK = "#"                                    # a box (or a line) cut out of the page
INKED = "~"                                    # a line drawn before the game, by nobody


def edge_count(n):
    return 2 * n * (n + 1)


def is_horizontal(edge, n):
    return edge < n * (n + 1)


def sides(box, n):
    """The four edges around a box: top, bottom, left, right."""
    r, c = divmod(box, n)
    v = n * (n + 1) + r * (n + 1) + c
    return [r * n + c, (r + 1) * n + c, v, v + 1]


def boxes_of(edge, n):
    """The one or two boxes an edge belongs to."""
    if is_horizontal(edge, n):
        r, c = divmod(edge, n)
        return [b for b, ok in (((r - 1) * n + c, r > 0), (r * n + c, r < n)) if ok]
    r, c = divmod(edge - n * (n + 1), n + 1)
    return [b for b, ok in ((r * n + c - 1, c > 0), (r * n + c, c < n)) if ok]


def free(lines):
    return [e for e, owner in enumerate(lines) if not owner]


def drawn(lines, box, n):
    return sum(1 for e in sides(box, n) if lines[e])


def apply(lines, boxes, edge, mark, n):
    """Draws `edge` for `mark`; returns how many boxes it finished (0, 1 or 2)."""
    lines[edge] = mark
    got = 0
    for b in boxes_of(edge, n):
        if not boxes[b] and drawn(lines, b, n) == 4:
            boxes[b] = mark
            got += 1
    return got


def _open(boxes, b):
    return boxes is None or not boxes[b]


def _finishing(lines, n, boxes=None):
    return [e for e in free(lines) if any(_open(boxes, b) and drawn(lines, b, n) == 3 for b in boxes_of(e, n))]


def _safe(lines, n, boxes=None):
    return [e for e in free(lines) if all(not _open(boxes, b) or drawn(lines, b, n) < 2 for b in boxes_of(e, n))]


def _cost(lines, edge, n, boxes=None):
    """Boxes this line would give a third side."""
    return sum(1 for b in boxes_of(edge, n) if _open(boxes, b) and drawn(lines, b, n) == 2)


def _capture_all(lines, boxes, n):
    """Takes every box that can be taken in a row; returns the new page and how many."""
    lines, boxes, got = list(lines), list(boxes), 0
    while True:
        take = _finishing(lines, n, boxes)
        if not take:
            return lines, boxes, got
        got += apply(lines, boxes, take[0], "?", n)


def handout(lines, boxes, n, edge):
    """How many boxes the next player can take in a row after `edge` is drawn."""
    lines, boxes = list(lines), list(boxes)
    apply(lines, boxes, edge, "?", n)
    return _capture_all(lines, boxes, n)[2]


def _double_deal(lines, boxes, n):
    """With the last two boxes of a chain to take and a long chain still to come,
    the line that leaves both to the other player (who must then open the long one)."""
    after_lines, after_boxes, got = _capture_all(lines, boxes, n)
    left = free(after_lines)
    if got != 2 or not left or _safe(after_lines, n, after_boxes):
        return None
    if min(handout(after_lines, after_boxes, n, e) for e in left) < 3:
        return None
    for a in range(n * n):
        if not _open(boxes, a) or drawn(lines, a, n) != 3:
            continue
        gap = next(e for e in sides(a, n) if not lines[e])
        for b in boxes_of(gap, n):
            if b == a or not _open(boxes, b) or drawn(lines, b, n) != 2:
                continue
            far = [e for e in sides(b, n) if not lines[e] and e != gap]
            if len(far) == 1 and not any(_open(boxes, d) and d != b and drawn(lines, d, n) == 3
                                         for d in boxes_of(far[0], n)):
                return far[0]
    return None


def auto_edge(lines, boxes, n, rng=random):
    """The line drawn for a player whose time ran out: a box if there is one, else a
    safe line, else the line that gives away fewest."""
    take = _finishing(lines, n, boxes)
    if take:
        return rng.choice(take)
    safe = _safe(lines, n, boxes)
    if safe:
        return rng.choice(safe)
    options = free(lines)
    least = min(handout(lines, boxes, n, e) for e in options)
    return rng.choice([e for e in options if handout(lines, boxes, n, e) == least])


def choose_edge(lines, boxes, n, level, rng=random, misere=False):
    options = free(lines)
    take = _finishing(lines, n, boxes)
    if misere and level != "easy":                 # fewest points wins: leave boxes for the others
        others = [e for e in options if e not in take]
        if others:
            most = max(_cost(lines, e, n, boxes) for e in others)
            return rng.choice([e for e in others if _cost(lines, e, n, boxes) == most])
        return rng.choice(take)
    if level == "easy":
        if take and rng.random() < 0.5:
            return rng.choice(take)
        return rng.choice(options)
    if take:
        if level == "hard":
            keep = _double_deal(lines, boxes, n)
            if keep is not None:
                return keep
        return rng.choice(take)
    safe = _safe(lines, n, boxes)
    if safe:
        return rng.choice(safe)
    if level == "hard":
        least = min(handout(lines, boxes, n, e) for e in options)
        return rng.choice([e for e in options if handout(lines, boxes, n, e) == least])
    least = min(_cost(lines, e, n, boxes) for e in options)
    return rng.choice([e for e in options if _cost(lines, e, n, boxes) == least])
