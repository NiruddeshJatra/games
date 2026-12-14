# Tic Tac Toe 3-4 Players + New Look Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tic Tac Toe for 2, 3 or 4 players (vs computer and online, other devices), on a plain slate look with no wood.

**Architecture:** Rules stay in `tictactoe/logic.py` (pure Python, tested) and are mirrored in SQL on the server, which owns online matches. The server's match table is rebuilt around a `match_seats` table (1-4 seats, people or bots). The pygame client draws an n x n board (n = 3, 4, 5) and one name chip per player when there are more than 2.

**Tech Stack:** Python 3.13, pygame 2.6, pygbag 0.9.3, Supabase Postgres (plpgsql), pytest, Playwright (system Python) for browser checks.

**Spec:** `E:\Projects\web-games\docs\2026-12-13-games-redesign-design.md`, sections "Update: online play and shared accounts" and "Update: 3-4 players and the new look".

## Global Constraints

- Board size by players: 2 -> 3x3, 3 -> 4x4, 4 -> 5x5; win = 3 in a row (row, column, diagonal); first line wins; full board = draw.
- Marks in turn order from the first mover: `X` white (CHALK), `O` yellow (YELLOW), `T` triangle pink (PINK), `S` square blue (BLUE = (120, 180, 240)).
- No wood colours anywhere; backdrop outside the canvas `BACKDROP = (20, 28, 25)`; web page background `#141c19`.
- Online: move clock 30 s; quick-match "start now" after 30 s of waiting; rooms may start any time; both need >= 2 people seated. Bots never count for rating.
- Rating: pairwise Elo among people, K = 32 / (people - 1), rounded per player; winner beats all, others draw each other, an out player loses to everyone not out (two out players draw).
- 2-player look and behaviour (tally marks, left/right names, pink win line) stay as they are now.
- All server access only through `games_*` SECURITY DEFINER functions; tables keep RLS on with no policies; new functions get `set search_path`.
- Tests: `E:/Projects/web-games/.venv/Scripts/python -m pytest -q` from `E:\Projects\Tic-Tac-Toe-Pygame`; pyflakes clean.
- Do not commit or push; the owner asks for that separately. Delete every `zz_test_%` player afterwards.

## Review Focus

