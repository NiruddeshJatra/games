# Games backend

Shared accounts, ratings, leaderboards and online matches for the
niruddeshjatra games. It lives in the **ArcZero** Supabase project
(`ntcwsxuzstbplroxswsr`), next to ArcZero's own `scores` table.

Run the `.sql` files in order in the Supabase SQL editor (0001-0005 applied
to the live project on 2026-12-13, 0006 on 2026-12-14, 0007 and 0008 on
2026-12-19, 0009 on 2026-12-20, 0010 and 0011 on 2026-12-23). `tests/000N_*_test.sql`
checks migration N (0007 on): run it right after its migration in one
transaction; it ends in an error carrying the results, so nothing is kept.

How it works:

- Clients never read or write the tables. RLS is on with no policies and table
  privileges are revoked; everything goes through `games_*` functions called
  as `POST /rest/v1/rpc/<name>` with the public anon key.
- Accounts are a username and a password (bcrypt). Signing in returns a
  session token; only its sha256 is stored. Five wrong passwords lock the
  account for a minute.
- A match is one row in `matches` plus one row per seat in `match_seats`
  (2 to 4 seats; a seat holds a person or a computer player). The server owns
  the rules: whose turn it is, whether a move is legal (`games_apply`), who
  won, the move clock and the ratings (`games_finish`: pairwise Elo
  between the people, K = 32 / (people - 1)). Clients poll `games_poll` about
  once a second; each poll also lets computer players move and knocks out a
  player whose clock ran out (`games_advance`).
- With 3-4 players, a player who leaves or runs out of time is out and the
  rest play on. `games_start_now` fills empty seats with computer players
  once two people are seated (a quick match must wait 30 s first).
- Adding a turn-based game means adding its rules to `games_initial_state`,
  `games_apply` and a computer player.
- Guess the Number (0006): the secret is kept in `matches.state` and
  `games_view` leaves it out. Guesses narrow the range for everyone; a hit
  wins the round and a new secret is picked; first to 3 rounds wins.
- Tic Tac Toe (0007) is a series: first to 3 round wins, at most 7 rounds
  (most wins then takes it; a tie is a draw). A match has a mode
  (`matches.mode`): classic, misere, gravity, vanishing, ultimate (2 players
  only) or mixed (each round a different mode, in a shuffled order).
  `games_quick_match` and `games_create_room` take it as `p_mode`, and quick
  matches only pair players who chose the same mode. Rounds start 4 s after
  the last one ends; `state.prev` holds the round just finished. The move
  clock is 10 s (15 s in ultimate) plus 2 s the client hides for lag. Running
  out of time skips your turn; three skips in a row and you are out.
- Snake (0006) is real time, so the server does not run it. The host (the
  first person still in, by join time; `games_view` says `host: true`)
  runs the board on their device and sends it to the others over Supabase
  Realtime broadcast on channel `snake-<match id>`; the others send their
  turns there. The host reports the winner with `games_snake_end`. The
  server still knocks out a player not seen for 15 s, and the next person
  becomes host.
- Progression (0008), for every online game: a finished match with at least
  two people pays XP (win 30, draw 15, loss 10; leaving pays nothing) and
  rank comes from total XP (`games_rank`). Three daily goals and one weekly
  goal, the same for everyone, are picked from pools by the date
  (`games_goal_keys`) and pay 50 / 200 XP once. Looks open with ranks. One
  crown per game moves only on 2-player quick matches between two people and
  lapses 7 days after its holder last won. `rivalries` keeps each pair's
  record per game; `games_view` shows it as `h2h`. A loser of a 2-player
  match can send `games_revenge`, which opens a room and a challenge the
  winner sees in `games_lobby` for 10 minutes. Stickers (`games_react`) show
  over the sender's name for a moment, one per 3 s. `games_finish` calls
  `games_progress`; names and goal wording live in `engine/progress.py`.
- Dots boards (0009): a Dots match has a mode (classic, gold, shapes, inked,
  misere, blitz, blueprints, blots, tools, mixed, teams) and a series of best
  of 1, 3 or 5 (`matches.best`); each round deals a fresh board
  (`games_dots_round`). 15 s a move (blitz 5, blot picks 12) plus 2 s grace;
  when time runs out a line is drawn for the player (`games_dots_skip`) and
  the third miss in a row puts them out. A round ends early once the leader
  can't be caught (`games_dots_settled`). Blueprint cards and blots live in
  `state.secret`, which the view drops; each player sees their own as
  `mine`. Teams (4 seats, 1+3 vs 2+4) are unrated. Quick match offers
  classic and the board of the week (`games_dots_week`); rooms offer all.
- Rounds (0010): after a round the next starts 15 s later, or a second after
  everyone still in has called `games_ready` (the round card's button).
  `state.ready` lists who has; the view's `starts_ms` counts down to it. A
  move by whoever is on turn also starts the round, for older apps that never
  call it. `state.rounds` keeps a line per finished round (winner, seconds,
  moves, slowest moves, Dots' scoring moves, Guess's closest misses) for the
  cards; the round in play is in `state.tally`, which the view drops.
- Safecracker Duel (0011): `mode = 'duel'` for Guess the Number with 2 seats,
  best of 1, 3 or 5 (quick matches: 3). Both seats move at once, so
  `matches.turn` is null and `state.locked` lists who has moved; a turn is
  settled when both have (`games_duel_settle`). Moves: `{"hide": code}`, then
  `{"guess": code}` or `{"ask": card}`, each with an optional `trick`, and
  `{"liar": try}`. Codes, locked moves, answers and tricks live in
  `state.secret`; a player gets their own as `mine`. 20 s to hide, 25 s a turn,
  plus 2 s grace. The rules mirror `guess-the-number/safe/duel.py`; change both
  together (the 0011 test replays games recorded from the Python rules).
- Guess the Number's classic game (0011) has 20 s a guess plus 2 s grace; a
  late turn is skipped, the third in a row puts the player out.
- Functions that change a match lock its `matches` row before its seats
  (0004), so two calls on one match never deadlock.
- `matches_v1` holds the games played before 0003 (two seats only); nothing
  reads it.

Client API: `games_signup`, `games_login`, `games_logout`, `games_me`,
`games_profile`, `games_leaderboard`, `games_quick_match` (with seats),
`games_create_room` (with seats, mode and best), `games_join_room`, `games_start_now`,
`games_poll`, `games_move`, `games_leave`, `games_rematch`,
`games_snake_end`, `games_lobby`, `games_set_look`, `games_react`,
`games_revenge`, `games_answer_challenge`.
