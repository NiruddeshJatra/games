# Dots & Boxes: board modes, series, the 15 second clock

Approved by the owner on 2026-12-20 (the list in chat: fair clock, board modes,
best-of series, endgame moments, hard computer, 2v2 teams, early finish, plus
Blueprints, Ink blots and Ink tools). Same shape as the Tic Tac Toe modes work.
The progression screens for Dots (XP, goals, crown, revenge, stickers) are a
separate change; the server side of those already covers Dots.

## Why

Online Dots has one board (an empty grid) and a harsh clock (30 s, run out and
you are out). Every match plays the same. Dots is deep, but the depth (chains,
control, the double-cross) is invisible to most players. The fix: boards that
change the chain shapes, rules that add a little hidden information, and screens
that point out the moments that matter.

## The clock (online and against the computer)

- 15 seconds a move; blitz 5. Notebook pages keep their own clock (only the blitz
  pages have one). Computer players are not clocked.
- At 0 a line is drawn for you: a safe one if any is left, else the one that
  gives away the fewest boxes. You keep playing.
- Online, 3 missed turns in a row means you walked away: you are out (2 players:
  you lose). The server allows 2 s of grace; the client shows the clock without it.
- Using an ink tool or placing an ink blot counts as being there (resets the count).

## Modes

| mode | board | rules |
|---|---|---|
| classic | n x n, n = players + 2 | most points wins |
| gold | classic, plus gold boxes in mirror pairs (n 4: 4 gold, 5: 4, 6: 6) | a gold box is worth 2 |
| shapes | (n + 1) square with boxes cut out: an L (one corner block of n'//2 cut), a frame (the middle cut), a cross (corners cut) or a hole (the middle box, or middle 2x2) | most points wins |
| inked | classic, plus pre-drawn lines in mirror pairs (n//2 + 1 pairs), never two on one box | most points wins |
| misère | classic | fewest points wins |
| blitz | classic | 5 seconds a move |
| blueprints | classic | each player is dealt 2 secret tetromino cards (I, O, T, S, L; any rotation or mirror). Own every box of one somewhere: +3, shown to all |
| ink blots | classic | first, 12 s: everyone secretly picks 1 box. Whoever closes a blotted box scores nothing for it, it goes grey, and their turn ends. All blots shown when the round ends |
| ink tools | classic | each player has 1 eraser (rub out a line that is not part of a taken box) and 1 highlighter (an open, non-gold box becomes worth 2). Using one is free: you still draw a line |
| teams | 4 players, 6x6 | seats 1 and 3 against 2 and 4 (partners sit opposite, so turns alternate teams). Points add up per team. Not rated |
| mixed | - | every round a different board from: classic, gold, shapes, inked, misère, blitz, blueprints, ink blots |

Points: a box is 1, gold or highlighted 2, a blot box 0, a blueprint +3.
A two-line how-to card per mode, shown the first time and on a "?" under the board.

## Where each mode is

- Invite rooms: any mode (teams only with 4 players), and a series length.
- Quick match: classic, or the board of the week. The board of the week cycles
  gold, shapes, inked, misère, blitz, blueprints, ink blots by ISO week (UTC):
  index = (Monday's date as days since 1970-01-05) / 7 mod 7. Client and server
  compute it the same way.
- Against the computer: any mode but teams; rounds go on as today.

## Series (online)

A room picks best of 1, 3 or 5; quick match is best of 1. First to (best + 1) / 2
round wins. A drawn round counts for nothing; after best + 2 rounds (best of 1: 1
round) most round wins takes the match, then most points over the series, else a
draw. The starter moves round the table. 4 s between rounds. A mixed series uses a
different board each round. Players out stay out for the rest of the series.

## Early finish

A round ends as soon as the result cannot change: the leader's lead is bigger than
every point still on the board (open boxes at their value, +1 per unused
highlighter, +3 per unclaimed blueprint card). Misère: the player with fewest
cannot be caught when even taking every point left keeps them below the rest.
Teams count team totals. The banner says "X can't be caught".

## Endgame moments (everywhere)

- "safe lines: N" in small print under the board while N > 0 (a safe line gives
  no box a third side).
- When it reaches 0 the first time in a round: "no safe lines left" for 2 s.
- "X double-crossed!" when a player takes boxes and then ends their turn by
  handing back a pair of boxes that one line takes together.

## The computer

- Hard (and the online computer) keeps control at the end: when there are no
  safe lines and it is taking a chain, it leaves the last 2 boxes (a double-cross)
  if a chain of 3 or more is still to come. It opens the shortest chain first,
  and a 2-chain with its middle line. Loops are taken whole (no leave-4).
- Locally, hard also searches the last few safe lines (8 or fewer) to make the
  opponent open the first chain. The server computer does not.
- Misère: it avoids taking boxes and prefers lines that hand boxes over.
- Ink blots: picks a random box; avoids closing its own blot when it can.
- Ink tools: highlights a box it can take now; erases a line when that makes a
  safe line appear and none is left.
- Blueprints: it is dealt cards like everyone; it does not chase them.
- Medium and easy are unchanged.

## Server: migration 0009

- `matches.mode` allows the Dots modes (teams only with 4 seats); new column
  `matches.best` (1, 3 or 5; null means 1).
- Dots state gains: mode, rmode, n, lines ('.', seat, '#' cut, '~' inked), boxes
  ('.', seat, '#' cut, 'x' blotted), gold, hl (highlighted), clock, misere,
  teams, round, best, need, maxr, wins, pts (series points), starter, miss,
  tools {seat: {eraser, highlight}}, cards_done, blots_hit, hide (ink blots
  phase), prev (last finished round, with every card and blot shown), last.
  Secret per seat: cards and blot. `games_view` adds `mine`: the caller's own
  secret part.
- `games_create_room` takes `p_mode` and `p_best`; quick match takes `p_mode`
  (classic or the board of the week). Old Dots clients get classic, best of 1.
- Timeouts draw a line instead of knocking out; 3 in a row knocks out.
- Teams: the winner's partner wins too; no rating change.
- Tested in a rolled-back transaction, then applied with the owner's yes.

## Out of scope

Board veto, correspondence play, paper and pen cosmetics, replays, the daily
chain puzzle, leave-4 on loops, a teams rating.