- A player who is out (left or timed out) keeps polling: they must see the match continue and the final result, never get a move prompt.
- A quick-match table with 2 of 4 seats filled where one person stops polling: that seat is freed after 15 s, the table stays open for the rest.
- Bots only move when someone polls: if every person disconnects, the match must still end (the people's clocks run out) rather than hang.
- 5x5 keyboard cursor wraps correctly; number keys 1-9 only act on 3x3.
- Four 16-letter usernames in the header chips must not overlap each other or the pause icon.

---

### Task 1: The new look

**Files:**
- Modify: `tictactoe/chalk.py` (`blackboard`, `icon`, add `BACKDROP`, `BLUE`)
- Modify: `tictactoe/ui.py` (`Screen.present` fills `BACKDROP`)
- Modify: `E:\Projects\web-games\paper.tmpl` (body background `#141c19`, both places)
- Test: `tests/test_look.py`

**Interfaces:** Produces `chalk.BACKDROP`, `chalk.BLUE`. `chalk.eraser()` stays (used by the erase animation).

- [ ] **Step 1: Write the failing test** — `test_board_has_no_wood`: init pygame with a dummy video driver, `b = chalk.blackboard()`, assert pixels at (5,5), (595,795), (300,795) are within 40 of SLATE on every channel and none equals a WOOD colour; `test_icon_has_no_wood`: no pixel of `chalk.icon(64)` with alpha > 0 is closer than 20 to WOOD.
- [ ] **Step 2: Run** `pytest tests/test_look.py -v` — expect FAIL.
- [ ] **Step 3: Implement** — `blackboard` fills the whole canvas with SLATE, keeps smudges and dust over the whole canvas, drops frame, shadow and tray; `icon` draws a SLATE rounded square with a thin DIM chalk rim. Delete `WOOD*`/`INNER` only if nothing else uses them (the eraser uses WOOD_LIGHT: keep those it needs).
- [ ] **Step 4: Run tests** — PASS; full suite still passes.

### Task 2: Rules for n x n boards

**Files:**
- Modify: `tictactoe/logic.py`
- Test: `tests/test_logic.py` (existing tests must still pass unchanged)

**Interfaces — Produces:**
- `MARKS = ("X", "O", "T", "S")`, `SIZES = {2: 3, 3: 4, 4: 5}`
- `lines(n: int) -> tuple[tuple[int, int, int], ...]` (cached; `lines(3) == LINES`)
- `winner(board, n=3) -> (mark, line) | None`
- `completing(board, mark, n=3) -> list[int]`
- `choose_move(board, me, level, rng=random, players=2) -> int` (players 2: current behaviour; 3-4: heuristic below)

- [ ] **Step 1: Write the failing tests**
  - `test_line_counts`: `len(lines(3)) == 8`, `len(lines(4)) == 24`, `len(lines(5)) == 48`.
  - `test_winner_on_4x4`: board 16 cells with `T` at 5, 10, 15 -> `winner(b, 4) == ("T", (5, 10, 15))`.
  - `test_multi_takes_win`: 5x5 with `S` at 0, 1 -> every level 'medium'/'hard' returns 2 for `me="S", players=4` (100 seeds).
  - `test_multi_blocks_next_player`: 4x4, me `X`, `O` at 0, 1, cell 2 free, no win for X -> 'hard' returns 2.
  - `test_multi_move_is_free`: 200 random 5x5 positions, all levels -> returned cell is empty.
- [ ] **Step 2: Run** — FAIL (lines not defined).
- [ ] **Step 3: Implement.** 3-4 player heuristic: easy = random, takes a win half the time; medium = win, else block any opponent's win, else random; hard = win, else block (next player in turn order first: `MARKS[(MARKS.index(me) + 1) % players]`), else the free cell in the most lines that hold no opponent mark, ties random.
- [ ] **Step 4: Run tests** — PASS.

### Task 3: Server seats, bots and multi-player ratings

**Files:**
- Create: `E:\Projects\web-games\backend\0003_seats.sql` (apply as Supabase migration `games_seats`)
- Modify: `E:\Projects\web-games\backend\README.md`
- Test: scratchpad `api_seats.py` (urllib against the live API, `zz_test_` accounts)

**Interfaces — Produces (client API; old signatures replaced):**
- `matches(id, game, kind, code, seats smallint 2..4, status, state, turn smallint, version, winner smallint (0 = draw, else seat), end_reason, turn_deadline, turn_started, next_match, created_at, updated_at)`
- `match_seats(match_id, seat 1..4, player_id uuid null, bot bool, out text null ('timeout'|'resign'), delta int, rematch bool, last_seen timestamptz)`, pk (match_id, seat)
- `games_quick_match(p_token, p_game, p_seats int default 2)`, `games_create_room(p_token, p_game, p_seats int default 2)`, `games_join_room(p_token, p_game, p_code)`, `games_start_now(p_token, p_match)`, `games_poll`, `games_move`, `games_leave`, `games_rematch` (same args as before).
- View JSON: `{id, game, kind, code, seats, status, you, turn, state, version, winner, end_reason, ms_left, waited_ms, host (bool), players: [{seat, username|null, rating, bot, out, delta, rematch, mark}], rating, next_match}`; `state = {n, board, marks:{seat:mark}, last, line}` with board a string of `n*n` chars (`.` empty).

- [ ] **Step 1: Write `api_seats.py`** asserting: 3-seat quick match fills with 3 accounts and starts; marks X/O/T in turn order; wrong turn rejected; a 4x4 win ends the match with winner = that seat and deltas summing to ~0; a player who times out gets `out = 'timeout'`, turns skip them, game goes on; `games_start_now` refused with 1 person, accepted with 2 of 4 (2 bot seats) after 30 s; bots move within ~2 polls; rematch with all people asking creates `next_match` with seats rotated; room with code joins up to 4 then refuses; leaving a waiting table frees only that seat.
- [ ] **Step 2: Run against the live project** — FAIL (functions missing).
- [ ] **Step 3: Write and apply `0003_seats.sql`**: drop old match functions and `matches`; create the two tables (RLS on, privileges revoked); rewrite `games_initial_state(game, n_seats, first)`, `games_apply` (n x n, 3 in a row, turn to next seat not out), `games_bot_move(state, seat)` (win, block, most open lines), `games_advance(match)` (clock: seat on turn times out -> out; bot on turn for >= 0.8 s -> bot moves; ends when one seat left or no people left), `games_finish` (pairwise Elo per Global Constraints, stats for people only), `games_view`, plus the client API. Pin `search_path`; revoke all `games\_%`, grant the client API.
- [ ] **Step 4: Rerun `api_seats.py`** and the old `api_test.py` flow adapted to the new view — PASS; `get_advisors(security)` shows no new findings for `games_*`.

### Task 4: Board geometry and marks for n x n

**Files:**
- Modify: `tictactoe/ui.py`
- Test: `tests/test_ui.py`

**Interfaces — Produces:**
- `COLOR = {"X": CHALK, "O": YELLOW, "T": PINK, "S": BLUE}`
- `cell_size(n) -> int` (450 // n), `cell_center(i, n=3)`, `cell_at(pos, n=3)`, `grid_lines(n) -> list[((x1,y1),(x2,y2))]`
- `mark_strokes(mark, center, rng, scale=1.0)` (adds T and S)
- `Button(..., on=False)`: when `on`, label drawn YELLOW and outline full strength.

- [ ] **Step 1: Write the failing tests**: `cell_at(cell_center(i, n), n) == i` for all cells of n = 3, 4, 5; `len(grid_lines(n)) == 2 * (n - 1)`; `mark_strokes("T", (0,0), rng)` and `"S"` return 3 and 4 strokes.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** with BOARD unchanged (75, 190, 450, 450); n = 3 results identical to today.
- [ ] **Step 4: Run tests** — PASS.

### Task 5: 3-4 players against the computer

**Files:**
- Modify: `tictactoe/game.py`, `tictactoe/store.py` (only if record needs a players key: it does not; one record per level)

**Interfaces — Consumes:** Task 2 and Task 4. **Produces:** `Match(mode, level, players=2)` with `n`, `marks` (`MARKS[:players]`), `names` (`{"X": "you", other: "computer 1".. }`), `score` keyed by mark plus `"draw"`; `App.players` (choice, default 2).

- [ ] **Step 1:** Levels screen gets a row "2 / 3 / 4 players" (three 110x48 buttons at y=200, `on` for the chosen one); the subtitle reads "you draw X; the computer plays the rest".
- [ ] **Step 2:** Match flow uses `n`: grid from `grid_lines(n)`, cells via `cell_center(i, n)`, marks scaled `3 / n`, turn passes `MARKS[(k + 1) % players]`, starter rotates through all marks each round, cpu move `logic.choose_move(board, turn, level, rng, players)`.
- [ ] **Step 3:** Header for players > 2: pause icon stays at top centre; "round N" top-left; a row of chips at y = 100 centred at x = 75 + 150k: mark glyph (drawn small) + name (shrinks to 140 px) + "wins N" under it; the player on turn underlined. Footer "your move" / "computer 2 is thinking...". Win line pink, white if T wins.
- [ ] **Step 4:** Keyboard cursor wraps on n x n; number keys only when n == 3.
- [ ] **Step 5: Check**: headless script plays a full 4-player round as X with random clicks and saves screenshots of 3- and 4-player boards; pytest + pyflakes pass.

### Task 6: 3-4 players online

**Files:**
- Modify: `tictactoe/online.py`, `tictactoe/game.py` (HOW_TO text)

**Interfaces — Consumes:** Task 3 view JSON, Task 4/5 drawing. **Produces:** `App.players` reused as the online seat count.

- [ ] **Step 1:** Lobby gets the same "2 / 3 / 4 players" row above quick match; `games_quick_match` / `games_create_room` send `p_seats`.
- [ ] **Step 2:** Waiting screen lists seats ("1. you", "2. waiting...") and shows "start now (empty seats: computer)" for the host when allowed (`host`, >= 2 people, room or waited >= 30 s); keeps "play the computer instead" after 20 s alone.
- [ ] **Step 3:** `apply_view` builds names/marks/ratings from `players`; `start_online` sets `Match(players=seats)`; header uses chips with ratings and the clock top-right for > 2 players; a player who is out sees "you're out: watching" and no move prompt.
- [ ] **Step 4:** Over screen: banner "you win!" / "<name> wins" / "it's a draw"; note gives your rating change; rematch shows "k of m want a rematch".
- [ ] **Step 5: Check**: extend `online_smoke.py` to three headless desktop clients (3-player quick match, a win, a timeout elimination, rematch) and `web_online.py` to a 3-player room in the browser (one phone-sized); look at the screenshots.

### Task 7: Build, verify, clean up

- [ ] `build.py --web tic-tac-toe`; open in the browser at 600x800 and 390x760; check backdrop colour and a 4-player vs computer game.
- [ ] Launch the desktop shortcut's command, confirm the window opens, close it.
- [ ] Delete `zz_test_%` players and their matches; confirm counts are 0.
- [ ] Update `E:\Projects\web-games\backend\README.md` and the design doc's order line; report to the owner with screenshots.
