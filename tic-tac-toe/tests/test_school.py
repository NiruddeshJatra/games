"""Chalk School: the rules each level adds and the teacher who plays them."""
import random

import pytest

from tictactoe import logic, school


def rules(**kw):
    base = {"n": 5, "k": 4, "blocked": (), "misere": False, "gravity": False, "clock": 0}
    base.update(kw)
    return base


def board_of(r, cells=None):
    board = school.empty(r)
    for i, mark in (cells or {}).items():
        board[i] = mark
    return board


def test_twelve_levels_each_with_a_name_a_teacher_and_rules():
    assert len(school.LEVELS) == 12
    for level in school.LEVELS:
        assert level["name"] and level["teacher"] in ("easy", "medium", "hard") and level["about"]
        r = level["rules"]
        assert r["n"] in (3, 4, 5) and 3 <= r["k"] <= r["n"]
        assert all(0 <= i < r["n"] ** 2 for i in r["blocked"])


def test_lines_of_four_on_five_by_five():
    assert len(logic.lines(5, 4)) == 28
    assert len(logic.lines(3)) == 8 and logic.lines(3, 3) == logic.LINES


def test_four_in_a_row_wins_and_three_does_not():
    r = rules()
    board = board_of(r, {0: "X", 1: "X", 2: "X"})
    assert school.result(board, r) is None
    board[3] = "X"
    assert school.result(board, r) == ("X", (0, 1, 2, 3))


def test_blocked_squares_are_never_free_and_never_part_of_a_line():
    r = rules(n=3, k=3, blocked=(4,))
    board = school.empty(r)
    assert board[4] == school.BLOCK and 4 not in school.legal(board, r)
    board[0], board[8] = "X", "X"
    assert school.result(board, r) is None


def test_gravity_drops_a_mark_to_the_lowest_free_square_in_its_column():
    r = rules(n=4, k=4, gravity=True, blocked=(13,))
    board = school.empty(r)
    assert school.drop(board, r, 0) == 12                   # tap the top: lands at the bottom
    assert school.drop(board, r, 1) == 9                    # a blocked square is a floor
    assert sorted(school.legal(board, r)) == [9, 12, 14, 15]
    for i in (12, 8, 4, 0):
        board[i] = "X"
    assert school.drop(board, r, 4) is None                 # a full column takes nothing
    assert school.drop(school.empty(rules(n=4, k=4)), rules(n=4, k=4), 5) == 5   # no gravity: where you tap


def test_misere_making_the_line_loses():
    r = rules(n=3, k=3, misere=True)
    board = board_of(r, {0: "X", 1: "X", 2: "X", 3: "O", 4: "O"})
    assert school.result(board, r) == ("O", (0, 1, 2))


def test_a_board_with_no_moves_left_is_a_draw():
    r = rules(n=3, k=3, blocked=(4,))
    board = board_of(r, {0: "X", 1: "O", 2: "X", 3: "X", 5: "O", 6: "O", 7: "X", 8: "O"})
    assert school.result(board, r) == ("draw", None)


@pytest.mark.parametrize("teacher", ["medium", "hard"])
def test_teacher_takes_a_win_and_blocks_one(teacher):
    r = rules()
    rng = random.Random(1)
    win = board_of(r, {5: "O", 6: "O", 7: "O", 0: "X", 1: "X", 12: "X"})
    assert school.teacher_move(win, r, "O", teacher, rng) == 8      # 5-6-7-8; 9 would not finish it
    block = board_of(r, {0: "X", 1: "X", 2: "X", 20: "O", 24: "O"})
    assert school.teacher_move(block, r, "O", teacher, rng) == 3


def test_misere_teacher_avoids_making_a_line_when_it_can():
    r = rules(n=3, k=3, misere=True)
    board = board_of(r, {0: "O", 1: "O", 4: "X", 8: "X"})   # O at 2 would make three
    for _ in range(20):
        assert school.teacher_move(board, r, "O", "medium", random.Random(_)) != 2


def test_teacher_moves_are_always_legal_under_gravity():
    r = rules(gravity=True, blocked=(22,))
    rng = random.Random(3)
    board, mark = school.empty(r), "X"
    while school.result(board, r) is None:
        i = school.teacher_move(board, r, mark, "medium", rng)
        assert i in school.legal(board, r)
        board[i], mark = mark, logic.other(mark)


def test_stars_for_a_cleared_level():
    assert school.stars(wins=2, losses=1, draws=0) == 1
    assert school.stars(wins=2, losses=0, draws=1) == 2
    assert school.stars(wins=2, losses=0, draws=0) == 3


def test_every_level_can_be_cleared_by_a_strong_student():
    """A student who searches ahead beats each teacher often enough to clear the level."""
    for level in school.LEVELS:
        r, rng, wins = level["rules"], random.Random(7), 0
        for game in range(6):
            board, order, moves = school.empty(r), {}, 0
            mark = "X" if game % 2 == 0 else "O"
            while school.result(board, r, moves) is None:
                who = "hard" if mark == "X" else level["teacher"]
                i = school.teacher_move(board, r, mark, who, rng, level.get("slip"), order, moves)
                school.place(board, r, order, i, mark)
                mark, moves = logic.other(mark), moves + 1
            wins += school.result(board, r, moves)[0] == "X"
        assert wins >= 2, level["name"]
