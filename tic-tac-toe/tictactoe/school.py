"""Chalk School: twelve teachers, each adding one twist to the rules, and how they play.

No pygame in here, so the rules and the teachers can be tested on their own.
A level's rules: an n x n board, k in a row to win, squares chalked out of play
("blocked"), misere (making the line loses), gravity (marks fall down their
column), vanish (each player keeps that many marks: a new one wipes their oldest;
`cap` moves without a line make the round a draw) and a clock (seconds per move;
0 means the usual clock, see modes.clock).
"""
from functools import lru_cache
import random

from . import logic

BLOCK = "#"                     # a square chalked out of play
WIN = 100_000                   # a won position, far beyond anything the board scores


def _rules(n, k, blocked=(), misere=False, gravity=False, clock=0, vanish=0, cap=0):
    rules = {"n": n, "k": k, "blocked": tuple(blocked), "misere": misere, "gravity": gravity, "clock": clock}
    if vanish:
        rules.update(vanish=vanish, cap=cap)
    return rules


LEVELS = [
    {"name": "first lesson", "teacher": "easy", "about": "three in a row",
     "rules": _rules(3, 3)},
    {"name": "pop quiz", "teacher": "medium", "slip": 0.6, "about": "three in a row, and she blocks",
     "rules": _rules(3, 3)},
    {"name": "the big board", "teacher": "medium", "about": "four in a row on 5x5",
     "rules": _rules(5, 4)},
    {"name": "a hole", "teacher": "medium", "about": "the middle square is out of play",
     "rules": _rules(5, 4, blocked=(12,))},
    {"name": "upside down", "teacher": "medium", "about": "make three in a row and you lose",
     "rules": _rules(3, 3, misere=True)},
    {"name": "gravity", "teacher": "medium", "about": "marks fall to the bottom",
     "rules": _rules(5, 4, gravity=True)},
    {"name": "the clock", "teacher": "medium", "about": "4 seconds a move",
     "rules": _rules(5, 4, clock=4)},
    {"name": "gravity with holes", "teacher": "medium", "about": "marks fall and land on holes",
     "rules": _rules(5, 4, blocked=(21, 23), gravity=True)},
    {"name": "upside down, bigger", "teacher": "medium", "about": "4x4: make three and you lose",
     "rules": _rules(4, 3, misere=True)},
    {"name": "final exam", "teacher": "hard", "about": "holes, four in a row, 3 seconds a move",
     "rules": _rules(5, 4, blocked=(0, 4, 12, 20, 24), clock=3)},
    {"name": "fading chalk", "teacher": "medium", "about": "you keep 3 marks: a 4th wipes your oldest",
     "rules": _rules(3, 3, vanish=3, cap=20)},
    {"name": "fading, bigger", "teacher": "hard", "about": "4x4, 3 marks each, three in a row",
     "rules": _rules(4, 3, vanish=3, cap=20)},
]


def empty(rules):
    board = [""] * rules["n"] ** 2
    for i in rules["blocked"]:
        board[i] = BLOCK
    return board


@lru_cache(maxsize=None)
def _lines(n, k, blocked):
    return tuple(line for line in logic.lines(n, k) if not set(line) & set(blocked))


def lines(rules):
    return _lines(rules["n"], rules["k"], rules["blocked"])


def drop(board, rules, i):
    """Where a tap on square i puts the mark, or None. With gravity it falls down
    the column until it lands on something."""
    if not rules["gravity"]:
        return None if board[i] else i
    n, col = rules["n"], i % rules["n"]
    if board[col]:
        return None
    row = 0
    while row + 1 < n and not board[(row + 1) * n + col]:
        row += 1
    return row * n + col


def legal(board, rules):
    if rules["gravity"]:
        return [j for j in (drop(board, rules, col) for col in range(rules["n"])) if j is not None]
    return [i for i, cell in enumerate(board) if not cell]


def place(board, rules, order, i, mark):
    """Put mark on square i. With vanish, `order` (mark -> its squares, oldest first)
    keeps count and a mark past the limit wipes the oldest. Returns the wiped square."""
    board[i] = mark
    if not rules.get("vanish"):
        return None
    mine = order.setdefault(mark, [])
    mine.append(i)
    if len(mine) > rules["vanish"]:
        gone = mine.pop(0)
        board[gone] = ""
        return gone
    return None


