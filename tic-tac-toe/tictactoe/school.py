"""Chalk School: ten teachers, each adding one twist to the rules, and how they play.

No pygame in here, so the rules and the teachers can be tested on their own.
A level's rules: an n x n board, k in a row to win, squares chalked out of play
("blocked"), misere (making the line loses), gravity (marks fall down their
column) and a clock (seconds per move; 0 means none).
"""
from functools import lru_cache
import random

from . import logic

BLOCK = "#"                     # a square chalked out of play
WIN = 100_000                   # a won position, far beyond anything the board scores


def _rules(n, k, blocked=(), misere=False, gravity=False, clock=0):
    return {"n": n, "k": k, "blocked": tuple(blocked), "misere": misere, "gravity": gravity, "clock": clock}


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


def result(board, rules):
    """(winner, line), ("draw", None) or None while the game goes on. In misere the
    line belongs to the loser, so the other player wins."""
    for line in lines(rules):
        mark = board[line[0]]
        if mark and all(board[i] == mark for i in line):
            return (logic.other(mark) if rules["misere"] else mark), line
    if not legal(board, rules):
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


def _search(board, rules, turn, me, depth, alpha, beta):
    done = result(board, rules)
    if done:
        if done[0] == "draw":
            return 0
        return WIN + depth if done[0] == me else -WIN - depth       # sooner wins, later losses
    if depth == 0:
        return _score(board, rules, me)
    best = -WIN * 2 if turn == me else WIN * 2
    for i in legal(board, rules):
        board[i] = turn
        value = _search(board, rules, logic.other(turn), me, depth - 1, alpha, beta)
        board[i] = ""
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
    if rules["n"] == 3:
        return 9
    return 4 if rules["gravity"] else 3


def teacher_move(board, rules, me, teacher, rng=random, slip=None):
    """The teacher's move for `me`. Easy plays mostly at random; medium never misses a
    win or a block, but `slip` of the time (35% unless the level says) plays any move that
    doesn't lose at once; hard looks further ahead and never slips."""
    board = list(board)
    moves = legal(board, rules)
    wins = []
    for i in moves:
        board[i] = me
        if (result(board, rules) or ("",))[0] == me:
            wins.append(i)
        board[i] = ""
    if teacher == "easy":
        return rng.choice(wins) if wins and rng.random() < 0.6 else rng.choice(moves)
    if wins:
        return rng.choice(wins)
    depth, scored = _depth(rules, teacher), []
    for i in moves:
        board[i] = me
        scored.append((_search(board, rules, logic.other(me), me, depth - 1, -WIN * 2, WIN * 2), i))
        board[i] = ""
    top = max(value for value, _ in scored)
    if teacher == "medium" and rng.random() < (0.35 if slip is None else slip):
        safe = [i for value, i in scored if value > -WIN]           # anything that doesn't lose at once
        return rng.choice(safe or moves)
    return rng.choice([i for value, i in scored if value == top])
