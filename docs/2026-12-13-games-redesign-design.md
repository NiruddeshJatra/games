# Games redesign — design

## Why
The portfolio's `/games` page promises "every game is its own world: its own
repo, its own deploy, its own visual language". The first pass gave five games
one shared paper template, so they all looked the same. This redo follows the
page's rule and borrows ArcZero's structure and polish, not its palette.

## Goals
- Each game has its own look and feel, and plays against the computer
  (Easy / Medium / Hard) as well as 2 players on one device.
- One Python codebase per game: pygame on desktop, pygbag in the browser, so
  desktop and web are the same program. Android APK wraps the web build.
- Desktop: a Windows `.exe` with its own icon, started by double-click.
- `/games` page: grid of cards (own theme per card), deployed + in development
  sections, "coming soon" slots. Each card: Play, `.exe`, `.apk`.

## Non-goals
- Online multiplayer, accounts, global leaderboards (ArcZero keeps those).
- Copying ArcZero's colours or font.

## Shared structure (every game, own skin)
Title screen → vs Computer (pick difficulty) / 2 Players / How to Play /
Settings (sound on-off, reset stats) / Credits. Rounds with a running score,
personal bests saved locally (file on desktop, localStorage on web). Mouse,
touch and keyboard. Portrait 600×800 logical canvas, scaled to fit.
Sounds synthesised in code (no third-party audio).

## Games
| Game | Look | Computer |
|---|---|---|
| Tic-Tac-Toe | Chalkboard: slate, chalk strokes drawn in, tally scores | Easy random-ish, Medium wins/blocks, Hard minimax |
| Snake | Nokia LCD: olive screen, dark pixels | Bot snake racing for food (BFS) |
| Dots & Boxes | Graph-paper notebook, blue vs red ink | Takes boxes, avoids giving chains |
| Guess the Number | Safe-cracking, brass dial | Alternating duel; bot bisects |

Snake and Snake-for-two merge into one Snake.

## Delivery
- Source stays in each game's own repo folder; build tooling in `web-games/`
  (`build.py` web, `build_exe.py` desktop).
- Each web build deploys on its own and is served at `/games/<slug>/` by a
  rewrite in the portfolio's `vercel.json`, like ArcZero.
- APK via PWABuilder from the deployed web URL (no Android SDK on this machine).

## Order
Tic-Tac-Toe first, end to end, shown to the owner; then the other three.

## Calls made by Claude (owner can override)
- Fonts: Caveat Brush / Patrick Hand (SIL OFL) already in the repo.
- First move alternates between rounds.
- Old wav/mp3/ogg files with unknown licences are dropped in favour of
  synthesised sounds.

## Update: online play and shared accounts (2026-12-13, approved)

The owner changed "2 players" to mean two people on their own devices, like
chess.com, and asked for one database, usernames, leaderboards and an APK for
every game including ArcZero.

Decisions:

- **Accounts:** username + password (option B), no email for now. One account
  for every game and ArcZero. Forgotten password means a new account.
- **Where:** the ArcZero Supabase project, next to ArcZero's `scores` table.
  Server logic is plain SQL functions (`web-games/backend/`), called over
  HTTPS with the public anon key; no tables are exposed.
- **Rules live on the server:** whose turn, legal moves, winner, a 30 second
  move clock (45 s for Guess the Number), Elo ratings per game (K = 32).
- **Matchmaking:** Quick Match (offers the computer after 20 s alone) and
  Invite a Friend with a 4-letter code. Rematch when both ask.
- **Menu in every game:** vs Computer, Play Online, Leaderboard (this game /
  all games), How to Play, Settings, Credits. Profile lives in Play Online.
- Same-device two-player mode is dropped.
- **Clients:** `net.py` (requests that never block a frame: threads on the
  desktop, `fetch` in the browser) and `textinput.py` (real HTML inputs over
  the canvas in the browser so phone keyboards and password managers work).
- **Web template:** the game canvas is now sized by our own script, because
  pygbag's fit squashed portrait phone screens into a square.

Order: Tic Tac Toe online (done, shown to the owner) → Snake (real-time, the
risky one) → Dots & Boxes → Guess the Number → ArcZero on shared accounts +
its app files → the /games page → APKs.

## Update: 3-4 players and the new look (2026-12-13, approved)

The owner asked for 3 and 4 player versions and disliked the brown/wood
colours. Approved:

