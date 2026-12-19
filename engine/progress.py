"""Progression data shared by every game: ranks, looks, stickers and goal wording.

The server owns the numbers (XP, goals, the crown); this module only names and
draws them, so the four games show them the same way. Keep RANKS in step with
games_rank() and the goal keys with games_goal_keys() in backend/0008.
"""

RANKS = [(0, "chalk dust"), (300, "chalk"), (1000, "pencil"), (2500, "ink"), (6000, "gold ink")]

# (look, the rank that opens it); "classic" keeps each seat's own colour
LOOKS = [("classic", "chalk dust"), ("rose", "chalk"), ("sky", "pencil"), ("mint", "ink"), ("gold", "gold ink")]
LOOK_COLORS = {
    "rose": (240, 150, 180),
    "sky": (140, 195, 240),
    "mint": (150, 225, 180),
    "gold": (240, 200, 90),
}

# (key the server takes, chalk label)
STICKERS = [("gg", "gg"), ("nice", "nice"), ("oops", "oops"), ("!!", "!!"), ("wow", "wow"), ("fire", "fire")]

GAME_TITLES = {"tictactoe": "tic tac toe", "dots": "dots & boxes", "guess": "guess the number", "snake": "snake"}

_GOALS = {
    "play": ("play a match", "play {n} matches"),
    "win": ("win a match", "win {n} matches"),
    "friend": ("play a friend", "play {n} matches with friends"),
    "win_multi": ("win a match of 3 or 4 players", "win {n} matches of 3 or 4 players"),
    "rounds": ("win a tic tac toe round", "win {n} tic tac toe rounds"),
    "round_misere": ("win a misère round", "win {n} misère rounds"),
    "round_gravity": ("win a gravity round", "win {n} gravity rounds"),
    "round_ultimate": ("win an ultimate round", "win {n} ultimate rounds"),
    "games": ("play a game", "play {n} different games"),
    "crown": ("take or hold a crown", "take or hold a crown {n} times"),
}


def rank(xp):
    name = RANKS[0][1]
    for need, title in RANKS:
        if xp >= need:
            name = title
    return name


def next_rank(xp):
    """The next rank and the total XP it needs, or None at the top."""
    for need, title in RANKS:
        if xp < need:
            return title, need
    return None


def looks_open(xp):
    held = [title for need, title in RANKS if xp >= need]
    return [look for look, opens_at in LOOKS if opens_at in held]


def goal_text(key, target):
    if key.startswith("win_") and key[4:] in GAME_TITLES:
        game = GAME_TITLES[key[4:]]
        return f"win a match of {game}" if target == 1 else f"win {target} matches of {game}"
    if key in _GOALS:
        one, many = _GOALS[key]
        return one if target == 1 else many.format(n=target)
    return f"{key.replace('_', ' ')} ({target})"
