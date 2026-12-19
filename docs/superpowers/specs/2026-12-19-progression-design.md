# Progression: XP, ranks, goals, looks, the Crown, head-to-head and stickers

Phase 2 of the online-play plan. Phase 1 (Tic Tac Toe modes and the clock) is
merged and live as migration 0007.

## Why

Online play needs reasons to come back: something to grow (XP and rank),
something to do today (goals), something to show (looks, the Crown) and someone
to beat (head-to-head, revenge). Stickers make a match feel like two people
playing, not two clients.

## Goals

- XP, rank, goals, the Crown, head-to-head and stickers work on the server for
  **all four online games** (Tic Tac Toe, Dots & Boxes, Guess the Number, Snake).
- **This change ships the Tic Tac Toe screens only.** The other three games get
  their screens in a follow-up PR that reuses the shared engine module.
- The server owns every number: clients only display what it returns.

## Non-goals

- XP or goals for offline play (Chalk School, vs computer, pass-and-play).
- Screens for Dots & Boxes, Guess the Number and Snake (next PR).
- Board frames and other looks beyond mark colours (later, if wanted).
- Push notifications. Revenge invites appear the next time the lobby is open.

## Anti-goals

- Anything a player can farm with a friend or with computer players: invite
  rooms never move the Crown, and only people (not computer seats) earn.
- Quitting must never pay: resigning or timing out of a match earns no XP.
- No new realtime channel: everything rides on the existing 0.8 s poll.

## Approaches

1. **Server for all games, Tic Tac Toe screens first (picked).** Every online
   match already ends in one server function (`games_finish`), so progression
   hooks there once. The screens are copied per game today, so they start in
   Tic Tac Toe and move to the other games in a smaller second PR.
2. All four games' screens in one PR. Same server work, a much larger PR and
   slower feedback.
3. Tic Tac Toe only, server included. Cheaper now, but the server work would be
   redone per game, against the plan's "built once".

## The design

### XP and ranks

- Earned when an online match ends, per person seat: win 30, draw 15, loss 10.
  A seat that resigned or timed out earns 0.
- Goal rewards add to the same XP (below).
- Rank comes from total XP across all games:
  chalk dust 0 · chalk 300 · pencil 1,000 · ink 2,500 · gold ink 6,000.
- Rank shows next to every name: the match header, the leaderboard and the
  profile. The end screen shows "+30 xp", and a banner when you rank up.

### Goals

- 3 daily goals (UTC day) and 1 weekly goal (UTC week from Monday), the same for
  everyone, picked by the server from fixed pools by hashing the date.
- Rewards: 50 XP per daily goal, 200 XP for the weekly. Paid once, when done.
- Progress counts online matches with at least two people only.
- Daily pool (my call): play 3 matches · win 2 matches · win a match of
  <game> (one per game) · play with a friend (an invite room) · win a match of
  3 or 4 players · win 3 Tic Tac Toe rounds · win a misère round · win a
  gravity round · win an ultimate round.
- Weekly pool (my call): win 10 matches · play 15 matches · play 3 different
  games · hold or take a Crown.
- The lobby shows the four goals with progress (for example "win 2 matches 1/2").

### Looks

- Mark colours, unlocked by rank: classic (default seat colours) at chalk dust,
  rose at chalk, sky at pencil, mint at ink, gold at gold ink.
- Picked on your profile; the server refuses a look above your rank.
- Opponents see it: the match view carries each seat's look. If two players in
  a match pick the same look, the later seat falls back to its seat colour.

### The Crown

- One per game. Only 2-player **quick** matches between two people count.
- No holder (or the holder's crown has lapsed): the winner takes it.
- The holder wins: one more defence. The challenger wins: they take it.
- It lapses after 7 days without a defence.
- The lobby shows: holder, days held, defences. The end screen shows
  "you took the crown" or "crown defended".

### Head-to-head and revenge

- A record per game per pair of players (wins each way, draws).
- 2-player matches: the result counts for the pair. 3-4 players: the winner
  beats each other person; a drawn match is a draw for every pair; other pairs
  are not recorded.
- The 2-player match header shows "you lead 3-1" (or "level", or "first
  meeting") against the opponent; the end screen shows the updated record.
- After losing a 2-player match against a person, a **revenge** button opens an
  invite room with the same mode and sends the opponent a challenge. Their lobby
  shows "nj35 wants revenge" with play / not now. Challenges expire after
  10 minutes or when the room closes.

### Stickers

- Six: gg, nice, oops, !!, 😮, 🔥 (drawn in chalk; the emoji are drawn as chalk
  doodles, not font emoji).
- A sticker row in the match footer. A sent sticker floats above the sender's
  name for 2 s on every screen.
- The server keeps the last sticker per seat with its time, allows one every
  3 s per seat, and bumps the match version so polls pick it up.

### Shared pieces

- `engine/progress.py`: rank thresholds and names, look names and colours,
  sticker list, goal text. Pure data and helpers, so the other games reuse it.
- Migration `0008_progression.sql`: new tables (XP on `game_stats`'s player,
  goals, crowns, head-to-head, challenges), the `games_finish` hook, the Tic Tac
  Toe round hook for round goals, and new client functions (lobby summary,
  set look, react, revenge, answer challenge). Tested like 0007, in a
  transaction that is thrown away, before it goes live.

## Left to the builder

- Table and column names, and exact function signatures.
- The date hash that picks goals, as long as it is stable for the day.
- Screen layout within the existing chalk style.

## Live rollout

The new client calls new server functions, so 0008 must be live before (or
with) the client deploy. As with 0007, applying it to the live database is a
production change that needs the owner's yes.