- **Look:** no wooden frame, no chalk tray, no brown anywhere. The slate fills
  the whole canvas; window letterbox and web page background are near-black
  slate. Chalk text, strokes and fonts unchanged. The icon loses its wood rim.
- **Rules (option A):** 2 players 3x3, 3 players 4x4, 4 players 5x5; always
  3 in a row; first line wins; full board is a draw. Marks: X white, O yellow,
  triangle pink, square blue, in turn order from the first mover.
- **Menus:** vs computer and play online each have a "players: 2 / 3 / 4"
  choice. vs computer = you plus 1-3 bots.
- **Online:** quick match waits for that many people; invite-a-friend codes
  take up to 4. Empty seats can be filled by server-side computer players
  ("start now": quick match after 30 s, a room any time), but only when at
  least 2 people are seated; alone, the old "play the computer instead" offer
  stands, so ratings cannot be farmed against bots.
- **Leaving / timing out with 3-4 players:** that player is out (a loss), their
  marks stay, turns skip them. Last one standing wins. If no person is left,
  the match ends.
- **Rating:** one per game for every player count. Pairwise Elo between the
  people in the match (K = 32 / (people - 1)): the winner beats each other
  player, the rest draw each other, an out player loses to everyone still in.
  Bot seats are left out.
- **Rematch:** when every person still seated asks; seats rotate, leavers'
  seats become bots, needs 2+ people.
- **Other games:** Snake, Dots & Boxes, Guess the Number get 2-4 players the
  same way. ArcZero stays single-player.

My calls: matches are stored in a new table with a `match_seats` table (the
old 2-player table is kept, renamed `matches_v1`, because real players' games
are in it; accounts and ratings carry over unchanged); the server bot plays "win if you
can, block, else build"; with 3-4 players the header shows one name chip per
player instead of tally marks; the win line stays pink except when pink
(triangle) wins, then white.

Order now: Tic Tac Toe 2-4 players (built; online checked with 3 desktop
clients and with 2 browsers + 1 player in a 4x4 room) → Snake → Dots & Boxes →
Guess the Number (each 2-4 players) → ArcZero on shared accounts + its app
files → the /games page → APKs.

## Update: the other three games, 2-4 players (2026-12-13, approved)

Owner picked option A for Snake online and approved the rest as proposed.

- **Order:** Dots & Boxes → Guess the Number → Snake (turn-based games first:
  they reuse the server as it is; Snake is the risky one).
- **Every game:** rebuilt like Tic Tac Toe (own package, `main.py`, desktop +
  web from one codebase), menu with vs Computer and Play Online, 2/3/4
  players, shared accounts, ratings, quick match, room codes, "start now",
  out-rules and rematch exactly as in Tic Tac Toe.
- **Dots & Boxes:** graph-paper notebook look. 2 players 4x4 boxes, 3 players
  5x5, 4 players 6x6. Inks blue, red, green, purple in turn order. Finishing a
  box gives another turn; most boxes wins; a tie for most is a draw. Out
  players' lines and boxes stay, and they cannot win. Bots: easy random (takes
  a box half the time), medium takes boxes and avoids giving them, hard also
  counts chains at the end and gives away the shortest one. Server bot plays
  medium.
- **Guess the Number:** brass safe dial. The safe hides 1-100 (the server
  picks it online and never sends it until the round ends). Players take
  turns; every guess must be inside the range still open; everyone sees
  higher/lower; whoever cracks it wins the round; first to 3 rounds wins the
  match; 45 s per guess; the starter rotates each round. Bots: easy guesses
  anywhere in range, medium halves with some noise, hard halves exactly.
- **Snake (option A, live shared board):** all snakes on one board, Nokia LCD
  look. Vs computer: you plus 1-3 bot snakes; last snake alive wins, the
  longest wins if 2 minutes run out. Online: one player's device runs the game
  and sends it to the others over Supabase Realtime (a live connection);
  others send only their turns. Matchmaking, ratings and results still go
  through the server; the result is reported by the device running the game,
  so a cheating host could fake it (owner accepted). If that player leaves,
  the next player's device takes over from the last state.

My calls: the server move result grows an "again" flag (same player moves
next) and a "done" flag (the server picks the winner from who is still in),
so Dots & Boxes fits the existing match flow; the shared online screens
(accounts, lobby, waiting room, leaderboard, profile) are copied into each
game's repo rather than shared, because every game lives in its own repo.
