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


def chains(lines, n, boxes=None):
    """Groups of two-sided boxes joined through open lines: drawing any line
    inside a group lets the next player take the whole group."""
    left = {b for b in range(n * n) if _open(boxes, b) and drawn(lines, b, n) == 2}
    groups = []
    while left:
        stack, group = [left.pop()], []
        while stack:
            b = stack.pop()
            group.append(b)
            for e in sides(b, n):
                if lines[e]:
                    continue
                for other in boxes_of(e, n):
                    if other in left:
                        left.remove(other)
                        stack.append(other)
        groups.append(sorted(group))
    return groups


def _finishing(lines, n, boxes=None):
    return [e for e in free(lines) if any(_open(boxes, b) and drawn(lines, b, n) == 3 for b in boxes_of(e, n))]


def _safe(lines, n, boxes=None):
    return [e for e in free(lines) if all(not _open(boxes, b) or drawn(lines, b, n) < 2 for b in boxes_of(e, n))]


def _cost(lines, edge, n, boxes=None):
    """Boxes this line would give a third side."""
    return sum(1 for b in boxes_of(edge, n) if _open(boxes, b) and drawn(lines, b, n) == 2)


def choose_edge(lines, boxes, n, level, rng=random):
    options = free(lines)
    take = _finishing(lines, n, boxes)
    if level == "easy":
        if take and rng.random() < 0.5:
            return rng.choice(take)
        return rng.choice(options)
    if take:
        return rng.choice(take)
    safe = _safe(lines, n, boxes)
    if safe:
        return rng.choice(safe)
    if level == "hard":
        groups = chains(lines, n, boxes)
        if groups:
            short = min(groups, key=len)
            inside = [e for e in options if set(boxes_of(e, n)) <= set(short)]
            if inside:
                return rng.choice(inside)
    least = min(_cost(lines, e, n, boxes) for e in options)
    return rng.choice([e for e in options if _cost(lines, e, n, boxes) == least])
