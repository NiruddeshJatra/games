"""The ways to play online, their how-to cards, and the move clock. No pygame in here.

Every mode but ultimate is a set of Chalk School rules (school.py) sized to the
table. The server (backend/0007) plays the same rules; keep the two in step.
"""
from . import logic, school

ORDER = ("mixed", "classic", "misere", "gravity", "vanishing", "ultimate")
NAMES = {"mixed": "mixed", "classic": "classic", "misere": "misère", "gravity": "gravity",
         "vanishing": "vanishing", "ultimate": "ultimate"}
HOW_TO = {
    "mixed": ("mixed", "Every round is a different mode.",
              "First to 3 round wins takes the match."),
    "classic": ("classic", "Three in a row wins the round.",
                "With 3 or 4 players the board grows."),
    "misere": ("misère", "Make three in a row and you lose. With 3 or 4 players,",
               "two of your marks touching is a line: you are out of the round."),
    "gravity": ("gravity", "Marks fall to the bottom of their column.",
                "Four in a row wins."),
    "vanishing": ("vanishing", "You keep three marks: a fourth wipes your oldest.",
                  "The one about to go flickers. Three in a row wins."),
    "ultimate": ("ultimate", "Nine boards. Where you play sends them to that board.",
                 "Three in a row claims a board; three boards in a row wins."),
}

CLOCK, ULTIMATE_CLOCK = 10, 15      # seconds a move
GRACE = 2                           # the server waits this much longer, for slow phones
MISSES = 3                          # skipped turns in a row before you are out (online)
VANISH = 3                          # marks each player keeps in vanishing
VANISH_MOVES = 10                   # moves each in a vanishing round before it is a draw
WINS_NEEDED, MAX_ROUNDS = 3, 7      # an online match: first to 3 round wins, at most 7 rounds


def available(players):
    return ORDER if players == 2 else tuple(m for m in ORDER if m != "ultimate")


def rules(mode, players):
    """The board and rules for one round of a mode (not ultimate)."""
    n = logic.SIZES[players]
    if mode == "misere":             # with 3-4 colours three in a row is easy to avoid, so two touching count
        return school._rules(n, 3 if players == 2 else 2, misere=True)
    if mode == "gravity":
        return school._rules(n + 2, 4, gravity=True)
    if mode == "vanishing":
        return school._rules(n, 3, vanish=VANISH, cap=VANISH_MOVES * players)
    return school._rules(n, 3)


def clock(mode, school_clock=0):
    """Seconds a move: a Chalk School clock level keeps its own."""
    if school_clock:
        return school_clock
    return ULTIMATE_CLOCK if mode == "ultimate" else CLOCK
