# Tic Tac Toe: online modes, series, and the 10 second clock

Approved by the owner on 2026-12-19. Phase 1 of the "reasons to keep playing" work;
phase 2 (XP and ranks, daily/weekly goals, looks, the crown, head-to-head, reactions)
is a separate change built once for all four games.

## Why

Online play has two regular players. Plain 3x3 is solved, so after a few rounds
every game is a draw. The fix is variety in the game itself, not rewards.

## The clock (everywhere: offline, Chalk School, online)

- 10 seconds a move; ultimate 15. Chalk School levels with their own clock keep it
  (the clock level: 4 s, final exam: 3 s). Computer players are not clocked.
- At 0 the turn is skipped and play passes on (ultimate: the next player may play
  in any open board). Offline there is no further penalty.
- Online, 3 skipped turns in a row means you walked away: you are out (with 2
  players you lose the match). The server allows 2 s of grace for slow phones;
  the client shows the clock without it.
- Dots & Boxes and Guess keep their old clock until their own turn of this work.

## Modes

| mode | board | rules | players |
|---|---|---|---|
| classic | 3x3 / 4x4 / 5x5 | three in a row wins | 2-4 |
| misere | same | make three in a row and you lose; with 3-4 a line is two touching marks (three is too easy to dodge with that many colours), the line-maker is out of the round, last one in wins it | 2-4 |
| gravity | 5x5 / 6x6 / 7x7 | marks fall down their column; four in a row wins | 2-4 |
| vanishing | 3x3 / 4x4 / 5x5 | you keep 3 marks, your 4th wipes your oldest (it flickers first); three in a row wins; a round with 10 moves each and no line is a draw | 2-4 |
| ultimate | 9 boards | the usual ultimate rules | 2 only |
| mixed | - | each round a different mode, in a random order | 2-4 |

Each mode has a two-line how-to card, shown the first time a player meets it and on
the "?" button during play.

## Series

An online match is a series: first to 3 round wins. Draws count for nothing; after
7 rounds the player with most round wins takes the match, a tie is a draw. The
starter moves round the table each round. The server pauses 4 s between rounds so
both screens can show the result. One rating per game (not per mode).

## Chalk School

Two new levels after the final exam, both vanishing: "fading chalk" (3x3) and
"fading, bigger" (4x4). The school screen fits 12 levels.

## Server

Migration 0007: a `mode` column on matches, the mode rules, series, skip-on-timeout
and a computer player for each mode in `games_apply` / `games_advance`; quick match
and invite take `p_mode` (default classic for old clients). Tested inside a rolled-back
transaction before it is applied to the live project.
