"""Ultimate tic-tac-toe: nine small boards in a big one."""
import random
import time

from tictactoe import ultimate as u


def fresh():
    return [""] * 81, [""] * 9, None


def test_cells_map_to_small_boards():
    assert u.cells(0) == [0, 1, 2, 9, 10, 11, 18, 19, 20]
    assert u.cells(8) == [60, 61, 62, 69, 70, 71, 78, 79, 80]
    assert [u.sub(i) for i in (0, 4, 30, 36, 80)] == [0, 1, 4, 3, 8]
    assert [u.pos(i) for i in (0, 4, 30, 36, 80)] == [0, 1, 0, 3, 8]


def test_the_first_move_can_go_anywhere_and_sends_the_next():
    board, won, forced = fresh()
    assert len(u.legal(board, won, forced)) == 81
    forced = u.play(board, won, 10, "X")            # middle of the top-left board
    assert forced == 4
    assert set(u.legal(board, won, forced)) == set(u.cells(4))


def test_winning_a_small_board_claims_it():
    board, won, _ = fresh()
    for i in (0, 1):
        board[i] = "X"
    u.play(board, won, 2, "X")
    assert won[0] == "X"


def test_sent_to_a_decided_board_you_may_play_any_open_one():
    board, won, _ = fresh()
    won[4] = "O"
    legal = u.legal(board, won, 4)
    assert len(legal) == 72 and not set(legal) & set(u.cells(4))


def test_a_full_small_board_with_no_line_is_nobodys():
    board, won, _ = fresh()
    for i, mark in zip(u.cells(0), "XOXXOOOXX"):
        board[i] = mark
    board[u.cells(0)[-1]] = ""
    u.play(board, won, u.cells(0)[-1], "X")
    assert won[0] == "draw"


def test_three_small_boards_in_a_row_win():
    _, won, _ = fresh()
    won[2] = won[4] = won[6] = "O"
    assert u.result(won) == ("O", (2, 4, 6))
    won = ["X", "O", "X", "X", "O", "O", "O", "X", "draw"]
    assert u.result(won) == ("draw", None)
    assert u.result(["", "X", "X", "", "", "", "", "", ""]) is None


def test_the_computer_plays_legal_moves_and_takes_a_win():
    board, won, _ = fresh()
    won[0] = won[1] = "O"
    for i in u.cells(2)[:2]:
        board[i] = "O"
    for level in ("easy", "medium", "hard"):
        i = u.choose(board, won, 2, "O", level, random.Random(1))
        assert i in u.legal(board, won, 2)
    assert u.choose(board, won, 2, "O", "medium", random.Random(1)) == u.cells(2)[2]


def game(x_level, o_level, seed):
    rng = random.Random(seed)
    board, won, forced = fresh()
    mark, slowest = "X", 0.0
    while u.result(won) is None:
        t = time.perf_counter()
        i = u.choose(board, won, forced, mark, x_level if mark == "X" else o_level, rng)
        slowest = max(slowest, time.perf_counter() - t)
        forced = u.play(board, won, i, mark)
        mark = "O" if mark == "X" else "X"
    return u.result(won)[0], slowest


def test_harder_computers_win_more_and_think_quickly():
    results = [game("hard", "easy", s) for s in range(6)] + [game("easy", "hard", s) for s in range(6)]
    hard_wins = sum(r == ("X" if k < 6 else "O") for k, (r, _) in enumerate(results))
    assert hard_wins >= 10
    assert max(t for _, t in results) < 1.0