def unplace(board, order, i, mark, gone):
    """Undo place()."""
    board[i] = ""
    if mark in order and order[mark] and order[mark][-1] == i:
        order[mark].pop()
        if gone is not None:
            board[gone] = mark
            order[mark].insert(0, gone)


def oldest(order, rules, mark):
    """With vanish: the square mark's next move will wipe, or None."""
    mine = order.get(mark) or []
    return mine[0] if rules.get("vanish") and len(mine) == rules["vanish"] else None


def result(board, rules, moves=0):
    """(winner, line), ("draw", None) or None while the game goes on. In misere the
    line belongs to the loser, so the other player wins."""
    for line in lines(rules):
        mark = board[line[0]]
        if mark and all(board[i] == mark for i in line):
            return (logic.other(mark) if rules["misere"] else mark), line
    if not legal(board, rules) or (rules.get("cap") and moves >= rules["cap"]):
        return "draw", None
    return None


def stars(wins, losses, draws):
    """A cleared level: 1 star, 2 if no round was lost, 3 if every round was won."""
    if losses:
        return 1
    return 2 if draws else 3


def _score(board, rules, me):
    """Open lines: the more of your marks in a line nobody else has touched, the better."""
    opp, total = logic.other(me), 0
    for line in lines(rules):
        cells = [board[i] for i in line]
        mine, theirs = cells.count(me), cells.count(opp)
        if mine and not theirs:
            total += 4 ** mine
        elif theirs and not mine:
            total -= 4 ** theirs
    return -total if rules["misere"] else total


def _search(board, rules, turn, me, depth, alpha, beta, order=None, moves=0):
    done = result(board, rules, moves)
    if done:
        if done[0] == "draw":
            return 0
        return WIN + depth if done[0] == me else -WIN - depth       # sooner wins, later losses
    if depth == 0:
        return _score(board, rules, me)
    best = -WIN * 2 if turn == me else WIN * 2
    for i in legal(board, rules):
        gone = place(board, rules, order, i, turn)
        value = _search(board, rules, logic.other(turn), me, depth - 1, alpha, beta, order, moves + 1)
        unplace(board, order, i, turn, gone)
        if turn == me:
            best, alpha = max(best, value), max(alpha, value)
        else:
            best, beta = min(best, value), min(beta, value)
        if alpha >= beta:
            break
    return best


def _depth(rules, teacher):
    if teacher == "medium":
        return 2
    if rules.get("vanish"):
        return 4 if rules["n"] == 3 else 3
    if rules["n"] == 3:
        return 9
    return 4 if rules["gravity"] else 3


def teacher_move(board, rules, me, teacher, rng=random, slip=None, order=None, moves=0):
    """The teacher's move for `me`. Easy plays mostly at random; medium never misses a
    win or a block, but `slip` of the time (35% unless the level says) plays any move that
    doesn't lose at once; hard looks further ahead and never slips."""
    board = list(board)
    order = {k: list(v) for k, v in (order or {}).items()}
    played, moves = moves, legal(board, rules)
    wins = []
    for i in moves:
        gone = place(board, rules, order, i, me)
        if (result(board, rules) or ("",))[0] == me:
            wins.append(i)
        unplace(board, order, i, me, gone)
    if teacher == "easy":
        return rng.choice(wins) if wins and rng.random() < 0.6 else rng.choice(moves)
    if wins:
        return rng.choice(wins)
    depth, scored = _depth(rules, teacher), []
    for i in moves:
        gone = place(board, rules, order, i, me)
        scored.append((_search(board, rules, logic.other(me), me, depth - 1, -WIN * 2, WIN * 2,
                               order, played + 1), i))
        unplace(board, order, i, me, gone)
    top = max(value for value, _ in scored)
    if teacher == "medium" and rng.random() < (0.35 if slip is None else slip):
        safe = [i for value, i in scored if value > -WIN]           # anything that doesn't lose at once
        return rng.choice(safe or moves)
    return rng.choice([i for value, i in scored if value == top])
