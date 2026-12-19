# Progression Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** XP, ranks, daily/weekly goals, looks, the Crown, head-to-head with revenge, and stickers: the server for all four online games, the screens for Tic Tac Toe.

**Architecture:** One migration, `backend/0008_progression.sql`, hooks every finished online match (`games_finish`) and every Tic Tac Toe round (`games_ttt_end_round`) and adds client functions. A shared, pure-data module `engine/progress.py` holds names, thresholds, colours and goal text. The Tic Tac Toe online screens (`tic-tac-toe/tictactoe/online.py`) read the new fields.

**Tech Stack:** Postgres (Supabase, plpgsql, security definer RPCs), Python 3 + pygame/pygbag, pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-progression-design.md`

## Global Constraints

- XP: win 30, draw 15, loss 10, resigned or timed-out seat 0. Daily goal 50, weekly goal 200.
- Ranks: chalk dust 0 · chalk 300 · pencil 1000 · ink 2500 · gold ink 6000 (total XP across games).
- Looks: classic (chalk dust) · rose (chalk) · sky (pencil) · mint (ink) · gold (gold ink).
- Stickers: `gg`, `nice`, `oops`, `!!`, `wow` (😮), `fire` (🔥); one per seat per 3 s; shown 2 s.
- Crown: 2-player quick matches between two people only; lapses 7 days after the last win by the holder.
- Challenges expire after 10 minutes.
- Only person seats earn; progress counts only matches with at least two people.
- Days and weeks are UTC; weeks start Monday.
- Tables stay closed to clients (RLS on, no policies); only listed client functions are granted to anon/authenticated.
- Tic Tac Toe tests: from `tic-tac-toe`, `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYTHONPATH="..;." /e/Projects/web-games/.venv/Scripts/python -m pytest -q tests`. Root: from `games-site`, `pytest -q engine tests`.
- SQL is checked only in a transaction that is thrown away (see Task 6). Applying 0008 live needs the owner's yes.

## Review Focus

1. A match that ends by everyone else leaving (resign/timeout) must still pay the winner and must not pay the leavers.
2. Two holders racing: two crown matches finishing at once must not both "take" the crown (row lock on `crowns`).
3. A goal finished twice in one call (e.g. "win 2" via a 3-4 player match) pays once.
4. A player with an old saved look above their rank (rank can't drop, but guard anyway) still renders: server and client fall back to classic.
5. Revenge on a match whose opponent deleted their account, or a challenge whose room already started or closed: answering must fail cleanly ("that challenge is gone"), not raise a raw error.

---

### Task 1: Shared progress data

**Files:**
- Create: `engine/progress.py`
- Test: `engine/tests/test_progress.py`

**Interfaces:**
- Produces:
  - `RANKS: list[tuple[int, str]]` = `[(0,"chalk dust"),(300,"chalk"),(1000,"pencil"),(2500,"ink"),(6000,"gold ink")]`
  - `rank(xp: int) -> str`; `next_rank(xp: int) -> tuple[str, int] | None` (name and XP needed in total; None at gold ink)
  - `LOOKS: list[tuple[str, str]]` = `[("classic","chalk dust"),("rose","chalk"),("sky","pencil"),("mint","ink"),("gold","gold ink")]` (look, rank that unlocks it)
  - `LOOK_COLORS: dict[str, tuple[int,int,int]]` for rose, sky, mint, gold (classic has none: seat colour)
  - `looks_open(xp: int) -> list[str]`
  - `STICKERS: list[tuple[str, str]]` = `[("gg","gg"),("nice","nice"),("oops","oops"),("!!","!!"),("wow","wow"),("fire","fire")]` (key, chalk label)
  - `goal_text(key: str, target: int) -> str`

- [ ] **Step 1: Write the failing tests**

```python
from engine import progress

def test_ranks_by_xp():
    assert progress.rank(0) == "chalk dust" and progress.rank(299) == "chalk dust"
    assert progress.rank(300) == "chalk" and progress.rank(6000) == "gold ink"
    assert progress.next_rank(250) == ("chalk", 300) and progress.next_rank(7000) is None

