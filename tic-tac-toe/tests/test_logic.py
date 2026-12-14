import random

import pytest

from tictactoe.logic import LINES, choose_move, completing, free, other, winner


def board_from(text):
    """'XO.|...|..X' style picture -> board list."""
    return ["" if c == "." else c for c in text.replace("|", "")]


@pytest.mark.parametrize("line", LINES)
def test_every_line_wins(line):
    board = [""] * 9
    for i in line:
        board[i] = "O"
    assert winner(board) == ("O", line)


def test_no_winner_on_a_full_drawn_board():
    assert winner(board_from("XOX|XOO|OXX")) is None


def test_completing_finds_the_gap():
    assert completing(board_from("XX.|...|..."), "X") == [2]
    assert completing(board_from("XX.|...|..."), "O") == []


def _hard_never_loses(board, turn, cpu):
    """Try every possible reply by the other player; the computer must never lose."""
    won = winner(board)
    if won:
        assert won[0] == cpu, f"computer lost: {board}"
        return
    if not free(board):
        return
    if turn == cpu:
        moves = [choose_move(board, cpu, "hard", random.Random(seed)) for seed in range(3)]
    else:
        moves = free(board)
    for i in set(moves):
        board[i] = turn
        _hard_never_loses(board, other(turn), cpu)
        board[i] = ""


@pytest.mark.parametrize("starter", ["X", "O"])
def test_hard_never_loses(starter):
    _hard_never_loses([""] * 9, starter, "O")


def test_hard_takes_the_quickest_win():
    # O can win at 2 right away; it must not dawdle.
    board = board_from("OO.|XX.|X..")
    assert choose_move(board, "O", "hard", random.Random(1)) == 2


def test_medium_takes_a_win_before_blocking():
    board = board_from("OO.|XX.|...")
    for seed in range(20):
        assert choose_move(board, "O", "medium", random.Random(seed)) == 2


def test_medium_blocks():
    board = board_from("XX.|.O.|...")
    for seed in range(20):
        assert choose_move(board, "O", "medium", random.Random(seed)) == 2


@pytest.mark.parametrize("level", ["easy", "medium", "hard"])
def test_moves_are_always_legal(level):
    rng = random.Random(4)
    for _ in range(200):
        board, turn = [""] * 9, rng.choice("XO")
        while not winner(board) and free(board):
            i = choose_move(board, turn, level, rng)
            assert board[i] == ""
            board[i] = turn
            turn = other(turn)


# ---------------------------------------------------------------- 3 and 4 players

from tictactoe.logic import MARKS, SIZES, lines  # noqa: E402


def test_line_counts():
    assert lines(3) == LINES
    assert (len(lines(3)), len(lines(4)), len(lines(5))) == (8, 24, 48)
    assert SIZES == {2: 3, 3: 4, 4: 5} and MARKS == ("X", "O", "T", "S")


def test_winner_on_4x4():
    board = [""] * 16
    for i in (5, 10, 15):
        board[i] = "T"
    assert winner(board, 4) == ("T", (5, 10, 15))
    assert winner([""] * 16, 4) is None


def test_completing_on_5x5():
    board = [""] * 25
    board[12] = board[13] = "S"
    assert sorted(completing(board, "S", 5)) == [11, 14]


@pytest.mark.parametrize("level", ["medium", "hard"])
def test_multi_takes_win(level):
    board = [""] * 25
    board[0] = board[1] = "S"
    board[24] = "X"
    for seed in range(100):
        assert choose_move(board, "S", level, random.Random(seed), players=4) == 2


def test_multi_blocks_next_player():
    board = [""] * 16
    board[0] = board[1] = "O"
    board[15] = "X"
    for seed in range(50):
        assert choose_move(board, "X", "hard", random.Random(seed), players=3) == 2


@pytest.mark.parametrize("players", [3, 4])
@pytest.mark.parametrize("level", ["easy", "medium", "hard"])
def test_multi_move_is_free(players, level):
    rng = random.Random(players)
    n = SIZES[players]
    for _ in range(200):
        board = [rng.choice(["", ""] + list(MARKS[:players])) for _ in range(n * n)]
        if all(board):
            continue
        move = choose_move(board, MARKS[0], level, rng, players=players)
        assert not board[move]
