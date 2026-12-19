from engine import progress


def test_ranks_by_xp():
    assert progress.rank(0) == "chalk dust" and progress.rank(299) == "chalk dust"
    assert progress.rank(300) == "chalk" and progress.rank(6000) == "gold ink"
    assert progress.next_rank(250) == ("chalk", 300) and progress.next_rank(7000) is None


def test_looks_open_with_rank():
    assert progress.looks_open(0) == ["classic"]
    assert progress.looks_open(1000) == ["classic", "rose", "sky"]
    assert set(progress.LOOK_COLORS) == {"rose", "sky", "mint", "gold"}


def test_stickers():
    assert [key for key, _ in progress.STICKERS] == ["gg", "nice", "oops", "!!", "wow", "fire"]


def test_goal_text():
    assert progress.goal_text("win", 2) == "win 2 matches"
    assert progress.goal_text("win_tictactoe", 1) == "win a match of tic tac toe"
    assert progress.goal_text("round_misere", 1) == "win a misère round"
    assert progress.goal_text("unknown_key", 3) == "unknown key (3)"
