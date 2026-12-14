"""The rules of tic-tac-toe and the computer player.

No pygame in here, so this part can be tested on its own.
A board is n*n cells, left to right and top to bottom: "" (empty) or a mark.
Two players use 3x3, three use 4x4 and four use 5x5; three in a row always wins.
"""
from functools import lru_cache
import random

LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8),   # rows
         (0, 3, 6), (1, 4, 7), (2, 5, 8),   # columns
         (0, 4, 8), (2, 4, 6))              # diagonals

LEVELS = ("easy", "medium", "hard")
MARKS = ("X", "O", "T", "S")          # cross, circle, triangle, square, in turn order
SIZES = {2: 3, 3: 4, 4: 5}            # players -> board width


@lru_cache(maxsize=None)
def lines(n, k=3):
    """Every run of k cells in a row, column or diagonal of an n x n board."""
    if n == 3 and k == 3:
        return LINES
    found = []
    for r in range(n):
        for c in range(n):
            for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                end_r, end_c = r + (k - 1) * dr, c + (k - 1) * dc
                if 0 <= end_r < n and 0 <= end_c < n:
                    found.append(tuple((r + j * dr) * n + c + j * dc for j in range(k)))
    return tuple(found)


def other(mark):
    return "O" if mark == "X" else "X"


def free(board):
    return [i for i, cell in enumerate(board) if not cell]


def winner(board, n=3):
    """(mark, line) when someone has three in a row, otherwise None."""
    for line in lines(n):
        a, b, c = line
        if board[a] and board[a] == board[b] == board[c]:
            return board[a], line
    return None


def completing(board, mark, n=3):
    """Empty cells that would give `mark` three in a row right now."""
    found = []
    for line in lines(n):
        cells = [board[i] for i in line]
        if cells.count(mark) == 2 and cells.count("") == 1:
            found.append(line[cells.index("")])
    return found


@lru_cache(maxsize=None)
def _value(board, turn, me):
    """How good this position is for `me` with perfect play from both sides.
    Quick wins score higher than slow ones, and late losses beat early ones."""
    won = winner(board)
    if won:
        filled = sum(1 for cell in board if cell)
        return 10 - filled if won[0] == me else filled - 10
    moves = free(board)
    if not moves:
        return 0
    values = [_value(board[:i] + (turn,) + board[i + 1:], other(turn), me) for i in moves]
    return max(values) if turn == me else min(values)


def best_moves(board, me):
    """Every move that perfect play would choose (there are often several)."""
    board = tuple(board)
    scored = [(_value(board[:i] + (me,) + board[i + 1:], other(me), me), i) for i in free(board)]
    top = max(score for score, _ in scored)
    return [i for score, i in scored if score == top]


def choose_move(board, me, level, rng=random, players=2):
    """The computer's move for `me` at the given level."""
    if players > 2:
        return _choose_multi(board, me, level, rng, players)
    moves = free(board)
    if level == "hard":                     # perfect play: never loses
        return rng.choice(best_moves(board, me))
    wins = completing(board, me)
    if level == "medium":                   # always takes a win and blocks yours,
        if wins:                            # but can still walk into a fork
            return rng.choice(wins)
        blocks = completing(board, other(me))
        if blocks:
            return rng.choice(blocks)
        if rng.random() < 0.5:
            return rng.choice(best_moves(board, me))
        return rng.choice(moves)
    if wins and rng.random() < 0.5:         # easy: mostly random
        return rng.choice(wins)
    return rng.choice(moves)


def _choose_multi(board, me, level, rng, players):
    """With 3 or 4 players: win if you can, block if you must, else build."""
    n = SIZES[players]
    marks = MARKS[:players]
    moves = free(board)
    wins = completing(board, me, n)
    if level == "easy":
        if wins and rng.random() < 0.5:
            return rng.choice(wins)
        return rng.choice(moves)
    if wins:
        return rng.choice(wins)
    k = marks.index(me)
    others = [marks[(k + step) % players] for step in range(1, players)]   # next player first
    if level == "hard":
        for mark in others:
            blocks = completing(board, mark, n)
            if blocks:
                return rng.choice(blocks)
        def room(i):     # lines through i that no opponent has marked yet
            return sum(1 for line in lines(n) if i in line and all(board[j] in ("", me) for j in line))
        top = max(room(i) for i in moves)
        return rng.choice([i for i in moves if room(i) == top])
    blocks = [i for mark in others for i in completing(board, mark, n)]
    return rng.choice(blocks or moves)
