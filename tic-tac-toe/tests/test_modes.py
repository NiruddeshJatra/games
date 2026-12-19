"""The online modes, the move clock and vanishing marks (no pygame needed)."""
import random

from tictactoe import modes, school


def test_ultimate_is_for_two_players_only():
    assert "ultimate" in modes.available(2)
    assert "ultimate" not in modes.available(3)
    assert modes.available(4)[0] == "mixed"


def test_every_mode_has_a_how_to_card():
    for mode in modes.ORDER:
        title, *lines = modes.HOW_TO[mode]
        assert title and len(lines) == 2 and all(lines)


def test_mode_boards_grow_with_the_table():
    assert modes.rules("classic", 2)["n"] == 3
    assert modes.rules("misere", 2) == school._rules(3, 3, misere=True)
    assert modes.rules("misere", 3) == school._rules(4, 2, misere=True)      # two touching is a line
    assert modes.rules("gravity", 2)["n"] == 5 and modes.rules("gravity", 4)["n"] == 7
    assert modes.rules("gravity", 3)["k"] == 4
    v = modes.rules("vanishing", 2)
    assert v["vanish"] == 3 and v["cap"] == 20


def test_clock_is_ten_seconds_and_fifteen_for_ultimate():
    assert modes.clock("classic") == 10
    assert modes.clock("ultimate") == 15
    assert modes.clock("classic", school_clock=4) == 4      # a Chalk School clock level keeps its own


def test_a_fourth_mark_wipes_the_oldest():
    rules = modes.rules("vanishing", 2)
    board, order = school.empty(rules), {"X": [], "O": []}
    for i in (0, 1, 2):
        assert school.place(board, rules, order, i, "X") is None
    assert school.oldest(order, rules, "X") == 0
    assert school.place(board, rules, order, 4, "X") == 0
    assert board[0] == "" and board[4] == "X" and order["X"] == [1, 2, 4]


def test_vanishing_checks_the_line_after_the_wipe():
    rules = modes.rules("vanishing", 2)
    board, order = school.empty(rules), {"X": [], "O": []}
    for i in (3, 0, 1):
        school.place(board, rules, order, i, "X")
    school.place(board, rules, order, 2, "X")                # 0 1 2 in a row, but 3 was the oldest
    assert school.result(board, rules) == ("X", (0, 1, 2))


def test_vanishing_round_is_a_draw_after_ten_moves_each():
    rules = modes.rules("vanishing", 2)
    assert school.result(school.empty(rules), rules, moves=19) is None
    assert school.result(school.empty(rules), rules, moves=20) == ("draw", None)


def test_teacher_takes_a_vanishing_win_and_undoes_her_search():
    rules = modes.rules("vanishing", 2)
    board, order = school.empty(rules), {"X": [], "O": []}
    for i, mark in ((0, "O"), (4, "X"), (1, "O"), (8, "X")):
        school.place(board, rules, order, i, mark)
    before = (list(board), {k: list(v) for k, v in order.items()})
    move = school.teacher_move(board, rules, "O", "hard", random.Random(1), order=order)
    assert move == 2
    assert (board, order) == before