def test_looks_open_with_rank():
    assert progress.looks_open(0) == ["classic"]
    assert progress.looks_open(1000) == ["classic", "rose", "sky"]

def test_goal_text():
    assert progress.goal_text("win", 2) == "win 2 matches"
    assert progress.goal_text("win_tictactoe", 1) == "win a match of tic tac toe"
    assert progress.goal_text("round_misere", 1) == "win a misère round"
    assert progress.goal_text("unknown_key", 3) == "unknown key (3)"
```

Goal keys (server and client share them): `play`, `win`, `win_tictactoe`, `win_dots`, `win_guess`, `win_snake`, `friend`, `win_multi`, `rounds`, `round_misere`, `round_gravity`, `round_ultimate` (daily); `win`, `play`, `games`, `crown` (weekly).

- [ ] **Step 2:** Run `pytest -q engine/tests/test_progress.py` from `games-site`. Expected: FAIL, `ImportError`/`AttributeError`.
- [ ] **Step 3:** Implement `engine/progress.py` (plain data and the functions above; unknown goal key: key with `_` → space, then ` (target)`).
- [ ] **Step 4:** Run the same. Expected: PASS. Then `pytest -q engine tests`: all pass.
- [ ] **Step 5: Commit** `engine/progress.py engine/tests/test_progress.py`: "Add shared progress data: ranks, looks, stickers, goal text".

### Task 2: 0008 tables, XP, ranks and the finish hook

**Files:**
- Create: `backend/0008_progression.sql`
- Create: `backend/tests/0008_progression_test.sql`

**Interfaces:**
- Produces (SQL):
  - `players.xp integer not null default 0`, `players.look text not null default 'classic'` (check in the five looks)
  - `match_seats.xp_gain integer`, `match_seats.rank_up text` (new rank name or null), `match_seats.goals_done jsonb` (list of `{key, period, target}`), `match_seats.sticker text`, `match_seats.sticker_at timestamptz`
  - `matches.crown text check (crown in ('taken','defended'))`
  - `games_rank(p_xp integer) returns text` (immutable; same thresholds as Task 1)
  - `games_give_xp(p_match uuid, p_seat smallint, p_player uuid, p_xp integer) returns void`: adds XP to the player and to the seat's `xp_gain`; sets `rank_up` when the rank changes
  - `games_people(p_match uuid) returns integer` (person seats)
  - `games_progress(p_match uuid) returns void`: called at the end of `games_finish`; Task 2 does XP only, Tasks 3-4 add to it
  - `games_finish` replaced: identical to 0003's, plus `perform games_progress(p_match);` after the status update
  - `games_profile` replaced: adds `xp`, `rank`, `look`; `games_leaderboard` rows add `rank_name`

- [ ] **Step 1: Write the checks** in `backend/tests/0008_progression_test.sql` (same harness as `0007_ttt_modes_test.sql`: `zz_check`, `zz_out`, final raise of PASSED/FAILED), using two zz_test players in a classic room:
  - a won match gives the winner 30 XP and `xp_gain` 30, the loser 10;
  - a drawn match gives 15 each;
  - a match won because the other resigned gives the leaver 0;
  - a player at 290 XP who wins gets `rank_up = 'chalk'`;
  - `games_profile` returns `xp` and `rank`.
- [ ] **Step 2: Write the migration section.** Run comes in Task 6.
- [ ] **Step 3: Commit** both files: "0008: XP and ranks from finished matches".

### Task 3: Goals

**Files:**
- Modify: `backend/0008_progression.sql`, `backend/tests/0008_progression_test.sql`

**Interfaces:**
- Produces:
  - table `player_goals(player_id uuid, period text check (period in ('day','week')), starts date, key text, target integer, progress integer default 0, done boolean default false, primary key (player_id, period, starts, key))`
  - `games_goal_keys(p_period text, p_starts date) returns jsonb`: list of `{key, target}`, 3 for day, 1 for week; picked from the pools by ordering on `md5(p_starts::text || key)`. Daily pool with targets: play 3, win 2, win_tictactoe 1, win_dots 1, win_guess 1, win_snake 1, friend 1, win_multi 1, rounds 3, round_misere 1, round_gravity 1, round_ultimate 1. Weekly pool: win 10, play 15, games 3, crown 1.
  - `games_goal_bump(p_match uuid, p_seat smallint, p_player uuid, p_key text, p_by integer default 1) returns void`: creates the player's rows for the current day and week if missing, adds to every matching goal not done, and on reaching target sets done, pays 50/200 via `games_give_xp`, and appends to the seat's `goals_done`. Pays once even when one call jumps past the target.
  - `games_progress` bumps, per person seat of a match with ≥2 people: `play`; `win` and `win_<game>` for the winner; `friend` when `kind = 'room'`; `win_multi` for the winner of a 3-4 seat match; `games` when this is the player's first finished match of this game this week.
  - `games_ttt_end_round` replaced (0007 body + bumps): for a round winner who is a person in a match with ≥2 people, `rounds`, and `round_<rmode>` for misere, gravity, ultimate.
  - `games_lobby(p_token text, p_game text) returns jsonb`: `{xp, rank, next_rank, next_at, look, goals: [{key, period, target, progress, done}], crown, challenges}` (crown and challenges filled by Tasks 4-5; `null`/`[]` until then).
- [ ] **Step 1: Write the checks:**
  - the same date always gives the same 3 daily keys;
  - a won match moves `play` and `win`;
  - finishing `win 2` pays 50 XP once and lists it in `goals_done`;
  - a misère round win moves `round_misere`;
  - `games_lobby` returns 3 day goals and 1 week goal.
- [ ] **Step 2:** Write the section.
- [ ] **Step 3: Commit:** "0008: daily and weekly goals".

### Task 4: Crown and head-to-head

**Files:**
- Modify: `backend/0008_progression.sql`, `backend/tests/0008_progression_test.sql`

**Interfaces:**
- Produces:
  - table `crowns(game text primary key, holder uuid references players(id) on delete set null, since timestamptz, defences integer not null default 0, last_win timestamptz)`
  - table `rivalries(game text, a uuid references players on delete cascade, b uuid references players on delete cascade, a_wins integer default 0, b_wins integer default 0, draws integer default 0, primary key (game, a, b), check (a < b))`
  - `games_crown(p_match uuid) returns void` (called from `games_progress`): only `kind = 'quick'`, `seats = 2`, 2 people, a winner. Lock the game's `crowns` row (`for update`, insert if missing). No holder, or `last_win` older than 7 days: the winner takes it. Holder wins: `defences + 1`, `last_win = now()`, `matches.crown = 'defended'`. Challenger wins: holder = winner, since = now, defences 0, `matches.crown = 'taken'`. Taking or defending bumps the weekly `crown` goal.
  - `games_rivalry(p_match uuid) returns void` (called from `games_progress`): 2 seats: the pair's result; 3-4 seats: the winner beats each other person; a drawn match (winner 0) is a draw for every pair of people.
  - `games_h2h(p_game text, p_me uuid, p_them uuid) returns jsonb`: `{you, them, draws}`.
  - `games_lobby.crown`: `{holder, days, defences}` or null when there is no holder or it has lapsed.
- [ ] **Step 1: Write the checks:**
  - the first quick match winner takes the crown;
  - the holder winning adds a defence;
  - the challenger winning takes it;
  - a room match never moves it;
  - a crown with `last_win` 8 days ago shows as null in the lobby, and the next winner takes it;
  - a 2-player result updates the pair's record seen from both sides.
- [ ] **Step 2:** Write the section.
- [ ] **Step 3: Commit:** "0008: the crown and head-to-head records".

### Task 5: Looks, stickers, revenge, and the match view

**Files:**
- Modify: `backend/0008_progression.sql`, `backend/tests/0008_progression_test.sql`

**Interfaces:**
- Produces:
  - `games_set_look(p_token text, p_look text) returns jsonb` (`{look}`): refuses a look above the player's rank with "that look opens at <rank>".
  - `games_react(p_token text, p_match uuid, p_sticker text) returns jsonb` (the view): the sticker must be in the six; the match must be playing or over less than 30 s ago; one per seat per 3 s ("easy on the stickers"); sets `sticker` and `sticker_at`, and bumps `version`.
  - table `challenges(id uuid primary key default gen_random_uuid(), game text, room uuid references matches(id) on delete cascade, from_player uuid references players on delete cascade, to_player uuid references players on delete cascade, created_at timestamptz default now(), answer text check (answer in ('yes','no')))`
  - `games_revenge(p_token text, p_match uuid) returns jsonb`: the match is over, 2 seats, the caller lost, and the opponent is a person. Creates a room through `games_create_room` with the same game, 2 seats and mode, and inserts a challenge to the opponent. Returns the room view. Calling again for the same match returns the same room.
  - `games_answer_challenge(p_token text, p_challenge uuid, p_yes boolean) returns jsonb`: yes joins via `games_join_room` and returns its view. No records the answer and returns `{}`. A challenge that is gone (expired after 10 min, already answered, or its room is no longer waiting) raises "that challenge is gone".
  - `games_lobby.challenges`: open challenges to the caller, `[{id, from, game, mode, code}]`.
  - `games_view` replaced (0006 body plus):
    - each player gets `rank`, `look` (the player's look, or `classic` if above their rank), `sticker`, `sticker_ms` (ms since `sticker_at`), `xp_gain`, `rank_up` and `goals_done`;
    - the top level gets `h2h`, which is `games_h2h` against the other person in a 2-player match and null otherwise, and `crown` (`matches.crown`).
  - Grants: add the new client functions `games_lobby`, `games_set_look`, `games_react`, `games_revenge` and `games_answer_challenge` to the 0007 grant list.
- [ ] **Step 1: Write the checks:**
  - a too-high look is refused, and an earned one is saved;
  - a sticker shows in the view, and a second one within 3 s is refused;
  - the loser's revenge makes a room and the winner's lobby lists the challenge;
  - answering yes starts the match;
  - answering after the room closed says "that challenge is gone";
  - the view carries `h2h`, `rank` and `xp_gain`;
  - anon cannot execute `games_progress`, but can execute `games_lobby`.
- [ ] **Step 2:** Write the section.
- [ ] **Step 3: Commit:** "0008: looks, stickers, revenge and the new match view".

### Task 6: Server check

- [ ] **Step 1:** Run, in one `execute_sql` on project `ntcwsxuzstbplroxswsr`: `0008_progression.sql` followed by `tests/0008_progression_test.sql`. Expected: the error text starts with `PASSED`.
- [ ] **Step 2:** For each FAILED check, fix the migration (systematic-debugging), commit, and re-run. Expected: PASSED.
- [ ] **Step 3:** Confirm the live DB is untouched: no `players.xp` column, no `games_lobby` function, no `zz_%` players.
- [ ] **Step 4:** Update `backend/README.md` with 0008 and its test. Commit.

### Task 7: Lobby — crown, goals, challenges

**Files:**
- Modify: `tic-tac-toe/tictactoe/online.py`
- Test: `tic-tac-toe/tests/test_progression_view.py` (same `app` fixture and `view()` helper as `test_online_view.py`; import them from there)

**Interfaces:**
- Consumes: `games_lobby` result (Task 3-5 shape), `progress.goal_text`, `progress.rank`.
- Produces: `App.lobby_info: dict | None`; `App.got_lobby(call)`; `App.answer_challenge(yes: bool)`.

- [ ] **Step 1: Write the failing tests:**
  - `test_lobby_asks_for_progress`: `go("lobby")` sends `games_lobby` with `p_game="tictactoe"`;
  - `test_lobby_shows_goals_and_crown`: after `got_lobby` with two goals and a crown, `draw()` runs, and `app.goal_lines()` returns `["win 2 matches  1/2", ...]`;
  - `test_challenge_banner_buttons`: a challenge from `p1` adds buttons labelled `play p1` and `not now`. Pressing `play p1` sends `games_answer_challenge` with `p_yes=True`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement the lobby request on entering the lobby, the crown line ("crown: nj35 · 3 days · 2 defences", or "crown: up for grabs") above the mode button, the goals card under the buttons with ticks for done goals, and the challenge banner with its two buttons. Move the lobby message so nothing overlaps (check with a render).
- [ ] **Step 4:** Run the Tic Tac Toe tests. Expected: all pass.
- [ ] **Step 5: Commit:** "Tic Tac Toe lobby: crown, goals and revenge challenges".

### Task 8: Match — ranks, looks, head-to-head, stickers

**Files:**
- Modify: `tic-tac-toe/tictactoe/online.py`, `tic-tac-toe/tictactoe/game.py` (mark colour lookup)
- Test: `tic-tac-toe/tests/test_progression_view.py`

**Interfaces:**
- Produces:
  - `Match.colors: dict[str, tuple]` (mark → colour). It starts from the seat colours. A person's look overrides their mark's colour unless an earlier seat already uses that look.
  - `App.send_sticker(key: str)`.
  - `App.sticker_rows()` returns `[(seat, key)]`, showing the stickers younger than 2 s.
- [ ] **Step 1: Write the failing tests:**
  - `test_rank_under_names`: the 2-player header sub-line reads `"1001 · chalk"`;
  - `test_looks_colour_marks`: p1 has `rose`, so `colors["X"] == LOOK_COLORS["rose"]`. When both players pick `rose`, seat 2 keeps its seat colour;
  - `test_h2h_line`: `h2h {you:3, them:1}` gives `"you lead 3-1"`, `{1,1}` gives `"level 1-1"`, and `{0,0,0}` gives `"first meeting"`;
  - `test_sticker_sends_and_floats`: pressing the sticker row sends `games_react`, and a view with `sticker_ms=500` shows in `sticker_rows()` while `sticker_ms=2500` does not.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
  - Every place that draws a mark uses `Match.colors` (offline matches keep the seat colours).
  - The h2h line goes under the round line.
  - The sticker row (six chalk labels) sits in the footer while playing. Its taps don't count as board taps.
  - A floating sticker is drawn above the sender's name or chip.
- [ ] **Step 4:** Run the Tic Tac Toe tests. Expected: all pass.
- [ ] **Step 5: Commit:** "Tic Tac Toe match: ranks, looks, head-to-head and stickers".

### Task 9: End screen and profile

**Files:**
- Modify: `tic-tac-toe/tictactoe/online.py`
- Test: `tic-tac-toe/tests/test_progression_view.py`

**Interfaces:**
- Produces: `App.revenge()`; `App.set_look(look: str)`.
- [ ] **Step 1: Write the failing tests:**
  - `test_end_screen_xp_and_rank_up`: a finished view with `xp_gain 30` and `rank_up "chalk"` puts `"+30 xp"` in the hint and `"you reached chalk!"` in the banner queue;
  - `test_crown_banner`: `crown "taken"` with you as the winner gives `"you took the crown"`;
  - `test_revenge_button_only_after_a_loss_to_a_person`: the button is present after losing to `p1`, absent after a win or after losing to a computer. Pressing it sends `games_revenge`, and the result enters the waiting room;
  - `test_profile_looks`: a profile with xp 1000 lists rose and sky as open and mint as locked "opens at ink". Picking sky sends `games_set_look`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement.
  - End screen: an XP line, a rank-up banner, a crown banner, and goals finished this match ("goal done: win 2 matches +50").
  - The revenge button sits beside rematch.
  - Profile: rank, an XP bar to the next rank, and the looks row.
- [ ] **Step 4:** Run all Tic Tac Toe and root tests. Expected: all pass. Render the lobby, match, end screen and profile to PNG with the scratchpad `shots.py`, and check for overlaps.
- [ ] **Step 5: Commit:** "Tic Tac Toe end screen and profile: XP, rank, crown, revenge, looks".

### Task 10: Ship

- [ ] Push the branch, open the PR (body lists the 0008 rollout order), triage the Sourcery review, and report to the owner. Applying 0008 live waits for the owner's yes and goes before or with the deploy.
