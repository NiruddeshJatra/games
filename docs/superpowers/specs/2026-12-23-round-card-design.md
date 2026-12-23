# Round card, match card and end music (all four games)

Status: draft for the owner's review. Direction agreed in chat on 2026-12-23.
Built first; Safecracker Duel (`2026-12-23-safecracker-duel-design.md`) uses it.

## Why

Rounds run into each other: there is no moment to breathe and nothing to look at.

- Tic Tac Toe, Dots & Boxes and Snake offline: any tap or OK key starts the next
  round, even one made the instant the last round ends.
- Guess offline: the next round starts by itself after 2.2 s.
- Tic Tac Toe and Dots online: the result shows for 2.2 s; the server starts the
  next round after 4 s.

## What we take from ArcZero

Its level summary: a title that slides in, one big number that counts up (0.6 s,
fast then slow), one gold line for the best thing you did, a 2 x 2 grid of small
stats, then "continue". Same structure, each game's own look (chalk, paper, brass,
LCD); not ArcZero's colours or font.

## The round card

Shown when a round ends and the match goes on. The finished board stays visible for
1 s (the winning line, the last box, the crash), then the card slides over it.

    +--------------------------------+
    |          nj35 wins             |   title
    |            2 - 1               |   match score, the new point counts up
    |   longest chain yet: 7 boxes   |   gold line, only when there is one
    |  boxes    9      time    1:42  |   2 x 2 stats
    |  chain    7      turned  box 11|
    |         [ next round ]         |
    |       waiting for munia...     |   online only
    +--------------------------------+

- Taps and OK keys do nothing until the card has been up for 1 s. The button is
  drawn faded until then.
- Only the button or an OK key continues, not a tap anywhere. Esc still pauses.
- Offline it stays until you press it. There is no timer.
- Solo levels (Chalk School, the notebook, the Vault, the Snake campaign) use the
  same card with their stars; the button says "next level" or "try again".

| game | stats | gold line |
|---|---|---|
| Tic Tac Toe | moves, time, slowest move, rounds won in a row | fastest win yet |
| Dots & Boxes | boxes, longest chain, time, turning point | longest chain yet |
| Snake | length, food eaten, time, how you crashed | longest snake yet |
| Guess, classic | guesses, time, closest miss, rounds won in a row | cracked in fewest guesses yet |

- Turning point (Dots): the box after which the winner stayed ahead to the end;
  "never behind" if that was the whole round.
- "Yet" records are kept on the device in the game's save file. A gold line only
  appears for a real record. Nothing is made up to look close.

## Online: ready up

- Between rounds the server waits until every person still in the match has
  pressed "next round", 15 s at most, then starts the round 1 s later.
  Computer players are always ready.
- The card shows who is still being waited for, then the seconds left under 5.
- New client function `games_ready(p_token, p_match)`. Pressing twice is harmless.
- Old apps do not know about ready. A move from the player whose turn it is also
  starts the round, so they are never locked out.
- The person's clock only starts when the round does.
- Snake online is one round per match, so it only gets the match card.
- Migration 0010: `games_ready`; the 4 s pause in the Tic Tac Toe and Dots
  end-of-round functions becomes the ready wait; Guess classic gets the same wait
  (it has none today). The state also records when a round began, moves made, and
  for Dots the seat and boxes of each scoring move, which the stats need.

## The match card

Shown when the match ends, in place of today's end screen. The same card, plus:

- The big number is the final score, then `+N xp` counts up below it.
- One mark per round, in order, in the winner's colour.
- Stats are totals over the match.
- The lines that exist today (rating, rank up, crown, goals) and the same buttons
  (rematch, revenge, new game, menu). Same 1 s guard on taps.

## End music

Read from "end of the game should have some background scores" as background music
on the end screen.

- Two short loops per game, 20-30 s: one for a win, one for a loss or a draw.
  Calm, in the game's own style (chalkboard, paper and pencil, brass and clockwork,
  LCD beeps). The existing win and lose sounds play first, the music fades in under
  them, and fades out on rematch or menu.
- Match card only. Round cards stay quiet, so the end feels different.
- `engine/sound.py` already plays and fades music loops, but no game has any yet.
  Files go in each game's `sounds/music/`. The sound switch in every menu mutes them.
- Eight files, at most 200 KB each, so at most 400 KB more to download per game.
- Written as notes and played by small synths in `_tools/end_music.py`, so they are
  free and need no licence. Campaign levels (school, notebook, vault, Snake's
  levels) end with them too.

## How it is built

- `engine/roundcard.py`: the card's state and timing (1 s guard, count-up, ready
  state). No drawing, so it is tested once for all games.
- Each game draws it with its own text and strokes, and supplies its title, stats
  and gold line.

Considered and not chosen: a card per game with no shared part (four copies of the
same timing rules); one shared drawn card (four games would look alike); only
lengthening today's pauses (still no stats, and still out of your hands).

## Done when

- Tests: a tap at 0.9 s does nothing and at 1.1 s continues, in every game; the
  stats for a known round; a record is claimed only when beaten.
- Server tests in a rolled-back transaction: starts 1 s after both are ready;
  starts at 15 s if one never is; an early move starts it; a player who is out is
  not waited for.
- Every card rendered and checked by eye. 0010 goes live only on the owner's yes.

## Not in this change

Sharing results, replays, music during play, new leaderboards.
