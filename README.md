# Games

Small games for two to four people, playable in the browser at
[niruddeshjatra.space/games](https://niruddeshjatra.space/games), on Windows, and
(soon) on Android. Each one is its own world with its own look; they share one
account, leaderboards and an online server.

| Folder | Game | Look |
|---|---|---|
| `tic-tac-toe/` | Tic Tac Toe (2-4 players) | chalk on a blackboard |
| `dots-and-boxes/` | Dots & Boxes (2-4) | pen on notebook paper |
| `guess-the-number/` | Guess the Number (2-4) | a bank safe |
| `snake/` | Snake (2-4 snakes) | a pocket LCD |
| `engine/` | what every game shares: online play, typing in the browser, the save file | |
| `backend/` | the server's database functions (Supabase) | |

ArcZero lives in its own repo (NiruddeshJatra/ArcZero).

## Play on your computer

    python -m venv .venv
    .venv\Scripts\pip install pygame==2.6.1 pygbag==0.9.3 pyinstaller pillow pytest
    cd snake
    ..\.venv\Scripts\python main.py

## Build

    .venv\Scripts\python build.py snake              web version -> dist/snake/
    .venv\Scripts\python build.py --exe snake        Windows app -> desktop/Snake.exe
    .venv\Scripts\python build.py --shortcut snake   double-click icon in ..\Game Shortcuts

Leave the name out to build every game.

## Test

    .venv\Scripts\python -m pytest -q engine/tests
    cd snake && ..\.venv\Scripts\python -m pytest -q tests

## Add a game

1. Make a folder named like its web address (`connect-four/`) with `main.py`, a package for its code and `tests/`.
2. Use `engine` for online play, saving and typed input; keep only what makes the game itself in its folder.
3. Add it to `GAMES` in `build.py` and to the test matrix in `.github/workflows/test.yml`.

## History

Each game started in its own repo; their full history was brought in here on
2026-12-14 (`git log -- snake/`).
