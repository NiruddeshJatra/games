"""Ultimate tic-tac-toe: nine small boards in a big one. No pygame in here.

The board is 81 cells, a 9 x 9 grid left to right and top to bottom. Small board
b (0-8, in the same order) holds the 3 x 3 block of cells `cells(b)`. Where you
play inside a small board sends the other player to the matching small board.
Three in a row on a small board claims it; three claimed boards in a row wins.
Sent to a board that is already decided, you may play in any open one.
`won` holds each small board's state: "", "X", "O" or "draw" (full, no line).
"""
from .logic import LINES

WIN = 1_000_000
DEPTH = {"medium": 1, "hard": 3}


def cells(b):
    top, left = b // 3 * 27, b % 3 * 3
    return [top + r * 9 + left + c for r in range(3) for c in range(3)]


def sub(i):
    """The small board cell i is in."""
    return i // 27 * 3 + i % 9 // 3


def pos(i):
    """Where cell i sits inside its small board, 0-8."""
    return i // 9 % 3 * 3 + i % 3


def _line(marks):
    for line in LINES:
        a, b, c = (marks[k] for k in line)
        if a and a == b == c and a != "draw":
            return a, line
    return None


def legal(board, won, forced):
    boards = [forced] if forced is not None and not won[forced] else [b for b in range(9) if not won[b]]
    return [i for b in boards for i in cells(b) if not board[i]]


def play(board, won, i, mark):
    """Put mark on cell i, settle its small board, and return the board the next player is sent to."""
    board[i] = mark
    b = sub(i)
    small = [board[k] for k in cells(b)]
    line = _line(small)
    if line:
        won[b] = line[0]
    elif all(small):
        won[b] = "draw"
    return pos(i)


def result(won):
    """(winner, the three small boards) when someone has three in a row, ("draw", None) when
    every small board is decided without that, else None."""
    line = _line(won)
    if line:
        return line
    return ("draw", None) if all(won) else None


def _lines_score(marks, me, them):
    score = 0
    for line in LINES:
        got = [marks[k] for k in line]
        if them in got or "draw" in got:
            continue
        mine = got.count(me)
        score += 4 ** mine if mine else 0
    return score


def _score(board, won, me, them):
    """How good this position looks for me: big-board lines count far more than small ones."""
    score = 100 * (_lines_score(won, me, them) - _lines_score(won, them, me))
    for b in range(9):
        if not won[b]:
            small = [board[k] for k in cells(b)]
            weight = 3 if b == 4 else 2 if b % 2 == 0 else 1
            score += weight * (_lines_score(small, me, them) - _lines_score(small, them, me))
    return score


def _search(board, won, forced, turn, me, depth, alpha, beta):
    done = result(won)
    them = "O" if me == "X" else "X"
    if done:
        return 0 if done[0] == "draw" else (WIN + depth if done[0] == me else -WIN - depth)
    if depth == 0:
        return _score(board, won, me, them)
    moves = legal(board, won, forced)
    best = -WIN * 2 if turn == me else WIN * 2
    for i in moves:
        b = sub(i)
        before = won[b]
        nxt = play(board, won, i, turn)
        value = _search(board, won, nxt, "O" if turn == "X" else "X", me, depth - 1, alpha, beta)
        board[i], won[b] = "", before
        if turn == me:
            best, alpha = max(best, value), max(alpha, value)
        else:
            best, beta = min(best, value), min(beta, value)
        if alpha >= beta:
            break
    return best


def _claims(board, won, i, mark):
    """True if putting mark on i takes its small board."""
    small = [board[k] for k in cells(sub(i))]
    small[pos(i)] = mark
    return bool(_line(small))


def choose(board, won, forced, me, level, rng):
    """The computer's cell. Easy: grabs a small board half the time, otherwise anywhere.
    Medium looks one move ahead; hard three (two when it may play anywhere)."""
    moves = legal(board, won, forced)
    if level == "easy":
        grabs = [i for i in moves if _claims(board, won, i, me)]
        return rng.choice(grabs if grabs and rng.random() < 0.5 else moves)
    depth = DEPTH[level]
    if level == "hard" and len(moves) > 20:
        depth = 2
    them = "O" if me == "X" else "X"
    best, best_value = [], None
    for i in moves:
        b = sub(i)
        before = won[b]
        nxt = play(board, won, i, me)
        value = _search(board, won, nxt, them, me, depth - 1, -WIN * 2, WIN * 2)
        board[i], won[b] = "", before
        if best_value is None or value > best_value:
            best, best_value = [i], value
        elif value == best_value:
            best.append(i)
    return rng.choice(best)
